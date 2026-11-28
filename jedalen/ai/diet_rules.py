"""Merané údaje z webu (alergény, názov) majú prednosť pred odhadom AI. Tieto pravidlá AI nemôže prebiť."""
from __future__ import annotations

import re

from ..menu.roles import Role

ANIMAL_ALLERGENS = {2, 3, 4, 7, 14}   # kôrovce, vajcia, ryby, mlieko, mäkkýše
MEAT_ALLERGENS = {2, 4, 14}           # kôrovce, ryby, mäkkýše
MEAT_WORDS = re.compile(r"\b(brav|kur|hov|morč|teľ|jahň|kač|šunk|slanin|salám|klobás|párk|rybi|ryba|losos|tuniak|"
                        r"hydin|mäs)", re.I)
VEG_WORDS = re.compile(r"\bvega|vegán|bezmäs|zeleninov", re.I)
NON_ELIGIBLE = re.compile(r"\bPET\b|záloh", re.I)


def is_subsidy_eligible(item: dict) -> bool:
    """Podľa pravidiel TUKE sa dotácia nevzťahuje iba na obaly a zálohované PET fľaše (non-ideal F)."""
    return not (item["role"] == Role.PACKAGING or NON_ELIGIBLE.search(item["name"]))


def apply_measured_rules(item: dict, annotation: dict) -> dict:
    """Opraví AI anotáciu podľa faktov z lístka (alergény, "vega" v názve, dotovateľnosť)."""
    a = {**annotation, "is_subsidy_eligible": is_subsidy_eligible(item)}
    if a.get("status") == "unknown":
        return a
    name, codes = item["name"], {x["code"] for x in item["allergens"]}
    if VEG_WORDS.search(name) and not MEAT_WORDS.search(name):
        a["is_vegetarian"] = True
    elif MEAT_WORDS.search(name) or codes & MEAT_ALLERGENS:
        a["is_vegetarian"] = a["is_vegan"] = False
    if codes & ANIMAL_ALLERGENS or not a["is_vegetarian"]:
        a["is_vegan"] = False
    return a
