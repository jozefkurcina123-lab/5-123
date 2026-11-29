"""Doplnok z inej jedálne: k návrhu z jednej jedálne pribudne jedna položka z druhej.

Dôvod: chuť, ktorú primárna jedáleň nemá ("koláčik" k obedu z jedálne bez dezertov). Denná dotácia sa počíta
zo súčtu cez všetky prevádzky, takže doplnok sa do nej ráta, ale počet dotácií nikdy nezmení (zvolený stupeň platí).

Tu sú len deterministické pravidlá: ktoré jedálne sa dajú skombinovať (otváracie hodiny, mesto).
Výber položky na chuť robí planner/craving.py.
"""
from __future__ import annotations

MIN_OVERLAP_MIN = 30              # aspoň toľko minút musia byť obe jedálne súčasne otvorené
REMOTE_MARKERS = ("Prešov",)      # jedálne v inom meste sa s košickými nekombinujú (heuristika podľa názvu)


def _minutes(clock: str | None) -> int | None:
    """'11:30' -> 690; prázdne alebo neplatné -> None."""
    try:
        hours, minutes = (clock or "").split(":")[:2]
        return int(hours) * 60 + int(minutes)
    except ValueError:
        return None


def hours_overlap(a: dict, b: dict, min_minutes: int = MIN_OVERLAP_MIN) -> bool:
    """Sú obe jedálne aspoň `min_minutes` súčasne otvorené? Neznáme alebo nulové hodiny = nie."""
    a_open, a_close, b_open, b_close = (_minutes(a.get("open")), _minutes(a.get("close")),
                                        _minutes(b.get("open")), _minutes(b.get("close")))
    if None in (a_open, a_close, b_open, b_close) or a_close <= a_open or b_close <= b_open:
        return False
    return min(a_close, b_close) - max(a_open, b_open) >= min_minutes


def same_area(a: dict, b: dict) -> bool:
    """Obe jedálne sú v rovnakom meste (Prešov je od Košíc ďaleko)."""
    remote = lambda canteen: any(marker in canteen["name"] for marker in REMOTE_MARKERS)
    return remote(a) == remote(b)


def compatible(primary: dict, other: dict) -> bool:
    """Dá sa k návrhu z `primary` pridať položka z `other`?"""
    return primary["name"] != other["name"] and same_area(primary, other) and hours_overlap(primary, other)
