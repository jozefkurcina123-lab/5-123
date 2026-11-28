from decimal import Decimal as D

from jedalen.ai.pairing import PairScores, pair_key
from jedalen.planner.optimizer import ComboSearch
from jedalen.planner.scoring import ItemScores

AI = {"status": "ok", "protein_g": 20, "kcal": 400, "confidence": 0.9}


def item(i, name, price, role, needs_side=False):
    return {"id": i, "name": name, "price": price, "role": role, "needs_side": needs_side, "ai": AI, "allergens": []}


MENU = [
    item("m1", "Kur.stehno pečené 1ks", 3.80, "main", needs_side=True),
    item("m2", "Fliačky s kapustou 470g", 4.00, "main"),
    item("s1", "Kysnutá knedľa 190g", 1.10, "side"),
    item("s2", "Dusená ryža 190g", 0.80, "side"),
    item("x1", "Obloha na tanier 100g", 0.75, "salad"),
]
PAIRS = PairScores({pair_key("Kur.stehno pečené 1ks", "Kysnutá knedľa 190g"): 2,
                    pair_key("Kur.stehno pečené 1ks", "Dusená ryža 190g"): 8})


def names(combo):
    return sorted(it["name"] for it, _ in combo.items)


def test_classic_pairing_wins():
    best = ComboSearch(MENU, ItemScores(), PAIRS).best(D("4.20"), meals=1)[0]
    assert names(best) == ["Dusená ryža 190g", "Kur.stehno pečené 1ks"]  # 4,60 €, párovanie 8/10


def test_reaches_threshold_with_minimal_overshoot():
    menu = [it for it in MENU if it["id"] != "m1"]
    best = ComboSearch(menu, ItemScores(), PAIRS).best(D("4.20"), meals=1)[0]
    assert best.total_cents == 475  # fliačky 4,00 + obloha 0,75 = najmenej nad 4,20
    assert names(best) == ["Fliačky s kapustou 470g", "Obloha na tanier 100g"]


def test_meat_gets_a_matching_side_never_a_bad_one():
    combos = ComboSearch(MENU, ItemScores(), PAIRS).best(D("4.20"), meals=1, top_n=20)
    with_chicken = [c for c in combos if "Kur.stehno pečené 1ks" in names(c)]
    assert with_chicken and all("Dusená ryža 190g" in names(c) for c in with_chicken)
    assert not any("Kysnutá knedľa 190g" in names(c) for c in combos)  # skóre 2 < PAIR_MIN


def test_excluded_item_is_never_used():
    scores = ItemScores()
    scores.exclude(MENU[1], "nie je vegetariánske")
    combos = ComboSearch(MENU, scores, PAIRS).best(D("4.20"), meals=1, top_n=20)
    assert combos and not any("Fliačky s kapustou 470g" in names(c) for c in combos)


def test_two_meals_picks_distinct_mains():
    combos = ComboSearch(MENU, ItemScores(), PAIRS).best(D("8.40"), meals=2, top_n=10)
    assert combos
    for c in combos:
        mains = [(it["name"], q) for it, q in c.items if it["role"] == "main"]
        assert len(mains) == 2 and all(q == 1 for _, q in mains)
