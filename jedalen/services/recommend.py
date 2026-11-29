"""AI odporúčanie: z lístka a profilu poskladá top 3 návrhy pre každý stupeň dotácie.

Postup: AI anotácia a párovanie príloh -> tvrdé filtre a zhoda s preferenciami -> prehľadávanie
kombinácií v každej jedálni -> top 3 podľa kritérií -> krátke vysvetlenie od AI.
"""
from __future__ import annotations

import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal

from database import LedgerRepository, ProfileRepository, User

from ..ai.annotator import MenuAnnotator
from ..ai.pairing import PairingScorer, PairScores
from ..ai.preferences import PreferenceMatcher
from ..menu import MenuService, unpriced_warning
from ..menu.roles import Role
from ..money import ZERO, cents, dec, eur
from ..planner.craving import (
    SWEET_PROBE,
    hits_craving,
    has_craving_main,
    pick_sweet_treat,
    pick_treat,
    sweet_mains,
    treat_words,
    wants_sweet,
)
from ..planner.explain import explain_option
from ..planner.meals import nutrition, split_meals
from ..planner.optimizer import Combo, ComboSearch
from ..planner.ranking import rank_with_preferred
from ..planner.scoring import NEUTRAL, ItemScores, score_items
from ..planner.sweet_meal import sweet_combos
from ..planner.supplement import compatible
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
MAX_OFFERED_TIER = 4  # vyššie stupne ponúkame nie: jedna jedáleň ich nevie poskladať (strop prečerpania, počet porcií)


def _plans_for(tier_index: int) -> list[TierPlan]:
    """Stupeň dotácie znamená prah denného súčtu, nie počet jedál: dosiahne sa ním 1 až N jedál (2× dotácia môže
    byť jedno väčšie jedlo aj dve), návrhy s rôznym počtom jedál sa porovnávajú medzi sebou."""
    return [TierPlan(tier_index, meals) for meals in range(1, tier_index + 2)]


# "1".."4" = konkrétny stupeň dotácie, "auto" = porovnať 1. a 2. stupeň; neznáma voľba = "auto"
TIER_CHOICES = {str(i + 1): _plans_for(i) for i in range(MAX_OFFERED_TIER)} | {"auto": _plans_for(0) + _plans_for(1)}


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
    craving: Craving | None = None  # dnešná chuť bez hlavného jedla -> povinná položka na chuť (planner/craving.py)
    sweetness: ItemScores | None = None  # AI sladkosť jedál (len pri sladkej chuti), aj pre doplnok z inej jedálne
    sweet_probe: Future | None = None    # súbežne spustená otázka na sladkosť (výsledok pre _sweetness)


@dataclass
class Craving:
    """Ako ktorá jedáleň zodpovedá dnešnej chuti (len ak používateľ nejakú napísal)."""
    text: str
    sweet: bool = False                                     # chce niečo sladké (prísnejšie pravidlo, planner/craving)
    with_main: set[str] = field(default_factory=set)        # má hlavné jedlo na chuť (sladké: sladké nemäsité)
    treats: dict[str, dict] = field(default_factory=dict)   # položka na chuť (dezert); bez with_main povinná v návrhu
    must_any: dict[str, set[str]] = field(default_factory=dict)  # sladké: aspoň jedna z nich (sladké jedlo / dezert)
    nothing: set[str] = field(default_factory=set)          # nemá hlavné jedlo ani nič iné na chuť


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
        # voľba „všetko v jednom jedle“ je z UI odstránená, ale v starých profiloch môže ostať zapnutá a potichu
        # by prebíjala zvolený stupeň dotácie (2 dotácie -> 1 jedlo), preto sa neberie do úvahy
        prefs = prefs.model_copy(update={"one_meal_only": False})
        ctx = self._context(req, user.id if user else None, prefs)
        plans = self._tier_plans(req.tier, prefs, ctx)
        # ručný výber jedální vo "Viac možností" má prednosť pred obľúbenými z profilu
        preferred = [] if req.canteens else prefs.preferred_canteens
        canteens = [c for c in ctx.canteens if self._canteen_eligible(c, req, plans, preferred)]
        if wants_sweet(req.craving):  # "niečo sladké (s rybou)": sladké musí byť v návrhu, hodnotí sa zvlášť
            ctx.sweetness = self._sweetness(ctx.canteens, ctx)  # aj jedálne mimo návrhov: slúžia ako doplnok
            ctx.craving = _sweet_craving(req.craving, canteens, ctx.sweetness)
        else:
            ctx.craving = _craving(req.craving, canteens, ctx.scores)
        options = [opt for canteen in canteens for plan in plans for opt in self._options(canteen, plan, ctx)]
        if ctx.craving and ctx.craving.sweet:  # sladký obed zo sladkých vecí (aj v kaviarni bez hlavných jedál)
            options += [opt for canteen in ctx.canteens for plan in plans for opt in self._sweet_meals(canteen, plan, ctx)]
        if ctx.craving and ctx.craving.sweet:  # kto chce niečo sladké, musí ho dostať: návrhy bez sladkého von,
            options = [o for o in options if _sweet_items(o, ctx.craving)] or options  # ak sladké vôbec niekde je
        has_prefs = bool(prefs.dislikes.strip() or req.craving.strip())
        options = rank_with_preferred(options, preferred, prefs, has_prefs, ctx.notices)
        explained = _best_match(options) if has_prefs else None
        facts = _craving_notices(ctx, options, explained)
        explanation = (self.matcher.explain(explained, options, prefs.dislikes, req.craving, facts=facts)
                       if explained else "")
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
        probe = None
        if wants_sweet(req.craving):  # otázka na sladkosť beží súbežne s hodnotením chuti
            with ThreadPoolExecutor(max_workers=1) as pool:
                probe = pool.submit(self.matcher.match, food, prefs.dislikes, SWEET_PROBE)
                scores = score_items(food, prefs, self.matcher, req.craving)
        else:
            scores = score_items(food, prefs, self.matcher, req.craving)
        ctx = Context(menu=menu, canteens=canteens, prefs=prefs, scores=scores, pairs=pairs, base=base,
                      base_value=subsidy_band(base).value_or_zero, sweet_probe=probe)
        warning = unpriced_warning(canteens)
        if warning:
            ctx.notices.append(warning)
        return ctx

    @staticmethod
    def _tier_plans(tier: str, prefs: Prefs, ctx: Context) -> list[TierPlan]:
        """Ktoré stupne dotácie hľadať podľa voľby, profilu a rozpočtu (+ oznamy pre používateľa)."""
        plans = TIER_CHOICES.get(tier, TIER_CHOICES["auto"])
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
                affordable = _plans_for(best)
            shown = max(p.tier_index for p in affordable) + 1
            ctx.notices.append(f"Rozpočet {eur(budget)} nestačí na {missing + 1} {_subsidies(missing + 1)} "
                               f"({eur(TIERS[missing].threshold)}), ukazujem {shown} {_subsidies(shown)}.")
        return affordable

    @staticmethod
    def _canteen_eligible(canteen: dict, req: Request, plans: list[TierPlan], preferred: list[str]) -> bool:
        """Kaviarne bez hlavných jedál iba ak si ich používateľ vybral (ručne alebo ako obľúbenú)
        alebo ide o návrh bez dotácie."""
        return bool(req.canteens) or canteen["name"] in preferred or plans == [NO_SUBSIDY] or any(it["role"] == Role.MAIN for it in canteen["items"])

    def _sweetness(self, canteens: list[dict], ctx: Context) -> ItemScores:
        """Ako je ktoré jedlo sladké (AI 0-10), nezávisle od zvyšku chuti; vylúčené profilom = 0.
        Otázka na AI sa spúšťa už v _context súbežne s hodnotením chuti (šetrí čakanie)."""
        food = [it for c in canteens for it in c["items"] if it["role"] != Role.PACKAGING]
        sweet = ctx.sweet_probe.result() if ctx.sweet_probe else {}
        return ItemScores(scores={it["id"]: sweet.get(it["id"], 0.0) if ctx.scores.allowed(it) else 0.0 for it in food})

    # --- návrhy
    def _options(self, canteen: dict, plan: TierPlan, ctx: Context) -> list[dict]:
        target = ZERO if plan.tier_index is None else TIERS[plan.tier_index].threshold
        if plan.tier_index is not None and ctx.base:
            if ctx.base >= target:
                return []  # tento stupeň už dnes máš z iných nákupov
            target -= ctx.base
        craving, name = ctx.craving, canteen["name"]
        treat = craving.treats.get(name) if craving else None
        must = craving.must_any.get(name) if craving else None
        ceiling = _tier_ceiling(plan, ctx.base)
        search = lambda goal=target, cap=ceiling, **extra: ComboSearch(
            canteen["items"], ctx.scores, ctx.pairs, ctx.prefs, allow_snacks=plan == NO_SUBSIDY, **extra).best(
            goal, plan.meals, top_n=TOP_N_PER_CANTEEN, max_total=cap)
        combos = []
        if must:  # sladké: jedáleň má sladké hlavné jedlo -> v návrhu je ono alebo dezert
            combos = search(must_any=must)
        elif treat:  # jedáleň nemá hlavné jedlo na chuť: dezert je v každom návrhu, ráta sa do prahu dotácie
            combos = search(required=treat)
        satisfied = bool(combos) or bool(craving and name in craving.with_main)  # chuť je splnená v tejto jedálni
        if not combos:  # bez chuti, alebo sa jedlo na chuť nezmestí (rozpočet) -> bežné hľadanie
            treat, combos = None, search()
        combos = [c for c in combos if subsidy_band(Decimal(c.total_cents) / 100 + ctx.base).status != "gap"]
        public_treat = {key: treat[key] for key in ("id", "name", "price", "role")} if treat else None
        options = [{**self._option(canteen, plan, target, combo, ctx),
                    "treat": public_treat if treat and any(it["id"] == treat["id"] for it, _ in combo.items) else None}
                   for combo in combos]
        # chuť, ktorú jedáleň nemá (alebo má len menej sladký dezert): položka z inej jedálne, ktorá sa ráta do prahu
        pick = None
        if craving and len(ctx.canteens) > 1 and plan.tier_index is not None:
            pick = self._sweeter_elsewhere(canteen, treat, ctx) if satisfied else self._craving_supplement(canteen, ctx)
        extra = []
        if pick:
            price = dec(pick[0]["price"])
            plain = search(goal=max(ZERO, target - price), cap=None if ceiling is None else ceiling - price)
            plain = [c for c in plain if not (treat and any(it["id"] == treat["id"] for it, _ in c.items))]
            extra = [v for c in plain if (v := self._supplement_variant(canteen, plan, c, pick, ctx))]
        return options + extra

    def _sweet_meals(self, canteen: dict, plan: TierPlan, ctx: Context) -> list[dict]:
        """Návrhy len zo sladkých vecí jednej jedálne (planner/sweet_meal.py); len pre 1. a 2. stupeň dotácie."""
        if plan.tier_index is None or plan.tier_index > 1 or plan.meals != 1:
            return []
        # chuť obsahuje aj niečo slané ("kura s ryžou, sladký dezert"): jedlo na chuť existuje, sladký obed nestačí
        if any(it["role"] == Role.MAIN and hits_craving(it, ctx.scores) for c in ctx.canteens for it in c["items"]):
            return []
        target = TIERS[plan.tier_index].threshold
        if ctx.base:
            if ctx.base >= target:
                return []
            target -= ctx.base
        caps = [c for c in (_tier_ceiling(plan, ctx.base),
                            None if ctx.prefs.max_budget is None else dec(ctx.prefs.max_budget)) if c is not None]
        out = []
        for combo in sweet_combos(canteen["items"], ctx.scores, ctx.sweetness, target, min(caps) if caps else None,
                                  TOP_N_PER_CANTEEN):
            if subsidy_band(Decimal(combo.total_cents) / 100 + ctx.base).status == "gap":
                continue
            first = combo.items[0][0]
            out.append({**self._option(canteen, plan, target, combo, ctx), "sweet_meal": True,
                        "treat": {key: first[key] for key in ("id", "name", "price", "role")}})
        return out

    # --- doplnok z inej jedálne (planner/supplement.py)
    @staticmethod
    def _sweeter_elsewhere(canteen: dict, local_treat: dict | None, ctx: Context) -> tuple[dict, dict] | None:
        """Sladká chuť: dezert z inej jedálne, ak je jasne sladší ako miestny (o 1+ bod AI sladkosti; či je niečo
        naozaj maškrta alebo len príloha, posudzuje AI v prompte). Jedáleň bez miestneho dezertu rieši
        _craving_supplement."""
        if not (ctx.craving and ctx.craving.sweet and local_treat) or canteen["name"] in ctx.craving.with_main:
            return None
        local = ctx.sweetness.score(local_treat)
        best = None
        for other in ctx.canteens:
            treat = pick_sweet_treat(other, ctx.sweetness) if compatible(canteen, other) else None
            if not treat:
                continue
            if ctx.sweetness.score(treat) >= local + 1 and (
                    best is None or (-ctx.sweetness.score(treat), treat["price"]) < best[0]):
                best = ((-ctx.sweetness.score(treat), treat["price"]), (treat, other))
        return best[1] if best else None

    @staticmethod
    def _craving_supplement(canteen: dict, ctx: Context) -> tuple[dict, dict] | None:
        """Najlepšia položka na dnešnú chuť z inej jedálne, ktorú sa dá navštíviť spolu s touto."""
        craving, best = ctx.craving, None
        for other in ctx.canteens:
            if not compatible(canteen, other):
                continue
            if craving.sweet:
                treat, scores = pick_sweet_treat(other, ctx.sweetness), ctx.sweetness
            else:
                treat, scores = pick_treat(other, ctx.scores), ctx.scores
            if treat and (best is None or (-scores.score(treat), treat["price"]) < best[0]):
                best = ((-scores.score(treat), treat["price"]), (treat, other))
        return best[1] if best else None

    def _supplement_variant(self, canteen: dict, plan: TierPlan, combo: Combo, pick: tuple[dict, dict],
                            ctx: Context) -> dict | None:
        total = Decimal(combo.total_cents) / 100
        item, other = pick
        price = dec(item["price"])
        if ctx.prefs.max_budget is not None and total + price > dec(ctx.prefs.max_budget):
            return None
        band = subsidy_band(total + price + ctx.base)
        if band.status == "gap" or band.count != plan.tier_number:
            return None  # návrh musí ostať vo zvolenom stupni a nesmie pristáť v diere tabuľky
        target = ZERO if plan.tier_index is None else max(ZERO, TIERS[plan.tier_index].threshold - ctx.base)
        new_combo = Combo(combo.utility + (ctx.scores.score(item) - NEUTRAL), combo.total_cents + cents(price),
                          [*combo.items, (item, 1)])
        variant = self._option(canteen, plan, target, new_combo, ctx)
        public = {key: item[key] for key in ("id", "name", "price", "role")}
        text = f"„{item['name']}“ na tvoju chuť tu nie je, preto je pridané z {other['name']}."
        return {**variant, "treat": public, "canteens": [canteen["name"], other["name"]],
                "supplement": {"canteen": other["name"], "open": other["open"], "close": other["close"],
                               "item": public, "kind": "craving", "text": text}}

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
            # zhoda s chuťou a preferenciami bez ceny (súčet AI zhody nad neutrálnu 5): "Najlepšia zhoda"
            # priemer na kus, nie súčet: viac položiek navyše zhodu nezvyšuje (inak by sa jedlo vypchávalo)
            "fit": round(sum((ctx.scores.score(it) - NEUTRAL) * q for it, q in combo.items)
                         / sum(q for _, q in combo.items), 2),
            "items": [{**it, "qty": q, **_score_view(it, ctx.scores)} for it, q in combo.items],
            **split_meals(combo.items, ctx.pairs),
            "nutrition": nutrition(combo.items),
            "why": explain_option(combo.items, total + ctx.base, band, canteen, ctx.scores, ctx.pairs, ctx.menu),
            "base": float(ctx.base),
        }

    @staticmethod
    def _public_scores(ctx: Context) -> dict:
        food = [it for c in ctx.canteens for it in c["items"] if it["role"] != Role.PACKAGING]
        return {it["id"]: _score_view(it, ctx.scores) for it in food}


def _tier_ceiling(plan: TierPlan, base: Decimal) -> Decimal | None:
    """Najvyššia suma nákupu, pri ktorej denný súčet ešte patrí do zvoleného stupňa (tesne pod prahom ďalšieho).
    Bez toho by povinný dezert či prečerpanie posunuli návrh o stupeň vyššie, než si používateľ zvolil."""
    if plan.tier_index is None or plan.tier_index + 1 >= len(TIERS):
        return None
    return TIERS[plan.tier_index + 1].threshold - base - Decimal("0.01")


def _subsidies(n: int) -> str:
    """Slovenské skloňovanie: 1 dotáciu, 2-4 dotácie, 5+ dotácií."""
    return "dotáciu" if n == 1 else "dotácie" if n < 5 else "dotácií"


def _craving(text: str, canteens: list[dict], scores: ItemScores) -> Craving | None:
    """Rozdelí jedálne podľa dnešnej chuti: majú hlavné jedlo na chuť / majú aspoň dezert na chuť / nemajú nič."""
    if not text.strip():
        return None
    craving = Craving(text.strip())
    for canteen in canteens:
        if has_craving_main(canteen, scores):
            craving.with_main.add(canteen["name"])
        elif treat := pick_treat(canteen, scores):
            craving.treats[canteen["name"]] = treat
        else:
            craving.nothing.add(canteen["name"])
    return craving


def _sweet_craving(text: str, canteens: list[dict], sweetness: ItemScores) -> Craving:
    """Sladké: jedáleň so sladkým (nemäsitým) hlavným jedlom -> návrh musí mať sladké jedlo alebo dezert;
    bez neho je povinný dezert; bez dezertu nemá nič sladké."""
    craving = Craving(text.strip(), sweet=True)
    for canteen in canteens:
        name, mains, treat = canteen["name"], sweet_mains(canteen, sweetness), pick_sweet_treat(canteen, sweetness)
        if treat:
            craving.treats[name] = treat
        if mains:
            craving.with_main.add(name)
            craving.must_any[name] = {it["id"] for it in mains} | ({treat["id"]} if treat else set())
        elif not treat:
            craving.nothing.add(name)
    return craving


def _sweet_items(option: dict, craving: Craving) -> list[str]:
    """Názvy položiek návrhu, ktoré sú naozaj sladké (sladké hlavné jedlo alebo dezert na chuť)."""
    if option.get("sweet_meal"):  # sladký obed: sladké je všetko v ňom
        return [it["name"] for it in option["items"]]
    sweet_ids = set(craving.must_any.get(option["canteen"], ())) | ({option["treat"]["id"]} if option.get("treat") else set())
    return [it["name"] for it in option["items"] if it["id"] in sweet_ids]


def _craving_notices(ctx: Context, options: list[dict], explained: dict | None) -> list[str]:
    """Hlavné upozornenie o chuti do ctx.notices (len za jedálne, ktoré sú vo výsledných návrhoch) a poznámka
    na kartu (`craving_note`), keď v jej jedálni nie je nič na chuť alebo sa dezert nezmestí do rozpočtu -
    to sa týka len tej karty, nie všetkých návrhov.
    Vracia overené fakty pre AI vysvetlenie (smie ich povedať, inak netvrdí, čo v ponuke nie je)."""
    craving = ctx.craving
    if not craving or not options:
        return []
    shown = {o["canteen"] for o in options}
    with_main = sorted(craving.with_main & shown)
    treated = [o["treat"] for o in options if o.get("treat") and o["canteen"] not in craving.with_main]
    acc, rel, nom = treat_words(treated) if treated else ("", "", "")
    added = f" a pridal k nemu {acc}, {rel} tvojej chuti zodpovedá. {nom} sa započítava do dotácie."
    # sladké: "sladké hlavné jedlo" (chuť môže byť zložená, napr. "sladké s rybou" - ryba v ponuke je)
    main_on_craving = "sladké hlavné jedlo" if craving.sweet else f"hlavné jedlo na tvoju chuť „{craving.text}“"
    facts = []
    if not with_main:
        # "ktoré by sedelo s profilom": jedlo na chuť môže v lístku byť, ale profil ho vylúčil (alergén, diéta)
        if treated or not craving.sweet:
            text = (f"Dnešná ponuka neobsahuje {main_on_craving}, ktoré by sedelo s tvojím profilom. "
                    f"Jedlo som preto vyskladal podľa tvojich preferencií" + (added if treated else "."))
        elif any(name in craving.treats for name in shown):  # dezert v ponuke je, ale nezmestí sa (rozpočet)
            text = (f"Dnešná ponuka neobsahuje {main_on_craving}, ktoré by sedelo s tvojím profilom, a dezert sa "
                    f"do návrhov nezmestí. Jedlo som preto vyskladal podľa tvojich preferencií.")
        else:
            text = ("Dnešná ponuka neobsahuje nič sladké, čo by sedelo s tvojím profilom. "
                    "Jedlo som preto vyskladal podľa tvojich preferencií.")
        ctx.notices.append(text)
        facts.append(f"V dnešnej ponuke nie je {main_on_craving.replace('tvoju ', '')}, ktoré profil dovoľuje.")
    elif treated:
        ctx.notices.append(f"{main_on_craving[0].upper()}{main_on_craving[1:]} majú dnes len: {', '.join(with_main)}. "
                           f"Inde som jedlo vyskladal podľa tvojich preferencií" + added)
    budget = f" do rozpočtu {eur(ctx.prefs.max_budget)}" if ctx.prefs.max_budget is not None else ""
    for o in options:
        if o.get("treat") or (_sweet_items(o, craving) if craving.sweet else o["canteen"] in craving.with_main):
            continue
        treat = craving.treats.get(o["canteen"])
        if treat:
            o["craving_note"] = f"„{treat['name']}“ na tvoju chuť sa sem{budget} nezmestí."
        elif o["canteen"] in craving.must_any:
            o["craving_note"] = f"Sladké jedlo sa sem{budget} nezmestí."
        elif not craving.sweet:  # pri sladkom sú karty bez sladkého len vtedy, keď nie je nikde - povie to upozornenie
            o["craving_note"] = "V tejto jedálni dnes nie je nič na tvoju chuť."
    if explained and craving.sweet:
        # AI inak vyhlási za sladkú aj zemiakovú kašu - povieme jej presne, čo je v návrhu sladké
        sweet = _sweet_items(explained, craving)
        facts.append(f"Sladké je v tomto návrhu iba: {', '.join(sweet)}; nič iné v ňom sladké nie je." if sweet
                     else "V tomto návrhu nie je nič sladké.")
    if explained and explained.get("treat") and not explained.get("sweet_meal") and explained["canteen"] not in craving.with_main:
        # bez mena jedálne: jedálne, ktoré chuti nezodpovedajú, nevypisujeme (len všeobecne)
        facts.append(f"Hlavné jedlo na túto chuť tu nie je, preto je k jedlu pridaná položka "
                     f"„{explained['treat']['name']}“, ktorá chuti zodpovedá; jej cena sa započítava do dotácie.")
    return facts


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
