"""Pravidlá dotácie presne podľa tabuľky "Dotácie pre študentov a doktorandov TUKE".

Obaly a zálohované PET fľaše sa nerátajú. Denné sumy sa sčítavajú naprieč prevádzkami.
Mesačný strop je pracovné dni × 2 dotácie.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, NamedTuple

from .money import CENT, ZERO


class Band(NamedTuple):
    lo: Decimal
    hi: Decimal | None  # vrátane; None = bez hornej hranice
    count: int


SUBSIDY_VALUE = Decimal("2.40")
BANDS = [  # presne ako v tabuľke TUKE, vrátane jej dier (15,60-16,79 € a 20,60-20,99 €)
    Band(Decimal("4.20"), Decimal("8.39"), 1), Band(Decimal("8.40"), Decimal("12.59"), 2),
    Band(Decimal("12.60"), Decimal("15.59"), 3), Band(Decimal("16.80"), Decimal("20.59"), 4),
    Band(Decimal("21.00"), Decimal("25.19"), 5), Band(Decimal("25.20"), Decimal("29.39"), 6),
    Band(Decimal("29.40"), Decimal("33.59"), 7), Band(Decimal("33.60"), None, 8),
]
MIN_THRESHOLD = BANDS[0].lo


class Tier(NamedTuple):
    """Stupeň, ktorý ponúka optimalizátor: 1 až 8 dotácií za deň (prah = spodok pásma z tabuľky)."""
    threshold: Decimal
    value: Decimal


TIERS = [Tier(band.lo, SUBSIDY_VALUE * band.count) for band in BANDS]


@dataclass(frozen=True)
class BandResult:
    """Výsledok zaradenia denného súčtu do pásma.

    status: none = pod 4,20 €, ok = v pásme, gap = v diere tabuľky (pravidlá ho nedefinujú,
    preto nehádame - non-ideal A; count a value sú vtedy None).
    """
    status: Literal["none", "ok", "gap"]
    count: int | None
    value: Decimal | None
    lo: Decimal | None = None
    hi: Decimal | None = None
    next_lo: Decimal | None = None
    below: Band | None = None  # pri diere: pásmo pod ňou
    above: Band | None = None  # pri diere: pásmo nad ňou

    @property
    def value_or_zero(self) -> Decimal:
        return self.value if self.value is not None else ZERO

    @property
    def safe_count(self) -> int:
        """Počet dotácií; v diere iba isté nižšie pásmo."""
        return self.count if self.count is not None else self.below.count


def subsidy_band(eligible: Decimal) -> BandResult:
    """Zaradí dotovateľný denný súčet do pásma podľa tabuľky."""
    eligible = eligible.quantize(CENT)
    if eligible < MIN_THRESHOLD:
        return BandResult("none", 0, ZERO, next_lo=MIN_THRESHOLD)
    for i, band in enumerate(BANDS):
        upper = BANDS[i + 1] if i + 1 < len(BANDS) else None
        if band.lo <= eligible and (band.hi is None or eligible <= band.hi):
            return BandResult("ok", band.count, SUBSIDY_VALUE * band.count, band.lo, band.hi,
                              next_lo=upper.lo if upper else None)
        if upper and band.hi < eligible < upper.lo:
            return BandResult("gap", None, None, next_lo=upper.lo, below=band, above=upper)
    raise AssertionError("unreachable")


def workdays(year: int, month: int) -> list[str]:
    """Pracovné dni (po-pi) v mesiaci ako ISO dátumy. Štátne sviatky nezohľadňujeme."""
    days = range(1, calendar.monthrange(year, month)[1] + 1)
    return [f"{year:04d}-{month:02d}-{d:02d}" for d in days if calendar.weekday(year, month, d) < 5]


def monthly_limit(month: str) -> int:
    """Maximálny počet dotácií v mesiaci 'YYYY-MM': pracovné dni × 2."""
    return len(workdays(int(month[:4]), int(month[5:7]))) * 2
