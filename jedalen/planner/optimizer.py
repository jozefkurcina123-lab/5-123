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
                 allow_snacks: bool = False, required: dict | None = None, must_any: set[str] | None = None):
        self.scores = scores
        self.pairs = pairs
        self.prefs = prefs
        # povinná položka (dezert na dnešnú chuť, planner/craving.py) je v každej kombinácii, 1 kus,
        # a jej cena sa ráta do sumy aj do prahu dotácie
        self.required = required
        # aspoň jedna z týchto položiek musí byť v kombinácii (niečo sladké: sladké hlavné jedlo alebo dezert)
        self.must_any = must_any
        # obal ani zálohovaná PET fľaša sa do dotácie nepočítajú (non-ideal F) - nesmú "dorovnať" prah
        self.candidates = sorted((it for it in items if it["role"] != Role.PACKAGING and _subsidy_eligible(it)
                                  and scores.allowed(it) and not (required and it["id"] == required["id"])),
                                 key=lambda it: -it["price"])
        has_main = any(it["role"] == Role.MAIN for it in self.candidates)
        # v kaviarni bez hlavných jedál (alebo bez dotácie) je jedlom aj bageta/panini
        self.main_roles = {Role.MAIN} if has_main and not allow_snacks else {Role.MAIN, Role.SNACK}
        self._distinct_mains = len({it["name"] for it in self.candidates if self._is_main(it)})

    def best(self, target: Decimal, meals: int, top_n: int = 3, max_total: Decimal | None = None) -> list[Combo]:
        """Najlepšie kombinácie so sumou >= target a presne `meals` hlavnými jedlami; suma nepresiahne `max_total`
        (strop = tesne pod prahom ďalšieho stupňa dotácie, aby návrh nezmenil zvolený stupeň)."""
        self._target, self._meals = cents(target), meals
        # povinná položka (dezert na chuť) je navyše k jedlu: limit prečerpania sa posunie o jej cenu
        self._limit = self._target + MAX_OVERSHOOT_C + self._extra_limit()
        if self.prefs and self.prefs.max_budget is not None:  # rozpočet je tvrdý strop (spec 3.2)
            self._limit = min(self._limit, cents(self.prefs.max_budget))
        if max_total is not None:
            self._limit = min(self._limit, cents(max_total))
        self._max_items = 2 + 2 * meals  # jedlo + príloha + max. 2 doplnky na jedlo, nie vypchávka
        self._prepare_bounds(meals)
        self._results: list[Combo] = []
        self._nodes = 0
        self._node_limit = None if meals <= EXACT_MEALS else MAX_NODES
        if self.required:
            start = cents(self.required["price"])
            if start <= self._limit:  # inak sa povinná položka nezmestí (rozpočet) -> žiadna kombinácia
                self._search(0, [(self.required, 1)], start, 1)
        else:
            self._search(0, [], 0, 0)
        return _unique_top(self._results, top_n)

    def _prepare_bounds(self, meals: int) -> None:
        """Horné odhady z položiek od indexu i dole: koľko hlavných jedál a aká suma sa ešte dá pridať.
        Vetva, ktorá ich nemôže dosiahnuť, sa ukončí (inak by DFS pri 5+ dotáciách vyčerpalo limit krokov)."""
        n = len(self.candidates)
        self._main_cap, self._price_cap = [0] * (n + 1), [0] * (n + 1)
        for i in range(n - 1, -1, -1):
            item = self.candidates[i]
            qty = (1 if self._distinct_mains >= meals else MAX_QTY.get(item["role"], 1)) if self._is_main(item) \
                else MAX_QTY.get(item["role"], 1)
            self._main_cap[i] = self._main_cap[i + 1] + (qty if self._is_main(item) else 0)
            self._price_cap[i] = self._price_cap[i + 1] + qty * cents(item["price"])

    def _reach(self, i: int, slots: int) -> int:
        """Najviac, čo sa dá ešte pridať z položiek od i do `slots` voľných miest (kandidáti sú od najdrahšej)."""
        reach = 0
        for item in self.candidates[i:]:
            if slots <= 0:
                break
            qty = min(slots, MAX_QTY.get(item["role"], 1))
            reach += qty * cents(item["price"])
            slots -= qty
        return reach

    def _extra_limit(self) -> int:
        """O koľko centov smie návrh prekročiť bežný limit kvôli povinnému dezertu (nie hlavnému jedlu)."""
        if self.required:
            return cents(self.required["price"])
        if self.must_any:
            extras = [cents(it["price"]) for it in self.candidates if it["id"] in self.must_any and not self._is_main(it)]
            return max(extras, default=0)
        return 0

    # --- prehľadávanie do hĺbky s orezaním podľa ceny a počtu položiek
    def _search(self, i: int, chosen: Chosen, total: int, count: int) -> None:
        self._nodes += 1
        if self._node_limit is not None and self._nodes > self._node_limit:
            return  # najlepšie doteraz nájdené kombinácie
        mains = sum(q for it, q in chosen if self._is_main(it))
        if mains + self._main_cap[i] < self._meals or total + self._reach(i, self._max_items - count) < self._target:
            return  # zvyšné položky už nedoplnia dosť jedál ani prah
        if total >= self._target:
            self._evaluate(chosen, total)  # pokračujeme ďalej, väčšia kombinácia môže sedieť lepšie
        if i == len(self.candidates) or count >= self._max_items:
            return
        item = self.candidates[i]
        max_qty = 1 if self._is_main(item) and self._distinct_mains >= self._meals else MAX_QTY.get(item["role"], 1)
        for qty in range(max_qty, 0, -1):
            new_total = total + qty * cents(item["price"])
            if new_total <= self._limit and count + qty <= self._max_items and self._fits_caps(chosen, item, qty):
                chosen.append((item, qty))
                self._search(i + 1, chosen, new_total, count + qty)
                chosen.pop()
        self._search(i + 1, chosen, total, count)

    def _fits_caps(self, chosen: Chosen, item: dict, qty: int) -> bool:
        """Orezanie: viac hlavných jedál, príloh, polievok, dezertov či nápojov, než je jedál, nikdy nie je platné
        (_is_valid_meal ich odmietne). Bez toho DFS pri 5+ dotáciách vyčerpá limit krokov skôr, než nájde riešenie."""
        capped = self._is_main(item) or item["role"] in (Role.SIDE, Role.SOUP, Role.DESSERT, Role.DRINK)
        if not capped:
            return True
        same = lambda it: (self._is_main(it) if self._is_main(item) else it["role"] == item["role"])
        return sum(q for it, q in chosen if same(it)) + qty <= self._meals

    def _evaluate(self, chosen: Chosen, total: int) -> None:
        if not self._is_valid_meal(chosen):
            return
        if self.must_any and not any(it["id"] in self.must_any for it, _ in chosen):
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
        return item["role"] in self.main_roles

    def _is_valid_meal(self, chosen: Chosen) -> bool:
        """Štruktúra jedla: správny počet hlavných jedál, každé jedlo s prílohou má práve jednu,
        najviac jedna polievka/dezert/nápoj na jedlo, omáčka iba k mäsu s prílohou."""
        count = lambda pred: sum(q for it, q in chosen if pred(it))
        meals = count(self._is_main)
        need_side = count(lambda it: self._is_main(it) and it.get("needs_side"))
        return (meals == self._meals
                and count(lambda it: it["role"] == Role.SIDE) == need_side
                and count(is_sauce) <= need_side
                and count(lambda it: it["role"] == Role.SOUP) <= meals
                and count(lambda it: it["role"] == Role.DESSERT) <= meals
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
        if self.prefs.min_protein_g:
            protein = sum(a["protein_g"] * q for a, q in known)
            penalties.append(max(0, self.prefs.min_protein_g - protein) / 5)  # každých 5 g pod cieľom = -1
        if self.prefs.kcal_target:
            penalties.append(abs(self.prefs.kcal_target - sum(a["kcal"] * q for a, q in known)) / 250)
        if self.prefs.one_meal_only:
            extras = sum(q for it, q in chosen if not self._is_main(it) and it["role"] != Role.SIDE
                         and not is_sauce(it))
            penalties.append(EXTRA_ITEM_PENALTY * extras)
        return penalties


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
