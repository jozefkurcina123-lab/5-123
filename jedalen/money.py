"""Peniaze vždy v Decimal alebo celých centoch, nikdy vo float aritmetike."""
from __future__ import annotations

from decimal import Decimal

ZERO = Decimal("0")
CENT = Decimal("0.01")


def dec(value) -> Decimal:
    """Bezpečný prevod (aj z float z JSON) na Decimal cez text, aby sa nezaniesla float chyba."""
    return value if isinstance(value, Decimal) else Decimal(str(value))


def cents(value) -> int:
    """Suma ako celé centy - presné a rýchle pre prehľadávanie kombinácií."""
    return int((dec(value) * 100).quantize(Decimal("1")))


def eur(value) -> str:
    """Slovenský formát sumy: 4,20 €."""
    return f"{dec(value):.2f}".replace(".", ",") + " €"
