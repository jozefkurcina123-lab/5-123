"""Doplnok z inej jedálne: pravidlá kombinovania jedální, doplnok na prah dotácie a chuť, ktorú jedáleň nemá."""
from decimal import Decimal

from jedalen.planner.supplement import compatible, hours_overlap

try:
    from tests.test_craving import SWEETNESS, item, recommend
except ImportError:  # spustené z priečinka tests
    from test_craving import SWEETNESS, item, recommend


def canteen(name, open_, close, *items):
    return {"name": name, "color": "#000", "open": open_, "close": close, "unpriced": [], "items": list(items)}



# --- čisté pravidlá

def test_hours_overlap_needs_enough_common_time():
    assert hours_overlap({"open": "07:00", "close": "16:00"}, {"open": "11:00", "close": "14:00"})
    assert not hours_overlap({"open": "07:00", "close": "10:00"}, {"open": "11:00", "close": "14:00"})
    assert not hours_overlap({"open": "07:00", "close": "11:10"}, {"open": "11:00", "close": "14:00"})  # len 10 min
    assert not hours_overlap({"open": "", "close": ""}, {"open": "11:00", "close": "14:00"})  # neznáme hodiny


def test_compatible_excludes_itself_and_other_cities():
    a = canteen("Jedáleň", "11:00", "14:00")
    assert not compatible(a, a)
    assert compatible(a, canteen("Libresso", "07:00", "16:00"))
    assert not compatible(a, canteen("Prešov", "11:00", "14:00"))


# --- celé odporúčanie

def test_craving_missing_in_canteen_is_supplemented_from_another():
    jedalen = canteen("Jedáleň", "11:00", "14:00", item("gulas", "Hovädzí guláš 150g", 4.50, "main"))
    cafe = canteen("Kaviareň", "07:00", "16:00", item("kolac", "Jahodový koláč 100g", 1.80, "dessert", "Dezerty"))
    result, _ = recommend("niečo sladké", jedalen, cafe, by_id={"kolac": 9, "gulas": 5})
    assert SWEETNESS["kolac"] >= 7
    mixed = [o for o in result["options"] if o.get("supplement")]
    assert mixed, "očakávam návrh s doplnkom z inej jedálne"
    for o in mixed:
        assert o["canteen"] == "Jedáleň" and o["canteens"] == ["Jedáleň", "Kaviareň"]
        assert o["supplement"]["canteen"] == "Kaviareň" and o["supplement"]["kind"] == "craving"
        assert o["treat"]["id"] == "kolac"
        assert Decimal(str(o["total"])) == sum(Decimal(str(it["price"])) * it["qty"] for it in o["items"])
        assert o["subsidies"] == 1


def test_supplement_never_changes_chosen_subsidy_count():
    """Zvolený stupeň platí: doplnok nesmie návrh posunúť do vyššieho pásma (4,50 + 1,80 = 6,30 je stále 1 dotácia,
    ale s drahším dezertom by to bolo 2)."""
    jedalen = canteen("Jedáleň", "11:00", "14:00", item("gulas", "Hovädzí guláš 150g", 6.00, "main"))
    cafe = canteen("Kaviareň", "07:00", "16:00", item("torta", "Veľká torta 300g", 2.50, "dessert", "Dezerty"))
    result, _ = recommend("niečo sladké", jedalen, cafe, by_id={"torta": 9, "gulas": 5})
    assert all(o["subsidies"] == o["tier"] for o in result["options"] if o["tier"])  # 6,00 + 2,50 = 8,50 = 2 dotácie
    assert not any(o.get("supplement") for o in result["options"])


def test_option_never_crosses_into_a_higher_subsidy_tier():
    """Zvolený stupeň platí aj s povinným dezertom: 2 dotácie = denný súčet pod 12,60 € (3 dotácie)."""
    from jedalen.services.recommend import Request
    from tests.test_craving import DATE, FakeMenus, FakeMatcher, FakePairing, NoAnnotator, RecommendService, SWEET
    from jedalen.profiles import Prefs
    mains = [item(f"m{i}", f"Jedlo {i}", 4.0 + i * 0.1, "main") for i in range(4)]
    cafe = canteen("Jedáleň", "11:00", "14:00", *mains, item("kolac", "Koláč 100g", 2.50, "dessert", "Dezerty"))
    service = RecommendService(FakeMenus(cafe), type("A", (), {"enrich": lambda s, i: None})(), FakePairing(),
                               FakeMatcher({**SWEET, "kolac": 9}), None, None)
    result = service.recommend(None, Request(DATE, [], "niečo sladké", "2", Prefs()))
    assert result["options"] and all(o["subsidies"] == 2 and o["total"] < 12.60 for o in result["options"])


def test_compote_is_not_enough_a_real_sweet_from_another_canteen_is_offered():
    """Bistro má len kompót (v lístku „šalát“), Libresso závin: ponúkne sa aj návrh so závinom z Libressa."""
    SWEETNESS.update({"kompot_x": 7, "zavin_x": 9})
    bistro = canteen("Bistro", "10:00", "14:00", item("gulas", "Hovädzí guláš 150g", 4.50, "main"),
                     item("kompot_x", "Kompót broskyňový 150g", 1.15, "salad", "Šaláty a kompóty"))
    libresso = canteen("Libresso", "07:00", "16:00", item("zavin_x", "Jablkový závin 100g", 1.50, "dessert", "Dezerty"))
    result, _ = recommend("niečo sladké", bistro, libresso, by_id={"kompot_x": 8, "zavin_x": 9, "gulas": 5})
    mixed = [o for o in result["options"] if o.get("supplement")]
    assert mixed and all(o["supplement"]["canteen"] == "Libresso" and "zavin_x" in {i["id"] for i in o["items"]}
                         and "kompot_x" not in {i["id"] for i in o["items"]} for o in mixed)


def test_sweet_craving_also_offers_a_fully_sweet_meal():
    """„niečo sladké“: popri bežných návrhoch aj sladký obed len zo sladkých vecí, v kaviarni bez hlavných jedál."""
    sweets = {f"s{i}": (f"Zákusok {i} 100g", 1.70 + i * 0.1) for i in range(6)}
    SWEETNESS.update({k: 9 for k in sweets})
    cafe = canteen("Libresso", "07:00", "16:00", *[item(k, n, p, "dessert", "Dezerty") for k, (n, p) in sweets.items()])
    jedalen = canteen("Jedáleň", "11:00", "14:00", item("gulas", "Hovädzí guláš 150g", 4.50, "main"))
    result, _ = recommend("niečo sladké", jedalen, cafe, by_id={**{k: 9 for k in sweets}, "gulas": 5})
    meals = [o for o in result["options"] if o.get("sweet_meal")]
    assert meals, "očakávam sladký obed"
    for o in meals:
        assert o["canteen"] == "Libresso" and not o["meals"] and all(i["role"] == "dessert" for i in o["items"])
        assert o["subsidies"] == o["tier"] and o["total"] >= 4.20 * o["tier"]
