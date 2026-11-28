"""AI anotácia lístka: diéta, typ, bielkoviny, kcal a istota ku každému jedlu (Structured Outputs).

Výsledok sa cachuje podľa názvu jedla, lebo rovnaké jedlá sa opakujú naprieč dňami aj jedálňami.
"""
from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from ..menu.roles import Role
from .cache import JsonFileCache, chunks, run_parallel
from .client import LLMClient
from .diet_rules import apply_measured_rules
from .sides import SideChecker, side_decision

log = logging.getLogger(__name__)

DISH_TYPES = ["polievka", "hlavné jedlo", "príloha", "šalát", "dezert", "nápoj", "občerstvenie", "doplnok", "obal"]
UNKNOWN = {"status": "unknown"}  # non-ideal C: AI nevrátila platný odhad -> "neznáme makrá"


class Annotation(BaseModel):
    is_vegetarian: bool
    is_vegan: bool
    type: Literal[tuple(DISH_TYPES)]  # type: ignore[valid-type]
    protein_g: float = Field(ge=0, le=200)
    carbs_g: float = Field(ge=0, le=400)
    fat_g: float = Field(ge=0, le=200)
    fiber_g: float = Field(ge=0, le=60)
    sugar_g: float = Field(ge=0, le=200)
    salt_g: float = Field(ge=0, le=20)
    kcal: float = Field(ge=0, le=3000)
    is_subsidy_eligible: bool
    needs_side: bool
    confidence: float = Field(ge=0, le=1)


SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["id", "is_vegetarian", "is_vegan", "type", "protein_g", "carbs_g", "fat_g", "fiber_g",
                     "sugar_g", "salt_g", "kcal", "is_subsidy_eligible", "needs_side", "confidence"],
        "properties": {
            "id": {"type": "string"},
            "is_vegetarian": {"type": "boolean"},
            "is_vegan": {"type": "boolean"},
            "type": {"type": "string", "enum": DISH_TYPES},
            "protein_g": {"type": "number"},
            "carbs_g": {"type": "number"},
            "fat_g": {"type": "number"},
            "fiber_g": {"type": "number"},
            "sugar_g": {"type": "number"},
            "salt_g": {"type": "number"},
            "kcal": {"type": "number"},
            "is_subsidy_eligible": {"type": "boolean"},
            "needs_side": {"type": "boolean"},
            "confidence": {"type": "number"},
        }}}},
}

SYSTEM = """Si nutričný asistent študentskej jedálne TUKE. Pre každú položku jedálneho lístka odhadni:
- is_vegetarian / is_vegan: či je bez mäsa a rýb / bez akýchkoľvek živočíšnych produktov.
- type: jeden z typov v schéme.
- protein_g, carbs_g (sacharidy), fat_g (tuky), fiber_g (vláknina) a kcal: odhad pre CELÚ porciu.
  Musia byť navzájom konzistentné: kcal ≈ 4·protein_g + 4·carbs_g + 9·fat_g + 2·fiber_g.
  sugar_g (cukry) je časť sacharidov, preto sugar_g <= carbs_g. salt_g = soľ v gramoch
  (jedálenské hlavné jedlo typicky 1,5-3 g, polievka 1-2 g, dezert do 0,5 g). Gramáž v názve je hmotnosť po tepelnej úprave
  ("94g/220g" = 94 g mäsa + 220 g omáčky alebo zeleniny; "470g" = celá porcia; "350ml" = polievka).
  Počítaj z gramáže: varené jedlá majú typicky 120-200 kcal na 100 g (cestoviny, fliačky, rizoto aj viac),
  dusená ryža ~130 kcal/100 g, polievky 30-60 kcal/100 ml, pečené mäso 200-280 kcal/100 g.
- is_subsidy_eligible: false iba pre obaly (box) a zálohované PET fľaše, inak true (aj káva a koláče).
- needs_side: iba pre hlavné jedlo - true, ak sa v jedálni bežne je s prílohou kúpenou zvlášť (ryža, zemiaky,
  knedľa...), false ak je to kompletné jedlo samo osebe. Pre všetko ostatné false.
  Prílohu potrebuje: mäso, ryba, vyprážané/obaľované (aj vyprážaný syr), plnené mäso, guličky,
  jedlá s omáčkou (debrecén, na paprike, na hrášku...). Bez prílohy: múčne a sladké jedlá, cestoviny,
  rizoto, kuskus, prívarky, jedlá s prílohou v názve (napr. hranolky).
Alergény v zátvorke sú z oficiálneho lístka: 3=vajcia, 4=ryby, 7=mlieko, 2=kôrovce, 14=mäkkýše.
Ak obsahuje 3 alebo 7, nie je vegánske. "Vega" alebo "vegán" v názve znamená bezmäsité.
- confidence: 0-1, ako si istý odhadom makier (nejasný názov alebo chýbajúca gramáž = nižšia istota).
Skratky: Brav.=bravčové, Kur.=kuracie, Hov.=hovädzie, Pol.=polievka, Var.=varené, polot.=polotovar.
Vráť položku pre KAŽDÉ id zo vstupu."""


ENERGY_TOLERANCE = 0.30  # kcal smie od 4B + 4S + 9T + 2V odbočiť najviac o 30 % (+ 40 kcal na drobnosti)


def energy_consistent(a: Annotation) -> bool:
    """Kontrola, či AI nevrátila makrá, ktoré si odporujú s kcal (napr. 600 kcal z 5 g všetkého)
    alebo viac cukrov ako sacharidov."""
    computed = 4 * a.protein_g + 4 * a.carbs_g + 9 * a.fat_g + 2 * a.fiber_g
    sugar_ok = a.sugar_g <= a.carbs_g + 1  # cukry sú časť sacharidov
    return sugar_ok and abs(computed - a.kcal) <= ENERGY_TOLERANCE * max(a.kcal, computed) + 40


def has_macros(annotation: dict) -> bool:
    return annotation.get("status") in ("ok", "low")


class MenuAnnotator:
    BATCH = 25

    def __init__(self, llm: LLMClient, cache: JsonFileCache, side_checker: SideChecker):
        self.llm = llm
        self.cache = cache
        self.side_checker = side_checker

    def enrich(self, items: list[dict]) -> None:
        """Doplní položkám (v mieste): ai = anotácia, side_check, needs_side, side_src."""
        annotations = self._annotations(items)
        checks = self.side_checker.check([it for it in items if it["role"] == Role.MAIN])
        for it in items:
            it["ai"] = apply_measured_rules(it, annotations[it["name"]])
            it["side_check"] = checks.get(it["name"])
            it["needs_side"], it["side_src"] = side_decision(it)

    def _annotations(self, items: list[dict]) -> dict[str, dict]:
        hints = {it["name"]: _hint(it) for it in items}
        missing = sorted({it["name"] for it in items if it["name"] not in self.cache})
        fresh: dict[str, dict] = {}
        if missing:
            for result in run_parallel(lambda batch: self._annotate_batch(batch, hints), chunks(missing, self.BATCH)):
                fresh.update(result)
            # "unknown" necachujeme natrvalo, nech to nabudúce skúsi znova
            self.cache.update({n: a for n, a in fresh.items() if a["status"] != "unknown"})
        return {it["name"]: self.cache.get(it["name"]) or fresh.get(it["name"], UNKNOWN) for it in items}

    def _annotate_batch(self, names: list[str], hints: dict[str, str]) -> dict[str, dict]:
        """Jedno AI volanie pre dávku názvov. Nevalidné položky vráti ako 'neznáme makrá' (non-ideal C)."""
        ids = {f"d{i}": n for i, n in enumerate(names)}
        user = "\n".join(f"{k} | {hints.get(n, '')} | {n}" for k, n in ids.items())
        try:
            raw = self.llm.complete_json(SYSTEM, user, schema=SCHEMA, temperature=0)
            rows = {str(r.get("id")): r for r in raw.get("items", []) if isinstance(r, dict)}
        except Exception as e:  # AI nedostupná alebo úplne nevalidný JSON
            log.warning("annotation batch failed: %s", e)
            rows = {}
        out = {}
        for key, name in ids.items():
            try:
                a = Annotation.model_validate({f: v for f, v in rows.get(key, {}).items() if f != "id"})
                # nekonzistentné makrá nezahodíme, ale označíme ako nízku istotu (UI to ukáže)
                confident = a.confidence >= 0.5 and energy_consistent(a)
                out[name] = {**a.model_dump(), "status": "ok" if confident else "low"}
            except ValidationError:
                out[name] = dict(UNKNOWN)
        return out


def _hint(item: dict) -> str:
    """Kategória a alergény z webu ako kontext pre AI."""
    codes = ",".join(str(a["code"]) for a in item["allergens"]) or "-"
    return f'{item["category"]} (alergény: {codes})'
