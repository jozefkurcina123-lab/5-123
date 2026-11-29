"""Sladký obed: kombinácia zložená len zo sladkých vecí (zákusky, závin, sladký nápoj), ktorá dosiahne prah dotácie.

Pre chuť "niečo sladké", keď nejde o jedlo s jedným sladkým dezertom navyše. Je to len ďalší kandidát popri bežných
návrhoch: o víťazovi rozhoduje zhoda s chuťou od AI (pri "kura s ryžou a sladký dezert" vyhrá jedlo s kuraťom).
Sladkosť položiek hodnotí AI (SWEET_PROBE); tu sú len deterministické pravidlá nad týmto skóre.
"""
from __future__ import annotations

from decimal import Decimal

from ..menu.roles import Role
from ..money import cents
from .craving import TREAT_ROLES, hits_craving
from .optimizer import MAX_OVERSHOOT_C, OVERSHOOT_PENALTY, Combo
from .scoring import NEUTRAL, ItemScores

MAX_UNITS = 6                                   # najviac toľko sladkých položiek v jednom návrhu
ONE_OF = (Role.DRINK, Role.SOUP, Role.SALAD)    # sladký nápoj/polievka/šalát najviac jeden kus, zvyšok sú zákusky


def sweet_combos(items: list[dict], scores: ItemScores, sweetness: ItemScores, target: Decimal,
                 cap: Decimal | None, top_n: int = 12) -> list[Combo]:
    """Kombinácie rôznych sladkých položiek so sumou od `target` po `cap` (bez stropu: 3 € nad prahom)."""
    pool = sorted((it for it in items if it["role"] in TREAT_ROLES and hits_craving(it, sweetness)),
                  key=lambda it: -it["price"])
    goal = cents(target)
    limit = cents(cap) if cap is not None else goal + MAX_OVERSHOOT_C
    found: list[Combo] = []

    def walk(i: int, chosen: list[dict], total: int) -> None:
        if total >= goal and chosen:
            found.append(_combo(chosen, total, goal, scores))
        if i == len(pool) or len(chosen) >= MAX_UNITS:
            return
        item, price = pool[i], cents(pool[i]["price"])
        singles = item["role"] in ONE_OF
        if total + price <= limit and not (singles and any(c["role"] == item["role"] for c in chosen)):
            walk(i + 1, chosen + [item], total + price)
        walk(i + 1, chosen, total)

    walk(0, [], 0)
    found.sort(key=lambda c: -c.utility)
    return found[:top_n]


def _combo(chosen: list[dict], total: int, goal: int, scores: ItemScores) -> Combo:
    # priemer na položku (viac kúskov zhodu nezvyšuje), potom pokuta za prečerpanie prahu
    utility = sum(scores.score(it) - NEUTRAL for it in chosen) / len(chosen) - OVERSHOOT_PENALTY * ((total - goal) / 100)
    return Combo(utility, total, [(it, 1) for it in chosen])
