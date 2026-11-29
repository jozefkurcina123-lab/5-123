"""Výber top 3 návrhov, každý víťaz iného kritéria (spec kap. 3.3):
najnižší doplatok / najviac bielkovín / najbližšie k rozpočtu (bez rozpočtu: najlepšia zhoda)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..menu.roles import is_sauce
from ..money import dec, eur
from ..profiles import Prefs
from ..subsidy import TIERS

LEAN_OVERSHOOT = 1.5  # "tesne nad prahom": bielkoviny nehľadáme v kombináciách nafúknutých položkami navyše
# poradie kariet na obrazovke: najlepšia zhoda prvá, najnižší doplatok druhý. Vyberá sa v poradí _criteria
# (najlacnejší prvý), aby "o X € menej ako ďalší najlacnejší návrh" na karte doplatku vždy platilo.
DISPLAY_ORDER = {"match": 0, "cheapest": 1, "protein": 2, "budget": 3}


@dataclass(frozen=True)
class Criterion:
    key: str
    label: str
    sort_key: Callable[[dict], tuple]
    lean_only: bool = False


def _criteria(prefs: Prefs) -> list[Criterion]:
    criteria = [
        Criterion("cheapest", "Najnižší doplatok", lambda o: (o["pay"], -o["rank"])),
        Criterion("protein", "Najviac bielkovín", lambda o: (-o["nutrition"]["protein_g"], o["pay"]), lean_only=True),
    ]
    if prefs.max_budget is not None:
        budget = prefs.max_budget
        criteria.append(Criterion("budget", "Najbližšie k rozpočtu", lambda o: (budget - o["total"], -o["rank"])))
    else:
        # najprv zhoda s chuťou a preferenciami (fit), cena až potom - na cenu je "Najnižší doplatok"
        criteria.append(Criterion("match", "Najlepšia zhoda", lambda o: (-o.get("fit", 0), -o["rank"], o["pay"])))
    return criteria


def _signature(option: dict) -> tuple:
    return tuple(sorted((i["id"], i["qty"]) for i in option["items"]))


def pick_top3(options: list[dict], prefs: Prefs, has_prefs: bool) -> list[dict]:
    """Pre každý stupeň dotácie 3 navzájom rôzne návrhy s kritériom a zdôvodnením."""
    out = []
    for tier in range(len(TIERS) + 1):  # 0 = bez dotácie, 1..8 = počet dotácií
        pool = [o for o in options if o["tier"] == tier]
        if prefs.one_meal_only:  # žiadne kritérium nesmie prebiť "všetko v jednom jedle"
            pool = [o for o in pool if all(is_sauce(i) for i in o["extras"])] or pool
        if not pool:
            continue
        lean = [o for o in pool if o["overshoot"] <= LEAN_OVERSHOOT] or pool
        used: set[tuple] = set()
        winners = []
        for crit in _criteria(prefs):
            candidates = [o for o in sorted(lean if crit.lean_only else pool, key=crit.sort_key)
                          if _signature(o) not in used]
            if not candidates:
                continue
            winner = dict(candidates[0])
            used.add(_signature(winner))
            winner["criterion"] = {"key": crit.key, "label": crit.label,
                                   "detail": criterion_detail(crit.key, winner, pool, prefs, has_prefs)}
            winners.append(winner)
        out += sorted(winners, key=lambda o: DISPLAY_ORDER[o["criterion"]["key"]])
    return out


def rank_with_preferred(options: list[dict], preferred: list[str], prefs: Prefs, has_prefs: bool,
                        notices: list[str]) -> list[dict]:
    """Top 3 najprv z obľúbených jedální (group="preferred"), potom top 3 zo všetkých (group="all")
    bez kombinácií, ktoré už sú medzi obľúbenými."""
    if not preferred:
        return [{**o, "group": "all"} for o in pick_top3(options, prefs, has_prefs)]
    favourite = set(preferred)
    top = [{**o, "group": "preferred"} for o in pick_top3([o for o in options if o["canteen"] in favourite],
                                                          prefs, has_prefs)]
    if not top:
        notices.append("Tvoje obľúbené jedálne dnes nemajú návrh, ukazujem najlepšie zo všetkých.")
    shown = {(o["canteen"], _signature(o)) for o in top}
    rest = pick_top3([o for o in options if (o["canteen"], _signature(o)) not in shown], prefs, has_prefs)
    return top + [{**o, "group": "all"} for o in rest]


def criterion_detail(key: str, option: dict, pool: list[dict], prefs: Prefs, has_prefs: bool) -> str:
    """Krátke zdôvodnenie, prečo kartička vyhrala svoje kritérium (čísla presne z výpočtu)."""
    if key == "cheapest":
        next_cheapest = min((o["pay"] for o in pool if o is not option and o["pay"] > option["pay"]), default=None)
        text = f"Zaplatíš {eur(option['pay'])}"
        if next_cheapest is None:
            return text + "."
        return text + f", o {eur(dec(next_cheapest) - dec(option['pay']))} menej ako ďalší najlacnejší návrh."
    if key == "protein":
        protein, goal = option["nutrition"]["protein_g"], prefs.min_protein_g
        if not goal:
            return f"~{protein} g bielkovín (odhad AI), najviac z kombinácií tesne nad prahom."
        status = f"cieľ {goal} g splnený." if protein >= goal else f"do cieľa {goal} g chýba ~{goal - protein} g."
        return f"~{protein} g bielkovín (odhad AI), {status}"
    if key == "budget":
        budget = dec(prefs.max_budget)
        return f"Minieš {eur(option['total'])} z rozpočtu {eur(budget)}, ostane {eur(budget - dec(option['total']))}."
    if has_prefs:
        return "Najlepšie sedí s tvojimi preferenciami a prílohy k jedlám pasujú najlepšie."
    return f"Tesne nad prahom ({eur(option['overshoot'])} navyše) a s najlepšie spárovanými prílohami."
