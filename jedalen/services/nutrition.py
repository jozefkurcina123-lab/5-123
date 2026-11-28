"""Sledovanie kcal a bielkovín z toho, čo študent naozaj zjedol.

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

WEEK_DAYS = 7

Lookup = Callable[[str], dict | None]  # názov jedla -> anotácia (alebo None)


def summarize(items: list[dict], lookup: Lookup) -> dict:
    """Súčet kcal a bielkovín za zoznam jedál {name, qty}. Jedlá bez odhadu AI sa iba spočítajú."""
    lines, kcal, protein, unknown, confidence = [], 0.0, 0.0, 0, 1.0
    for it in items:
        a = lookup(it["name"]) or {}
        qty = it.get("qty", 1)
        if has_macros(a):
            kcal += a["kcal"] * qty
            protein += a["protein_g"] * qty
            confidence = min(confidence, a.get("confidence", 1.0))
            lines.append({"name": it["name"], "qty": qty, "kcal": round(a["kcal"] * qty),
                          "protein_g": round(a["protein_g"] * qty, 1), "estimated": True})
        else:
            unknown += 1
            lines.append({"name": it["name"], "qty": qty, "kcal": None, "protein_g": None, "estimated": False})
    return {"kcal": round(kcal), "protein_g": round(protein, 1), "items": lines, "unknown_items": unknown,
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
        week = []
        for offset in range(WEEK_DAYS):
            day = (first + timedelta(days=offset)).isoformat()
            total = summarize([it for it in eaten if it["date"] == day], self.lookup)
            week.append({"date": day, "kcal": total["kcal"], "protein_g": total["protein_g"],
                         "has_data": bool(total["items"])})
        active = [d for d in week if d["has_data"]]
        prefs = self.preferences.get(uid)[2]
        return {
            "date": date,
            "today": summarize([it for it in eaten if it["date"] == date], self.lookup),
            "week": week,
            "average": {"kcal": round(sum(d["kcal"] for d in active) / len(active)) if active else 0,
                        "protein_g": round(sum(d["protein_g"] for d in active) / len(active), 1) if active else 0,
                        "days": len(active)},
            "targets": {"kcal": prefs.kcal_target or None, "protein_g": prefs.min_protein_g or None},
            "label": "Odhad AI",
        }
