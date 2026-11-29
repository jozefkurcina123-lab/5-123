"""Demo scenár (spec kap. 12) a non-ideal prípady A, D, E, F, G (spec kap. 8) cez skutočný košík a plánovač.

Bez databázy a AI: lístok, anotácia a evidencia sú falošné, ale dotovateľnosť (obal / PET) aj všetky
peniaze počíta skutočný kód (`apply_measured_rules`, `CartService`, `ComboSearch`, `subsidy_band`).
"""
import copy
from decimal import Decimal as D

from jedalen.ai.diet_rules import apply_measured_rules
from jedalen.ai.pairing import PairScores
from jedalen.menu.parser import parse_menu, unpriced_warning
from jedalen.planner.optimizer import ComboSearch
from jedalen.planner.scoring import ItemScores
from jedalen.profiles import Prefs
from jedalen.services.cart import CartService
from jedalen.services.recommend import NO_SUBSIDY, Context, RecommendService, TierPlan

DATE = "2026-11-30"


def item(i, name, price, role, category="Hlavné jedlá"):
    return {"id": i, "name": name, "price": price, "role": role, "category": category, "allergens": []}


MENU = {"date": DATE, "source": "live", "scraped_at": f"{DATE}T06:30:00", "days": [], "canteens": [
    {"name": "Jedáleň Němcovej", "color": "#00934b", "open": "11:00", "close": "14:00", "unpriced": [], "items": [
        item("main", "Zeleninové rizoto 400g", 3.80, "main"),
        item("dessert", "Puding 150g", 0.50, "dessert", "Dezerty"),
        item("salad", "Šalát z kapusty 150g", 1.10, "salad", "Šaláty"),
        item("main4", "Fliačky s kapustou 470g", 4.00, "main"),
        item("pet", "Kofola 0,5l PET záloha", 0.50, "drink", "Nápoje"),
        item("box", "Obal na jedlo", 0.30, "packaging", "Obaly"),
    ]},
]}


class FakeMenus:
    def get(self, date=None):
        return copy.deepcopy(MENU)


class RulesOnlyAnnotator:
    """Bez AI (makrá neznáme), dotovateľnosť podľa skutočného pravidla TUKE (obal / PET)."""

    def enrich(self, items):
        for it in items:
            it["ai"] = apply_measured_rules(it, {"status": "unknown"})


class FakeLedger:
    def __init__(self, eligible_today=0.0, earned_this_month=0, limit=40):
        self.eligible_today, self.earned, self.limit = eligible_today, earned_this_month, limit

    def day(self, uid, date):
        return {"date": date, "entries": [], "total": self.eligible_today, "eligible": self.eligible_today}

    def month(self, uid, month, exclude_date=None):
        return {"earned": self.earned, "limit": self.limit}


def cart(items, ledger=None, uid=None):
    service = CartService(FakeMenus(), RulesOnlyAnnotator(), ledger or FakeLedger())
    return service.simulate(uid, DATE, items, [])


def texts(result):
    return " | ".join(w["text"] for w in result["warnings"])


# --- demo scenár (spec kap. 12): 3,80 € pod prahom -> + 0,50 € -> 4,30 € -> 1 dotácia, zaplatí 1,90 €

def test_demo_main_alone_is_below_threshold():
    r = cart([("main", 1)])
    assert r["total"] == 3.80 and r["subsidies"] == 0 and r["pay"] == 3.80
    assert "Si 0,40 € pod hranicou 4,20 € - bez dotácie." in texts(r)
    assert r["next"]["missing"] == 0.40
    assert r["next"]["suggestions"][0]["name"] == "Puding 150g"           # najlacnejšie dorovnanie
    assert r["next"]["suggestions"][0]["pay_after"] == 1.90


def test_demo_adding_dessert_reaches_subsidy():
    r = cart([("main", 1), ("dessert", 1)])
    assert (r["total"], r["subsidies"], r["subsidy_value"], r["pay"]) == (4.30, 1, 2.40, 1.90)
    assert r["band_status"] == "ok"
    assert "Tesne nad prahom 4,20 €" in texts(r)


def test_demo_optimizer_picks_just_above_threshold():
    best = ComboSearch(FakeMenus().get()["canteens"][0]["items"], ItemScores(), PairScores({})).best(D("4.20"), meals=1)[0]
    assert sorted(it["name"] for it, _ in best.items) == ["Puding 150g", "Zeleninové rizoto 400g"]
    assert best.total_cents == 430


# --- A: súčet v diere tabuľky (15,60 - 16,79 €) sa nehádá

def test_gap_is_not_guessed_and_offers_two_variants():
    r = cart([("main4", 4)])                                                # 16,00 €
    assert r["band_status"] == "gap"
    assert r["subsidies"] is None and r["subsidy_value"] is None and r["pay"] is None
    assert "pravidlá TUKE nedefinujú" in texts(r)
    assert r["gap"]["below"]["subsidies"] == 3 and r["gap"]["above"]["subsidies"] == 4
    assert r["gap"]["above"]["add_at_least"] == 0.80                        # do 16,80 €


# --- D: položka bez ceny sa nezapočíta, ale appka upozorní

PRICELESS_HTML = """<html><body><h1>Jedálny lístok (30.11.2026)</h1>
<div class="jedalen-small jedalen-zelena"><h2>Bistro ZP</h2>
 <div class="group"><div class="row"><div class="header">Mäsité jedlá</div></div>
  <div class="row has_popup"><div class="data">Kur.steak 110g</div><div class="data">4,15 €</div></div>
  <div class="row has_popup"><div class="data">Rybie filé 120g</div><div class="data">cena na vyžiadanie</div></div>
 </div></div></body></html>"""


def test_priceless_item_is_skipped_but_reported():
    canteen = parse_menu(PRICELESS_HTML, None)["canteens"][0]
    assert [it["name"] for it in canteen["items"]] == ["Kur.steak 110g"]   # do výpočtov sa nedostane
    assert canteen["unpriced"] == [{"name": "Rybie filé 120g", "category": "Mäsité jedlá"}]
    warning = unpriced_warning([canteen])
    assert warning.startswith("1 položka bez ceny: Rybie filé 120g (Bistro ZP).")
    assert "over cenu v pokladni" in warning
    assert unpriced_warning([{"name": "X", "items": []}]) is None              # staršia kópia bez poľa


# --- E: mesačný limit dotácií (pracovné dni × 2)

def test_monthly_limit_reached_warns():
    r = cart([("main", 1), ("dessert", 1)], FakeLedger(earned_this_month=40, limit=40), uid=1)
    assert "Mesačný limit dotácií (40) je vyčerpaný" in texts(r)


# --- F: obal a zálohovaná PET fľaša sa do dotácie nepočítajú

def test_pet_bottle_and_packaging_do_not_count():
    r = cart([("main", 1), ("pet", 1)])                                     # 3,80 + 0,50 PET = 4,30 €
    assert r["total"] == 4.30 and r["eligible_total"] == 3.80
    assert r["subsidies"] == 0                                             # PET nedvihne súčet nad 4,20 €
    assert "Obaly a zálohované PET fľaše sa do dotácie nepočítajú." in texts(r)
    r = cart([("main", 1), ("box", 1)])
    assert r["eligible_total"] == 3.80


def test_packaging_is_never_used_to_reach_threshold():
    suggestions = cart([("main", 1)])["next"]["suggestions"]
    assert {"pet", "box"}.isdisjoint(s["id"] for s in suggestions)


# --- G: rozpočet pod 4,20 € -> návrh bez dotácie + varovanie

def test_budget_below_threshold_returns_no_subsidy_plan():
    ctx = Context(menu=MENU, canteens=[], prefs=Prefs(max_budget=3.50), scores=ItemScores(),
                  pairs=PairScores({}), base=D("0"), base_value=D("0"))
    assert RecommendService._tier_plans("auto", ctx.prefs, ctx) == [NO_SUBSIDY]
    assert ctx.notices == ["S rozpočtom 3,50 € nedosiahneš hranicu 4,20 € pre dotáciu. Návrh je bez dotácie."]


# --- výber stupňa dotácie 1-8 z dropdownu

def _ctx(budget=None):
    return Context(menu=MENU, canteens=[], prefs=Prefs(max_budget=budget), scores=ItemScores(),
                   pairs=PairScores({}), base=D("0"), base_value=D("0"))


def test_explicit_tier_plans_one_meal_per_subsidy():
    ctx = _ctx()
    assert RecommendService._tier_plans("2", ctx.prefs, ctx) == [TierPlan(1, 1), TierPlan(1, 2)]
    assert ctx.notices == []


def test_explicit_tier_plans_one_to_n_meals():
    ctx = _ctx()
    assert RecommendService._tier_plans("4", ctx.prefs, ctx) == [TierPlan(3, m) for m in (1, 2, 3, 4)]
    auto = [TierPlan(0, 1), TierPlan(1, 1), TierPlan(1, 2)]
    assert RecommendService._tier_plans("5", ctx.prefs, ctx) == auto  # nad 4 sa neponúka
    assert RecommendService._tier_plans("neznáme", ctx.prefs, ctx) == auto


def test_tier_over_budget_falls_back_to_highest_affordable():
    ctx = _ctx(budget=13.00)  # stačí na 12,60 € (3 dotácie), nie na 16,80 € (4)
    assert RecommendService._tier_plans("4", ctx.prefs, ctx) == [TierPlan(2, m) for m in (1, 2, 3)]
    assert ctx.notices == ["Rozpočet 13,00 € nestačí na 4 dotácie (16,80 €), ukazujem 3 dotácie."]


def test_auto_over_budget_keeps_one_subsidy():
    ctx = _ctx(budget=6.00)
    assert RecommendService._tier_plans("auto", ctx.prefs, ctx) == [TierPlan(0, 1)]
    assert ctx.notices == ["Rozpočet 6,00 € nestačí na 2 dotácie (8,40 €), ukazujem 1 dotáciu."]


# --- denný súčet naprieč prevádzkami (spec 3.3): ráno káva v bufete + obed

def test_earlier_purchase_counts_toward_threshold():
    r = cart([("main", 1)], FakeLedger(eligible_today=0.50), uid=1)         # 0,50 bufet + 3,80 obed
    assert r["eligible_total"] == 4.30 and r["subsidies"] == 1
    assert r["pay"] == 1.40                                                # 3,80 - 2,40
    assert "Započítané dnešné nákupy z evidencie: 0,50 €." in texts(r)


def test_optimizer_never_reaches_threshold_with_pet_bottle():
    """F v optimalizátore: PET (0,40 €) je lacnejší než puding, ale do dotácie sa nepočíta."""
    items = FakeMenus().get()["canteens"][0]["items"]
    for it in items:
        if it["id"] == "pet":
            it["price"] = 0.40
    RulesOnlyAnnotator().enrich(items)
    combos = ComboSearch(items, ItemScores(), PairScores({})).best(D("4.20"), meals=1, top_n=10)
    assert combos and all("pet" not in {it["id"] for it, _ in c.items} for c in combos)
