"""Prevod medzi Decimal/€ v aplikácii a celými centami v databáze."""
from __future__ import annotations

from decimal import Decimal

from jedalen.money import cents, dec


def to_cents(value) -> int | None:
    """€ (Decimal, str, int alebo float z JSON) -> celé centy; None ostáva None."""
    return None if value is None else cents(value)


def from_cents(value: int | None) -> Decimal | None:
    return None if value is None else dec(value) / 100


def eur_float(value: int | None) -> float | None:
    """Centy -> float pre JSON odpoveď API (výpočty robíme v centoch/Decimal, nie tu)."""
    return None if value is None else float(from_cents(value))
