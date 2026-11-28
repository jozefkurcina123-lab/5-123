"""Hodnotenie položiek pre optimalizátor: tvrdé filtre (score 0 + dôvod) a zhoda s preferenciami."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..profiles import SKIP_TYPES, Prefs

EXCLUDED = 0.0
NEUTRAL = 5.0


@dataclass
class ItemScores:
    """score 0-10 pre každú položku (0 = vylúčená) a dôvod vylúčenia pre panel "Prečo tento výber?"."""
    scores: dict[str, float] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)
    hard_excluded: set[str] = field(default_factory=set)  # vylúčené filtrom (nie len nízkou zhodou)

    def score(self, item: dict) -> float:
        return self.scores.get(item["id"], NEUTRAL)

    def allowed(self, item: dict) -> bool:
        return self.score(item) > EXCLUDED

    def exclude(self, item: dict, reason: str) -> None:
        self.scores[item["id"]] = EXCLUDED
        self.reasons[item["id"]] = reason
        self.hard_excluded.add(item["id"])


def hard_filter_reason(item: dict, prefs: Prefs) -> str | None:
    """Prečo položka nesmie byť v návrhu (profil, dotovateľnosť, alergény), alebo None.
    Pri viacerých dôvodoch vyhráva posledný v poradí (alergén je najdôležitejší pre používateľa)."""
    annotation = item["ai"]
    skip_roles = {SKIP_TYPES[t]: t for t in prefs.skip_types if t in SKIP_TYPES}
    reason = None
    if item["role"] in skip_roles:
        reason = f"vylúčený typ jedla ({skip_roles[item['role']]})"
    elif prefs.diet != "maso" and annotation.get("status") == "unknown":
        reason = "neznáme zloženie, diétu nevieme overiť"
    elif prefs.diet == "vegetarian" and not annotation.get("is_vegetarian"):
        reason = "nie je vegetariánske"
    elif prefs.diet == "vegan" and not annotation.get("is_vegan"):
        reason = "nie je vegánske"
    if annotation.get("is_subsidy_eligible") is False:  # non-ideal F
        reason = "nedotovateľné (obal alebo zálohovaná PET fľaša)"
    allergens = [a["name"] for a in item["allergens"] if a["code"] in set(prefs.allergens)]
    if allergens:
        reason = "obsahuje alergén: " + ", ".join(allergens).lower()
    return reason


def score_items(items: list[dict], prefs: Prefs, matcher, craving: str) -> ItemScores:
    """Tvrdé filtre, potom AI zhoda s preferenciami pre zvyšné položky."""
    result = ItemScores()
    remaining = []
    for it in items:
        reason = hard_filter_reason(it, prefs)
        if reason:
            result.exclude(it, reason)
        else:
            remaining.append(it)
    for item_id, match in matcher.match(remaining, prefs.dislikes, craving).items():
        result.scores[item_id] = match
        if match == EXCLUDED:
            result.reasons[item_id] = "ide proti tvojim preferenciám (AI)"
        elif match <= 3:
            result.reasons[item_id] = "nesedí s tvojimi preferenciami (AI)"
    return result
