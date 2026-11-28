"""Prezentácia kombinácie: rozdelenie na jedlá (jedlo + jeho príloha/omáčka) a súčet makier."""
from __future__ import annotations

from ..ai.annotator import UNKNOWN, has_macros
from ..ai.pairing import PairScores, assign_sides
from ..menu.roles import Role, is_sauce
from .optimizer import CRAVING_PER_MEAL, Chosen, units


def nutrition(chosen: Chosen) -> dict:
    """Súčet AI odhadov makier a kcal. Položky s neznámymi makrami sa nerátajú, len sa spočítajú."""
    known = [(it["ai"], q) for it, q in chosen if has_macros(it.get("ai", {}))]
    grams = lambda key: round(sum(a.get(key, 0) * q for a, q in known))  # .get: staršia cache bez S/T/V
    return {
        "protein_g": grams("protein_g"),
        "carbs_g": grams("carbs_g"),
        "fat_g": grams("fat_g"),
        "fiber_g": grams("fiber_g"),
        "sugar_g": grams("sugar_g"),
        "salt_g": round(sum(a.get("salt_g", 0) * q for a, q in known), 1),  # soľ na desatiny gramu
        "kcal": round(sum(a["kcal"] * q for a, q in known)),
        "confidence": round(min((a["confidence"] for a, _ in known), default=0), 2),
        "unknown_items": sum(q for it, q in chosen if not has_macros(it.get("ai", {}))),
    }


def split_meals(chosen: Chosen, pairs: PairScores, as_main: set[str] | frozenset[str] = frozenset()) -> dict:
    """{"meals": [[jedlo, príloha, omáčka], ...], "extras": [polievka, šalát, ...]}
    `as_main`: položky, ktoré AI podľa chuti označila ako jedlo (napr. zákusky) - tvoria vlastné jedlo."""
    all_units = units(chosen)
    craving = [it for it in all_units if it["id"] in as_main]
    all_units = _without(all_units, craving)
    # v kaviarni bez hlavných jedál hrá rolu jedla bageta/panini (rovnako ako v optimalizátore)
    mains = ([it for it in all_units if it["role"] == Role.MAIN]
             or ([] if craving else [it for it in all_units if it["role"] == Role.SNACK]))
    rest = _without(all_units, mains)
    sides = [it for it in rest if it["role"] == Role.SIDE]
    sauces = [it for it in rest if is_sauce(it)]
    # priradenie ide v poradí jedál (rovnaké jedlo 2× = dve samostatné porcie, každá so svojou prílohou)
    assigned = iter(assign_sides([m for m in mains if m.get("needs_side")], sides, pairs) or [])
    meals = []
    for main in mains:
        meal = [main]
        if main.get("needs_side") and (pick := next(assigned, None)):
            meal.append(pick[1])
            if sauces:
                meal.append(sauces.pop(0))
        meals.append(meal)
    extras = _without(all_units, [it for meal in meals for it in meal])
    meals += [craving[i:i + CRAVING_PER_MEAL] for i in range(0, len(craving), CRAVING_PER_MEAL)]
    return {"meals": [[_public(it) for it in meal] for meal in meals], "extras": [_public(it) for it in extras]}


def _without(items: list[dict], remove: list[dict]) -> list[dict]:
    rest = list(items)
    for it in remove:
        rest.remove(it)
    return rest


def _public(item: dict) -> dict:
    """Položka tak, ako ju potrebuje frontend (vrátane toho, kto rozhodol o prílohe)."""
    return {"id": item["id"], "name": item["name"], "price": item["price"], "role": item["role"],
            "ai": item.get("ai", UNKNOWN), "needs_side": item.get("needs_side", False),
            "side_src": item.get("side_src", "rule"), "side_reason": (item.get("side_check") or {}).get("reason", "")}
