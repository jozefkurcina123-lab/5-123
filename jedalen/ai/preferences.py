"""Voľný text preferencií ("nemám rád brokolicu", "chuť na kuracie") -> zhoda 0-10 a krátke vysvetlenie."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..money import eur
from .client import LLMClient

NEUTRAL = 5.0


@dataclass
class CravingMatch:
    """Výsledok AI: zhoda každej položky, ktoré položky môžu byť samotným jedlom (napr. pri chuti na sladké)
    a či má dnešná chuť prednosť pred nutričnými cieľmi profilu (bielkoviny, kcal)."""
    scores: dict[str, float] = field(default_factory=dict)
    as_main: set[str] = field(default_factory=set)
    override_goals: bool = False

MATCH_SYSTEM = """Si asistent v študentskej jedálni TUKE. Dostaneš zoznam položiek z jedálneho lístka,
zoznam vecí, ktoré používateľ NEMÁ RÁD, a jeho dnešnú chuť. NEHODNOŤ, či je jedlo dobré alebo chutné.
Pre KAŽDÚ položku urči zhodu match (0-10):
- 0 = obsahuje alebo súvisí s tým, čo používateľ NEMÁ RÁD (musí byť vylúčené).
- 1-4 = čiastočne ide proti preferenciám.
- 5 = neutrálne (netýka sa ani toho, čo nemá rád, ani dnešnej chuti).
- 6-10 = zodpovedá dnešnej chuti (10 = presne to, čo chce).
Ďalej rozhodni podľa dnešnej chuti:
- as_main (pri položke): true, ak by používateľ s touto chuťou chcel túto položku ako SAMOTNÝ obed namiesto
  klasického hlavného jedla (napr. chuť "niečo sladké" -> zákusky, koláče, dezerty, šišky, palacinky; chuť
  "len polievku" -> polievky). Ak chce sladké iba popri obede ("sladké na koniec", "dezert k obedu"), daj false.
  Klasické hlavné jedlá (mäso, bezmäsité) nechaj false.
- override_goals: true, ak dnešná chuť jasne ide proti nutričným cieľom profilu (napr. chce sladké a cieľ je
  veľa bielkovín) a používateľ zjavne chce dnes chuť pred cieľmi. Inak false.
Skratky: Brav.=bravčové, Kur.=kuracie, Hov.=hovädzie, Pol.=polievka, Var.=varené, polot.=polotovar.
Odpovedz IBA JSON: {"override_goals":false,"items":[{"id":"i1","match":5,"as_main":false}]}"""

EXPLAIN_SYSTEM = """Si priateľský asistent v jedálni. Po slovensky, 2-3 vety, bez odrážok, bez emoji.
Vysvetli, ako VYBRANÝ návrh zodpovedá tomu, čo používateľ napísal, a ako využíva dotáciu.
Nehodnoť chuť ani kvalitu jedla (žiadne "chutné", "šťavnaté", "harmónia"). Čísla ber presne zo vstupu.
Tvrď iba to, čo je vo vstupe. Netvrď, že niečo v ponuke nie je - poznáš len návrhy zo vstupu, nie celý lístok.
Tykaj. Dotáciu vracia univerzita, nie ty."""


class PreferenceMatcher:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def match(self, items: list[dict], dislikes: str, craving: str, goals: str = "") -> CravingMatch:
        """Zhoda 0-10 pre každú položku + AI rozhodnutie, čo môže byť jedlom. Rovnaké názvy hodnotí AI raz.
        Bez preferencií alebo pri nevalidnom JSON všetko neutrálne (non-ideal C)."""
        if not (dislikes.strip() or craving.strip()) or not items:
            return CravingMatch({it["id"]: NEUTRAL for it in items})
        representative: dict[str, dict] = {}
        for it in items:
            representative.setdefault(it["name"], it)
        lines = "\n".join(f'{it["id"]} | {it["category"]} | {it["name"]}' for it in representative.values())
        user = (f"Čo používateľ NEMÁ RÁD (dať match 0): {dislikes or '(nič)'}\n"
                f"Dnešná chuť (čo chce): {craving or '(nič špecifické)'}\n"
                f"Nutričné ciele profilu: {goals or '(žiadne)'}\n\nPoložky (id | kategória | názov):\n{lines}")
        try:
            answer = self.llm.complete_json(MATCH_SYSTEM, user)
            parsed = {str(x["id"]): x for x in answer.get("items", [])}
            override = answer.get("override_goals") is True
        except (ValueError, KeyError, TypeError, AttributeError):  # nevalidný JSON -> neutrálne
            parsed, override = {}, False
        row = lambda it: parsed.get(representative[it["name"]]["id"], {})
        as_main = {it["id"] for it in items if row(it).get("as_main") is True and _clamp(row(it).get("match")) > 5}
        return CravingMatch({it["id"]: _clamp(row(it).get("match", NEUTRAL)) for it in items}, as_main, override)

    def explain(self, option: dict, others: list[dict], dislikes: str, craving: str) -> str:
        """2-3 vety, ako vybraný návrh sedí s preferenciami a dotáciou. Ostatné návrhy sú kontext,
        aby AI netvrdila, že niečo v ponuke nie je. Prázdne pri chybe AI."""
        describe = lambda o: ", ".join(f'{i["qty"]}x {i["name"]}' for i in o["items"]) + f" ({o['canteen']})"
        alternatives = "\n".join(f"- {describe(o)}" for o in others if o is not option) or "-"
        user = (f"Čo nemá rád: {dislikes or '-'}; dnešná chuť: {craving or '-'}.\n"
                f"VYBRANÝ návrh: {describe(option)}. Spolu {eur(option['total'])}, "
                f"prah dotácie {eur(option['threshold'])}, vrátia {eur(option['refund'])}, "
                f"reálne zaplatí {eur(option['pay'])}.\nOstatné návrhy (iba kontext):\n{alternatives}")
        try:
            return self.llm.complete(EXPLAIN_SYSTEM, user).strip()
        except Exception:
            return ""


def _clamp(value) -> float:
    try:
        return max(0.0, min(10.0, float(value)))
    except (TypeError, ValueError):
        return NEUTRAL
