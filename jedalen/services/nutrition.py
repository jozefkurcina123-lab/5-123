"""Sledovanie kcal a živín (bielkoviny, sacharidy, tuky, vláknina, cukry, soľ) z toho, čo študent naozaj zjedol.

Zjedené = položky z nákupov potvrdených v appke (košík -> „Pridať nákup“), takže netreba nič zapisovať ručne.
Makrá sú **Odhad AI** z cache anotácií (podľa názvu jedla); jedlo bez odhadu sa nepočíta a appka to povie.
Ručne zadané nákupy (káva v bufete) nemajú názov jedla z lístka, preto v súčte nie sú.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date as Date
from datetime import timedelta

from database import LedgerRepository, ProfileRepository

from ..ai.annotator import has_macros
from .report import NO_PURCHASE, day_money

WEEK_DAYS = 7

Lookup = Callable[[str], dict | None]  # názov jedla -> anotácia (alebo None)


NUTRIENTS = ("kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "salt_g")  # + cukry, soľ


def _round(key: str, value: float) -> float:
    return round(value) if key == "kcal" else round(value, 1)


def summarize(items: list[dict], lookup: Lookup) -> dict:
    """Súčet kcal a makier za zoznam jedál {name, qty}. Jedlá bez odhadu AI sa iba spočítajú."""
    totals = dict.fromkeys(NUTRIENTS, 0.0)
    lines, unknown, confidence = [], 0, 1.0
    for it in items:
        a = lookup(it["name"]) or {}
        qty = it.get("qty", 1)
        if has_macros(a):
            line = {key: _round(key, a.get(key, 0) * qty) for key in NUTRIENTS}  # .get: staršia cache bez S/T/V
            for key in NUTRIENTS:
                totals[key] += a.get(key, 0) * qty
            confidence = min(confidence, a.get("confidence", 1.0))
            lines.append({"name": it["name"], "qty": qty, **line, "estimated": True})
        else:
            unknown += 1
            lines.append({"name": it["name"], "qty": qty, **dict.fromkeys(NUTRIENTS), "estimated": False})
    return {**{key: _round(key, totals[key]) for key in NUTRIENTS}, "items": lines, "unknown_items": unknown,
            "confidence": round(confidence, 2) if lines and unknown < len(lines) else None}


class NutritionService:
    def __init__(self, ledger: LedgerRepository, preferences: ProfileRepository, lookup: Lookup):
        self.ledger = ledger
        self.preferences = preferences
        self.lookup = lookup

    def overview(self, uid: int, date: str) -> dict:
        """Deň `date` (s položkami) + 7 dní končiacich týmto dňom a priemer za dni, kedy niečo zjedol."""
        last = Date.fromisoformat(date)
        first = last - timedelta(days=WEEK_DAYS - 1)
        eaten = self.ledger.eaten(uid, first.isoformat(), last.isoformat())
        money = self.ledger.days(uid, first.isoformat(), last.isoformat())
        week = []
        for offset in range(WEEK_DAYS):
            day = (first + timedelta(days=offset)).isoformat()
            total = summarize([it for it in eaten if it["date"] == day], self.lookup)
            week.append({"date": day, **{key: total[key] for key in NUTRIENTS}, "has_data": bool(total["items"]),
                         "items": [{"name": it["name"], "qty": it["qty"]} for it in total["items"]],
                         "money": day_money(money.get(day, NO_PURCHASE))})
        active = [d for d in week if d["has_data"]]
        prefs = self.preferences.get(uid)[2]
        return {
            "date": date,
            "today": summarize([it for it in eaten if it["date"] == date], self.lookup),
            "week": week,
            "average": {**{key: _round(key, sum(d[key] for d in active) / len(active)) if active else 0
                           for key in NUTRIENTS}, "days": len(active)},
            "targets": {"kcal": prefs.kcal_target or None, "protein_g": prefs.min_protein_g or None},
            "label": "Odhad AI",
        }
