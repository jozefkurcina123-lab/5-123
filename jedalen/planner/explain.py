"""Explain log pre panel "Prečo tento výber?" - každý údaj s pôvodom: merané / odhad AI / simulácia (spec kap. 7)."""
from __future__ import annotations

from decimal import Decimal

from ..ai.pairing import PAIR_MIN, PairScores, assign_sides
from ..menu.roles import Role
from ..money import dec, eur
from ..subsidy import SUBSIDY_VALUE, BandResult
from .meals import nutrition
from .optimizer import Chosen, units
from .scoring import ItemScores

MAX_REJECTED = 8


def explain_option(chosen: Chosen, day_total: Decimal, band: BandResult, canteen: dict, scores: ItemScores,
                   pairs: PairScores, menu: dict) -> dict:
    return {
        "prices": _prices(chosen, menu),
        "calc": _calculation(day_total, band),
        "next": _next_threshold(day_total, band, canteen, scores),
        "sides": _sides(chosen, pairs),
        "rejected": _rejected(chosen, canteen, scores, pairs),
        "estimate_confidence": nutrition(chosen)["confidence"],
    }


def _prices(chosen: Chosen, menu: dict) -> dict:
    """Ceny = merané z webu (alebo z uloženej kópie)."""
    return {"source": menu.get("source", "live"), "scraped_at": menu.get("scraped_at"),
            "items": [{"name": it["name"], "qty": q, "price": it["price"]} for it, q in chosen]}


def _calculation(day_total: Decimal, band: BandResult) -> dict:
    """Pásmo dotácie a vzorec = simulácia podľa tabuľky TUKE."""
    if band.hi:
        band_range = f"{eur(band.lo)} - {eur(band.hi)}"
    else:
        band_range = f"{eur(band.lo)} a viac" if band.lo else None
    return {"total": float(day_total), "count": band.count, "value": float(band.value_or_zero),
            "range": band_range, "formula": f"{band.count} × {eur(SUBSIDY_VALUE)} = {eur(band.value_or_zero)}"}


def _next_threshold(day_total: Decimal, band: BandResult, canteen: dict, scores: ItemScores) -> dict | None:
    """Koľko chýba do ďalšej dotácie a čo z lístka to dorovná."""
    if not band.next_lo:
        return None
    missing = band.next_lo - day_total
    fillers = sorted((it for it in canteen["items"]
                      if it["role"] not in (Role.PACKAGING, Role.MAIN) and scores.allowed(it)
                      and dec(it["price"]) >= missing), key=lambda it: it["price"])
    tip = {"name": fillers[0]["name"], "price": fillers[0]["price"]} if fillers else None
    return {"threshold": float(band.next_lo), "missing": float(missing), "tip": tip}


def _sides(chosen: Chosen, pairs: PairScores) -> list[dict]:
    """Ku každému jedlu: príloha, skóre párovania a kto rozhodol, či ju potrebuje."""
    mains = [it for it in units(chosen) if it["role"] == Role.MAIN]
    side_items = [it for it in units(chosen) if it["role"] == Role.SIDE]
    who = lambda m: {"src": m.get("side_src", "rule"), "reason": (m.get("side_check") or {}).get("reason", "")}
    out = [{"main": m["name"], "side": s["name"], "pair_score": score, **who(m)}
           for m, s, score in assign_sides([m for m in mains if m.get("needs_side")], side_items, pairs) or []]
    out += [{"main": m["name"], "side": None, **who(m)} for m in mains if not m.get("needs_side")]
    return out


def _rejected(chosen: Chosen, canteen: dict, scores: ItemScores, pairs: PairScores) -> list[dict]:
    """Hlavné jedlá tejto jedálne, ktoré v návrhu nie sú, a prečo."""
    chosen_ids = {it["id"] for it, _ in chosen}
    sides = [it for it in canteen["items"] if it["role"] == Role.SIDE]
    rejected = []
    for it in canteen["items"]:
        if it["role"] != Role.MAIN or it["id"] in chosen_ids:
            continue
        reason = scores.reasons.get(it["id"])
        if not reason and it.get("needs_side"):
            best = max(((pairs.score(it, s), s["name"]) for s in sides), default=None)
            if best is None:
                reason = "potrebuje prílohu, ale jedáleň dnes žiadnu nemá"
            elif best[0] < PAIR_MIN:
                reason = f"žiadna vhodná príloha (najlepšia {best[1]}, {best[0]}/10)"
        rejected.append({"name": it["name"], "price": it["price"],
                         "reason": reason or "iná kombinácia vyšla lepšie (nižší doplatok alebo menšie prečerpanie)"})
    return rejected[:MAX_REJECTED]
