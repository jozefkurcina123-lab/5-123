"""AI odporúčanie: z lístka a profilu poskladá top 3 návrhy pre každý stupeň dotácie.

Postup: AI anotácia a párovanie príloh -> tvrdé filtre a zhoda s preferenciami -> prehľadávanie
kombinácií v každej jedálni -> top 3 podľa kritérií -> krátke vysvetlenie od AI.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal

from database import LedgerRepository, ProfileRepository, User

from ..ai.annotator import MenuAnnotator
from ..ai.pairing import PairingScorer, PairScores
from ..ai.preferences import PreferenceMatcher
from ..menu import MenuService, unpriced_warning
from ..menu.roles import Role
from ..money import ZERO, dec, eur
from ..planner.explain import explain_option
from ..planner.meals import nutrition, split_meals
from ..planner.optimizer import Combo, ComboSearch
from ..planner.ranking import rank_with_preferred
from ..planner.scoring import ItemScores, score_items
from ..profiles import Prefs
from ..subsidy import MIN_THRESHOLD, TIERS, subsidy_band

TOP_N_PER_CANTEEN = 12  # z toho sa potom vyberajú víťazi kritérií


class NoMenu(Exception):
    """Pre deň/jedáleň nie je žiadna ponuka."""


@dataclass(frozen=True)
class TierPlan:
    """Čo hľadáme: index stupňa v TIERS (None = bez dotácie) a počet jedál."""
    tier_index: int | None
    meals: int

    @property
    def tier_number(self) -> int:
        return 0 if self.tier_index is None else self.tier_index + 1


ONE_MEAL, TWO_MEALS, NO_SUBSIDY = TierPlan(0, 1), TierPlan(1, 2), TierPlan(None, 1)
# "1".."8" = konkrétny počet dotácií (1 jedlo na 1 dotáciu), "auto" = porovnať 1 vs 2
TIER_CHOICES = {str(i + 1): [TierPlan(i, i + 1)] for i in range(len(TIERS))} | {"auto": [ONE_MEAL, TWO_MEALS]}


@dataclass
class Request:
    date: str | None
    canteens: list[str]           # prázdne = všetky jedálne
    craving: str
    tier: str
    prefs: Prefs | None = None


@dataclass
class Context:
    menu: dict
    canteens: list[dict]
    prefs: Prefs
    scores: ItemScores
    pairs: PairScores
    base: Decimal                 # dnešné dotovateľné nákupy z evidencie
    base_value: Decimal           # dotácia, ktorú by dnes dostal aj bez tohto nákupu
    notices: list[str] = field(default_factory=list)


class RecommendService:
    def __init__(self, menus: MenuService, annotator: MenuAnnotator, pairing: PairingScorer,
                 matcher: PreferenceMatcher, preferences: ProfileRepository, ledger: LedgerRepository):
        self.menus = menus
        self.annotator = annotator
        self.pairing = pairing
        self.matcher = matcher
        self.preferences = preferences
        self.ledger = ledger

    def recommend(self, user: User | None, req: Request) -> dict:
        started = time.time()
        prefs = self.preferences.get(user.id)[2] if user else (req.prefs or Prefs())
        ctx = self._context(req, user.id if user else None, prefs)
        plans = self._tier_plans(req.tier, prefs, ctx)
        # ručný výber jedální vo "Viac možností" má prednosť pred obľúbenými z profilu
        preferred = [] if req.canteens else prefs.preferred_canteens
        options = [opt for canteen in ctx.canteens if self._canteen_eligible(canteen, req, plans, preferred, ctx.scores)
                   for plan in plans for opt in self._options(canteen, plan, ctx)]
        has_prefs = bool(prefs.dislikes.strip() or req.craving.strip())
        options = rank_with_preferred(options, preferred, prefs, has_prefs, ctx.notices)
        explained = _best_match(options) if has_prefs else None
        explanation = self.matcher.explain(explained, options, prefs.dislikes, req.craving) if explained else ""
        return {
            "date": ctx.menu["date"], "model": self.matcher.llm.model, "seconds": round(time.time() - started, 1),
            "explanation": explanation, "options": options, "notices": ctx.notices,
            "explained_index": options.index(explained) if explained else None,
            "profile": {"id": user.id, "name": user.name, "prefs": prefs.model_dump()} if user else None,
            "scores": self._public_scores(ctx),
        }

    # --- príprava
    def _context(self, req: Request, uid: int | None, prefs: Prefs) -> Context:
        menu = self.menus.get(req.date)
        canteens = [c for c in menu["canteens"] if c["items"] and (not req.canteens or c["name"] in req.canteens)]
        if not canteens:
            raise NoMenu("Pre tento deň/jedáleň nie je žiadna ponuka.")
        self.annotator.enrich([it for c in canteens for it in c["items"]])
        pairs = self.pairing.scores(canteens)
        food = [it for c in canteens for it in c["items"] if it["role"] != Role.PACKAGING]
        base = dec(self.ledger.day(uid, menu["date"])["eligible"]) if uid is not None else ZERO
        ctx = Context(menu=menu, canteens=canteens, prefs=prefs, scores=score_items(food, prefs, self.matcher, req.craving),
                      pairs=pairs, base=base, base_value=subsidy_band(base).value_or_zero)
        warning = unpriced_warning(canteens)
        if warning:
            ctx.notices.append(warning)
        return ctx

    @staticmethod
    def _tier_plans(tier: str, prefs: Prefs, ctx: Context) -> list[TierPlan]:
        """Ktoré stupne dotácie hľadať podľa voľby, profilu a rozpočtu (+ oznamy pre používateľa)."""
        plans = TIER_CHOICES.get(tier, [ONE_MEAL])
        if prefs.one_meal_only:
            plans = [p for p in plans if p.meals == 1] or [ONE_MEAL]
        if ctx.base:
            ctx.notices.append(f"Započítavam dnešné nákupy z evidencie ({eur(ctx.base)}), prah dotácie je o to bližšie.")
        if prefs.max_budget is None:
            return plans
        budget = dec(prefs.max_budget)
        if budget < MIN_THRESHOLD:  # non-ideal G: s týmto rozpočtom dotáciu nedosiahne
            ctx.notices.append(f"S rozpočtom {eur(budget)} nedosiahneš hranicu {eur(MIN_THRESHOLD)} pre dotáciu. "
                               f"Návrh je bez dotácie.")
            return [NO_SUBSIDY]
        affordable = [p for p in plans if TIERS[p.tier_index].threshold <= budget]
        if len(affordable) < len(plans):
            missing = max(p.tier_index for p in plans if p not in affordable)
            if not affordable:  # zvolený vysoký stupeň: ukáž najvyšší, na ktorý rozpočet stačí
                best = max(i for i, t in enumerate(TIERS) if t.threshold <= budget)
                affordable = [TierPlan(best, best + 1)]
            shown = max(p.tier_index for p in affordable) + 1
            ctx.notices.append(f"Rozpočet {eur(budget)} nestačí na {missing + 1} {_subsidies(missing + 1)} "
                               f"({eur(TIERS[missing].threshold)}), ukazujem {shown} {_subsidies(shown)}.")
        return affordable

    @staticmethod
    def _canteen_eligible(canteen: dict, req: Request, plans: list[TierPlan], preferred: list[str],
                          scores: ItemScores) -> bool:
        """Kaviarne bez hlavných jedál iba ak si ich používateľ vybral (ručne alebo ako obľúbenú),
        ide o návrh bez dotácie alebo má položky, ktoré AI podľa chuti označila ako jedlo (zákusky)."""
        return (bool(req.canteens) or canteen["name"] in preferred or plans == [NO_SUBSIDY]
                or any(it["role"] == Role.MAIN or scores.is_craving_main(it) for it in canteen["items"]))

    # --- návrhy
    def _options(self, canteen: dict, plan: TierPlan, ctx: Context) -> list[dict]:
        target = ZERO if plan.tier_index is None else TIERS[plan.tier_index].threshold
        if plan.tier_index is not None and ctx.base:
            if ctx.base >= target:
                return []  # tento stupeň už dnes máš z iných nákupov
            target -= ctx.base
        search = ComboSearch(canteen["items"], ctx.scores, ctx.pairs, ctx.prefs, allow_snacks=plan == NO_SUBSIDY)
        return [self._option(canteen, plan, target, combo, ctx)
                for combo in search.best(target, plan.meals, top_n=TOP_N_PER_CANTEEN)]

    @staticmethod
    def _option(canteen: dict, plan: TierPlan, target: Decimal, combo: Combo, ctx: Context) -> dict:
        total = Decimal(combo.total_cents) / 100
        band = subsidy_band(total + ctx.base)  # skutočné pásmo dňa podľa tabuľky, nie predpoklad
        refund = band.value_or_zero - ctx.base_value  # o koľko viac ti vrátia vďaka tomuto nákupu
        return {
            "canteen": canteen["name"], "open": canteen["open"], "close": canteen["close"],
            "tier": plan.tier_number, "threshold": float(target), "refund": float(refund),
            "subsidies": band.count, "total": float(total), "pay": float(total - refund),
            "overshoot": float(total - target), "utility": round(combo.utility, 2),
            "rank": round(combo.utility, 2) / plan.meals,  # porovnateľné medzi stupňami: úžitok na 1 jedlo
            "items": [{**it, "qty": q, **_score_view(it, ctx.scores)} for it, q in combo.items],
            **split_meals(combo.items, ctx.pairs, ctx.scores.as_main),
            "nutrition": nutrition(combo.items),
            "why": explain_option(combo.items, total + ctx.base, band, canteen, ctx.scores, ctx.pairs, ctx.menu),
            "base": float(ctx.base),
        }

    @staticmethod
    def _public_scores(ctx: Context) -> dict:
        food = [it for c in ctx.canteens for it in c["items"] if it["role"] != Role.PACKAGING]
        return {it["id"]: _score_view(it, ctx.scores) for it in food}


def _subsidies(n: int) -> str:
    """Slovenské skloňovanie: 1 dotáciu, 2-4 dotácie, 5+ dotácií."""
    return "dotáciu" if n == 1 else "dotácie" if n < 5 else "dotácií"


def _best_match(options: list[dict]) -> dict | None:
    """Návrh, ktorý najlepšie sedí s preferenciami (kritérium "Najlepšia zhoda"), inak ten s najvyšším úžitkom."""
    if not options:
        return None
    return next((o for o in options if o["criterion"]["key"] == "match"), max(options, key=lambda o: o["rank"]))


def _score_view(item: dict, scores: ItemScores) -> dict:
    """Skóre položky tak, ako ho vracia API (vylúčené položky bez zdroja rozhodnutia o prílohe)."""
    if item["id"] in scores.hard_excluded:
        return {"score": 0, "needs_side": False}
    return {"score": scores.score(item), "needs_side": item["needs_side"], "side_src": item["side_src"]}
