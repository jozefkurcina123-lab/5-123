"""Potrebuje hlavné jedlo prílohu? Kombinácia pravidla a AI kontroly.

1. Pravidlo rozhodne iba to, čo je z názvu jednoznačné (príloha v názve, kompletné jedlo, mäso/omáčka).
2. AI (cielená kontrola) každé rozhodnutie overí; pri nezhode platí AI ("ai-fix"), keď pravidlo nevie, rozhodne AI.
3. Ak nevie nikto, jedlo dostane prílohu (bezpečnejšie).
Na lístku TUKE sa prílohy kupujú zvlášť. "94g/220g" znamená mäso/omáčka, NIE príloha.
"""
from __future__ import annotations

import logging
import re

from ..menu.roles import Role
from .cache import JsonFileCache, chunks, run_parallel
from .client import LLMClient

log = logging.getLogger(__name__)

SIDE_NOUN = r"(zemiak|ryž|hranol|knedl|knedľ|kaš|lokš|tarhoň|nokerl|bulgur|kuskus|krokiet|kroket|pyré|pire|šalát|cestovin)"
# príloha je súčasťou jedla: "s ryžou", "s opekanými zemiakmi", "v žemli", "nugetky, hranolky"
WITH_SIDE = re.compile(r"\bso? (\w+ ){0,2}" + SIDE_NOUN + r"|\bv (žeml|baget|tortil|pit|chleb)|, hranolk", re.I)
COMPLETE_DISH = re.compile(r"rizot|fliačk|halušk|cestovin|špaget|lasagn|koložvár|bryndz|pizza|šalát|zapekan|"
                           r"placky|burger|tortil|wrap|bowl|špecl|šúľan|pirohy|knedlík|buchty|lievan|palacink", re.I)
STARCH_ANYWHERE = re.compile(SIDE_NOUN, re.I)  # príloha v názve, ale nie ako "s prílohou" -> sporné
# iba silné signály, že ide o mäso/omáčku kupované s prílohou zvlášť
NEEDS_SIDE = re.compile(r"^(brav|kur|hov|morč|teľ|jahň|kač|bažant)\.|stehno|rezeň|steak|plátok|filé|prsia|karé|"
                        r"závitk|kotlet|fašír|pečienk|medailón|krkovičk|soté|guláš|perkelt|paprikáš|ragú|segedín|"
                        r"sviečkov|debrec|vyprážan|\bvyp\.|obaľovan|plnen|guličk|na paprike|na šampiň|na smotan|"
                        r"na hubách|na hrášk|omáčk|\d+g\s*/\s*\d+g", re.I)


def side_rule(name: str) -> bool | None:
    """True/False iba ak je to z názvu jednoznačné; inak None a rozhodne AI."""
    if WITH_SIDE.search(name) or COMPLETE_DISH.search(name):
        return False
    if STARCH_ANYWHERE.search(name):
        return None  # napr. "v zemiakovom cestíčku", "Pečené zemiaky s klobásou"
    if NEEDS_SIDE.search(name):
        return True
    return None


def rule_label(verdict: bool | None) -> str:
    return {True: "potrebuje prílohu", False: "bez prílohy", None: "pravidlo nevie"}[verdict]


def side_decision(item: dict) -> tuple[bool, str]:
    """(potrebuje prílohu, zdroj): rule = pravidlo (AI súhlasí alebo nebola dostupná),
    ai-fix = AI opravila pravidlo, ai = pravidlo nevedelo a rozhodla AI, default = nevedel nikto."""
    if item["role"] != Role.MAIN:
        return False, "rule"
    verdict = side_rule(item["name"])
    check = item.get("side_check")
    if check:
        if verdict is None:
            return check["needs_side"], "ai"
        return (verdict, "rule") if check["needs_side"] == verdict else (check["needs_side"], "ai-fix")
    if verdict is not None:
        return verdict, "rule"
    annotation = item.get("ai") or {}  # záloha: pole needs_side z hromadnej anotácie
    if annotation.get("status") in ("ok", "low") and "needs_side" in annotation:
        return bool(annotation["needs_side"]), "ai"
    return True, "default"


CHECK_SYSTEM = """Si skúsený kuchár slovenskej školskej jedálne. V jedálni sa prílohy (ryža, zemiaky, knedľa,
hranolky...) predávajú ZVLÁŠŤ. Pre každé hlavné jedlo dostaneš rozhodnutie automatického pravidla, či si k nemu
študent musí dokúpiť prílohu (alebo "pravidlo nevie"). Over ho a rozhodni sám. Kompletné jedlá (pirohy, halušky,
rizoto, cestoviny, koložvárska, prívarok, sladké jedlá, jedlá kde je príloha už v názve) prílohu nepotrebujú.
Mäso, ryba, vyprážané (aj vyprážaný syr), guličky a jedlá s omáčkou ju potrebujú.
Pre každé jedlo vráť needs_side a reason (max 10 slov po slovensky)."""
CHECK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "needs_side", "reason"],
        "properties": {"id": {"type": "string"}, "needs_side": {"type": "boolean"}, "reason": {"type": "string"}}}}},
}


class SideChecker:
    """Cielená AI kontrola pravidla. Pri teste s podstrčenými chybami ich glm-5.3-flash chytil 6/6
    bez falošných poplachov (pole needs_side z hromadnej anotácie bolo výrazne horšie)."""

    BATCH = 30

    def __init__(self, llm: LLMClient, cache: JsonFileCache):
        self.llm = llm
        self.cache = cache

    @staticmethod
    def _key(name: str) -> str:
        return f"{name} || {rule_label(side_rule(name))}"  # zmena pravidla = nová kontrola

    def check(self, mains: list[dict]) -> dict[str, dict]:
        """{názov: {needs_side, reason}} pre hlavné jedlá; chýbajúce dopočíta AI."""
        missing = sorted({it["name"] for it in mains if self._key(it["name"]) not in self.cache})
        if missing:
            for result in run_parallel(self._check_batch, chunks(missing, self.BATCH)):
                self.cache.update({self._key(n): v for n, v in result.items()})
        return {it["name"]: self.cache.get(self._key(it["name"]))
                for it in mains if self._key(it["name"]) in self.cache}

    def _check_batch(self, names: list[str]) -> dict[str, dict]:
        ids = {f"d{i}": n for i, n in enumerate(names)}
        user = "\n".join(f"{k} | {n} | pravidlo: {rule_label(side_rule(n))}" for k, n in ids.items())
        try:
            raw = self.llm.complete_json(CHECK_SYSTEM, user, schema=CHECK_SCHEMA, temperature=0)
        except Exception as e:  # AI nedostupná -> platí pravidlo
            log.warning("side check failed: %s", e)
            return {}
        out = {}
        for row in raw.get("items", []):
            name = ids.get(str(row.get("id")))
            if name and isinstance(row.get("needs_side"), bool):
                out[name] = {"needs_side": row["needs_side"], "reason": str(row.get("reason", ""))[:120]}
        return out
