"""Mesačný report: potenciál (pracovné dni × 2 × 2,40 €) vs. získané dotácie a nevyužité € (spec kap. 3.3)."""
from __future__ import annotations

import time
from collections import defaultdict
from decimal import Decimal

from ..money import dec
from database import LedgerRepository
from ..subsidy import MIN_THRESHOLD, SUBSIDY_VALUE, subsidy_band, workdays

NEAR_MISS_MAX = Decimal("1.00")  # "ušlo o pár centov" = chýbalo najviac 1 €
NO_PURCHASE = {"entries": [], "eligible": 0.0, "total": 0.0}


def day_money(day: dict) -> dict:
    """Peniaze dňa z evidencie (všetky prevádzky): útrata, dotácie podľa tabuľky a koľko reálne zaplatil.

    V diere tabuľky pásiem (non-ideal A) počet dotácií ani doplatok nehádame: None + gap=True."""
    eligible, total = dec(day["eligible"]), dec(day["total"])
    band = subsidy_band(eligible)
    gap = band.status == "gap"
    value = None if gap else band.value_or_zero
    return {"total": float(total), "eligible": float(eligible), "gap": gap,
            "subsidies": None if gap else band.count, "subsidy_value": None if value is None else float(value),
            "paid": None if value is None else float(total - value),
            "extra": [{"canteen": e["canteen"], "amount": e["amount"], "note": e["note"]}
                      for e in day["entries"] if e["source"] != "basket"]}  # nákupy mimo košíka (káva v bufete)


class ReportService:
    def __init__(self, ledger: LedgerRepository):
        self.ledger = ledger

    def monthly(self, uid: int, month: str | None = None, today: str | None = None) -> dict:
        today = today or time.strftime("%Y-%m-%d")
        month = month or today[:7]
        stats = self.ledger.month(uid, month)
        days = workdays(int(month[:4]), int(month[5:7]))
        past = [d for d in days if d <= today]
        limit = stats["limit"]
        earned = min(stats["earned"], limit)
        near_miss = self._near_misses(stats["days"], today)
        # do tooltipu grafu: koľko zaplatil, dotácia a objednávka (jedlá z potvrdených košíkov)
        money = self.ledger.days(uid, days[0], days[-1]) if days else {}
        eaten = defaultdict(list)
        for it in self.ledger.eaten(uid, days[0], days[-1]) if days else []:
            eaten[it["date"]].append({"name": it["name"], "qty": it["qty"]})
        return {
            "month": month, "workdays": len(days), "workdays_past": len(past),
            "limit": limit, "earned": earned, "earned_value": float(SUBSIDY_VALUE * earned),
            "max_value": float(SUBSIDY_VALUE * limit),
            "unused": limit - earned, "unused_value": float(SUBSIDY_VALUE * (limit - earned)),
            "possible_so_far": len(past) * 2,
            "unused_so_far_value": float(SUBSIDY_VALUE * max(0, len(past) * 2 - earned)),
            "limit_reached": stats["earned"] >= limit,  # non-ideal E
            "days": [{"date": d, **stats["days"].get(d, {"eligible": 0, "total": 0, "subsidies": 0, "gap": False}),
                      "future": d > today, "money": day_money(money.get(d, NO_PURCHASE)), "items": eaten[d]}
                     for d in days],
            "near_miss": near_miss,
            "lost_by_near_miss": float(SUBSIDY_VALUE * len(near_miss)),
            "data_kind": "seed + simulované nákupy",
        }

    @staticmethod
    def _near_misses(days: dict, today: str) -> list[dict]:
        """Minulé dni, keď dotácia ušla o pár centov."""
        out = []
        for date, day in days.items():
            missing = MIN_THRESHOLD - dec(day["eligible"])
            if date < today and day["eligible"] > 0 and 0 < missing <= NEAR_MISS_MAX:
                out.append({"date": date, "eligible": day["eligible"], "missing": float(missing)})
        return out
