"""Rola položky v jedle (hlavné jedlo, príloha, polievka...) podľa kategórie z lístka."""
from __future__ import annotations

import re
from enum import StrEnum


class Role(StrEnum):
    MAIN = "main"
    SIDE = "side"
    SOUP = "soup"
    SALAD = "salad"
    DESSERT = "dessert"
    DRINK = "drink"
    SNACK = "snack"          # bageta, panini - jedlo iba v kaviarni alebo bez dotácie
    EXTRA = "extra"          # omáčka, chlieb - doplnok, nie príloha
    PACKAGING = "packaging"  # box - nedotovateľný obal
    OTHER = "other"


_ROLE_BY_CATEGORY = [
    (r"polievk", Role.SOUP),
    (r"mäsité|bezmäsité|vegánske|ryby|hlavn|múčne|pizza", Role.MAIN),
    (r"príloh", Role.SIDE),
    (r"šalát|kompót", Role.SALAD),
    (r"dezert|sladké|zákusk|koláč|pečivo rôzne", Role.DESSERT),
    (r"nápoj", Role.DRINK),
    (r"pečivo|baget", Role.SNACK),
    (r"ostatné", Role.PACKAGING),
]


def role_for(category: str, name: str) -> Role:
    category, name = category.lower(), name.lower()
    if name.startswith("box na"):
        return Role.PACKAGING
    if "omáčka" in name or name.startswith("chlieb"):
        return Role.EXTRA
    for pattern, role in _ROLE_BY_CATEGORY:
        if re.search(pattern, category):
            return role
    return Role.OTHER


def is_sauce(item: dict) -> bool:
    """Omáčka (napr. tatárska) patrí k mäsu s prílohou, nie je to položka navyše."""
    return item["role"] == Role.EXTRA and "omáčk" in item["name"].lower()
