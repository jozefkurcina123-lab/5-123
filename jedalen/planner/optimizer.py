"""Prehľadávanie kombinácií jednej jedálne: suma >= prah, jedlá s rozumnými prílohami, čo najmenšie prečerpanie.

Všetky sumy sú v celých centoch (presne). Výsledok je zoradený podľa úžitku (utility).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ..ai.annotator import has_macros
from ..ai.pairing import PairScores, assign_sides
from ..menu.roles import Role, is_sauce
from ..money import cents
from ..profiles import Prefs
from .scoring import NEUTRAL, ItemScores

MAX_QTY = {Role.MAIN: 2, Role.SOUP: 2, Role.SIDE: 2, Role.SALAD: 2, Role.DESSERT: 2, Role.DRINK: 2,
           Role.SNACK: 2, Role.EXTRA: 1, Role.OTHER: 1}
MAX_OVERSHOOT_C = 300       # ďalej ako 3 € nad prahom nehľadáme
OVERSHOOT_PENALTY = 2.5     # úžitok za každé euro nad prahom
PAIR_WEIGHT = 0.8           # klasické dvojice jedlo+príloha majú prednosť
DUPLICATE_PENALTY = 1.5     # dve rovnaké polievky/prílohy sú zvláštne
EXTRA_ITEM_PENALTY = 2.0    # "všetko v jednom jedle"
MAX_NODES = 150_000         # strop prehľadávania pre 3-8 jedál (3-8 dotácií), inak by DFS explodovalo;
CRAVING_PER_MEAL = 3        # sladký obed = 1-3 položky, ktoré AI podľa chuti označila ako jedlo
EXACT_MEALS = 2             # 1-2 jedlá sa prehľadávajú úplne (presný výsledok ako doteraz)

Chosen = list[tuple[dict, int]]  # [(položka, počet kusov)]


@dataclass
class Combo:
    utility: float
    total_cents: int
    items: Chosen


def _subsidy_eligible(item: dict) -> bool:
    """Podľa anotácie (pravidlo TUKE v apply_measured_rules); položka bez anotácie sa považuje za dotovateľnú."""
    return item.get("ai", {}).get("is_subsidy_eligible", True)


def units(chosen: Chosen) -> list[dict]:
    """Kombinácia rozbalená na jednotlivé kusy (2× stehno = dve porcie)."""
    return [it for it, qty in chosen for _ in range(qty)]


class ComboSearch:
    def __init__(self, items: list[dict], scores: ItemScores, pairs: PairScores, prefs: Prefs | None = None,
                 allow_snacks: bool = False):
        self.scores = scores
        self.pairs = pairs
        self.prefs = prefs
        # obal ani zálohovaná PET fľaša sa do dotácie nepočítajú (non-ideal F) - nesmú "dorovnať" prah
        self.candidates = sorted((it for it in items if it["role"] != Role.PACKAGING and _subsidy_eligible(it)
                                  and scores.allowed(it)), key=lambda it: -it["price"])
        has_main = any(it["role"] == Role.MAIN or scores.is_craving_main(it) for it in self.candidates)
        # v kaviarni bez hlavných jedál (alebo bez dotácie) je jedlom aj bageta/panini
        self.main_roles = {Role.MAIN} if has_main and not allow_snacks else {Role.MAIN, Role.SNACK}
        self._distinct_mains = len({it["name"] for it in self.candidates if self._is_main(it)})

    def best(self, target: Decimal, meals: int, top_n: int = 3) -> list[Combo]:
        """Najlepšie kombinácie so sumou >= target a presne `meals` hlavnými jedlami."""
        self._target, self._meals = cents(target), meals
        self._limit = self._target + MAX_OVERSHOOT_C
        if self.prefs and self.prefs.max_budget is not None:  # rozpočet je tvrdý strop (spec 3.2)
            self._limit = min(self._limit, cents(self.prefs.max_budget))
        self._max_items = 4 + 2 * meals
        self._results: list[Combo] = []
        self._nodes = 0
        self._node_limit = None if meals <= EXACT_MEALS else MAX_NODES
        self._search(0, [], 0, 0)
        return _unique_top(self._results, top_n)

    # --- prehľadávanie do hĺbky s orezaním podľa ceny a počtu položiek
    def _search(self, i: int, chosen: Chosen, total: int, count: int) -> None:
        self._nodes += 1
        if self._node_limit is not None and self._nodes > self._node_limit:
            return  # najlepšie doteraz nájdené kombinácie
        if total >= self._target:
            self._evaluate(chosen, total)  # pokračujeme ďalej, väčšia kombinácia môže sedieť lepšie
        if i == len(self.candidates) or count >= self._max_items:
            return
        item = self.candidates[i]
        many_mains = self._distinct_mains >= self._meals and not self._is_craving_main(item)
        max_qty = 1 if self._is_main(item) and many_mains else MAX_QTY.get(item["role"], 1)
        for qty in range(max_qty, 0, -1):
            new_total = total + qty * cents(item["price"])
            if new_total <= self._limit and count + qty <= self._max_items:
                chosen.append((item, qty))
                self._search(i + 1, chosen, new_total, count + qty)
                chosen.pop()
        self._search(i + 1, chosen, total, count)

    def _evaluate(self, chosen: Chosen, total: int) -> None:
        if not self._is_valid_meal(chosen):
            return
        needy = [it for it in units(chosen) if self._is_main(it) and it.get("needs_side")]
        assignment = assign_sides(needy, [it for it in units(chosen) if it["role"] == Role.SIDE], self.pairs)
        if needy and assignment is None:
            return  # príloha sa k jedlu nehodí (napr. pečené stehno + kysnutá knedľa)
        # poradie sčítania je zámerne stabilné, aby rovnaké vstupy dali vždy rovnaké poradie návrhov
        utility = sum((score - NEUTRAL) * PAIR_WEIGHT for _, _, score in assignment or [])
        utility = self._add_preference_utility(utility, chosen)
        utility -= OVERSHOOT_PENALTY * ((total - self._target) / 100)  # prečerpanie v eurách
        for penalty in self._profile_penalties(chosen):
            utility -= penalty
        self._results.append(Combo(utility, total, list(chosen)))

    def _is_main(self, item: dict) -> bool:
        return item["role"] in self.main_roles or self._is_craving_main(item)

    def _is_craving_main(self, item: dict) -> bool:
        return self.scores.is_craving_main(item)

    def _is_valid_meal(self, chosen: Chosen) -> bool:
        """Štruktúra jedla: správny počet hlavných jedál, každé jedlo s prílohou má práve jednu,
        najviac jedna polievka/dezert/nápoj na jedlo, omáčka iba k mäsu s prílohou."""
        count = lambda pred: sum(q for it, q in chosen if pred(it))
        craving = count(self._is_craving_main)
        meals = count(lambda it: self._is_main(it) and not self._is_craving_main(it)) + craving_meals(craving)
        need_side = count(lambda it: self._is_main(it) and it.get("needs_side"))
        return (meals == self._meals
                and count(lambda it: it["role"] == Role.SIDE) == need_side
                and count(is_sauce) <= need_side
                and count(lambda it: it["role"] == Role.SOUP) <= meals
                and count(lambda it: it["role"] == Role.DESSERT and not self._is_craving_main(it)) <= meals
                and count(lambda it: it["role"] == Role.DRINK) <= meals)

    def _add_preference_utility(self, utility: float, chosen: Chosen) -> float:
        for item, qty in chosen:
            utility += (self.scores.score(item) - NEUTRAL) * (1.5 if qty == 2 else 1)  # neutrálna = 0
            if qty == 2:
                utility -= DUPLICATE_PENALTY
        return utility

    def _profile_penalties(self, chosen: Chosen) -> list[float]:
        """Mäkké ciele z profilu (AI odhad makier) a "všetko v jednom jedle"."""
        if not self.prefs:
            return []
        known = [(it["ai"], q) for it, q in chosen if has_macros(it.get("ai", {}))]
        penalties = []
        goals = not (self.scores.override_goals and any(self._is_craving_main(it) for it, _ in chosen))
        if self.prefs.min_protein_g and goals:
            protein = sum(a["protein_g"] * q for a, q in known)
            penalties.append(max(0, self.prefs.min_protein_g - protein) / 5)  # každých 5 g pod cieľom = -1
        if self.prefs.kcal_target and goals:
            penalties.append(abs(self.prefs.kcal_target - sum(a["kcal"] * q for a, q in known)) / 250)
        if self.prefs.one_meal_only:
            extras = sum(q for it, q in chosen if not self._is_main(it) and it["role"] != Role.SIDE
                         and not is_sauce(it))
            penalties.append(EXTRA_ITEM_PENALTY * extras)
        return penalties


def craving_meals(count: int) -> int:
    """Koľko jedál tvorí `count` položiek, ktoré AI označila ako jedlo (po CRAVING_PER_MEAL na jedlo)."""
    return -(-count // CRAVING_PER_MEAL)


def _unique_top(results: list[Combo], top_n: int) -> list[Combo]:
    out, seen = [], set()
    for combo in sorted(results, key=lambda c: -c.utility):
        signature = tuple(sorted((it["id"], q) for it, q in combo.items))
        if signature not in seen:
            seen.add(signature)
            out.append(combo)
            if len(out) >= top_n:
                break
    return out
