"""Obľúbené jedálne z profilu: najprv top 3 z nich, potom top 3 zo všetkých bez duplikátov."""
from jedalen.planner.ranking import rank_with_preferred
from jedalen.profiles import Prefs


def option(canteen, item_id, pay, protein=20, rank=1.0):
    return {"canteen": canteen, "tier": 1, "pay": pay, "total": pay + 2.4, "rank": rank, "overshoot": 0.1,
            "items": [{"id": item_id, "qty": 1}], "extras": [], "nutrition": {"protein_g": protein}}


OPTIONS = [
    option("Jedlíkova", "a", 1.90, rank=3.0),
    option("Jedlíkova", "b", 2.50, protein=40),
    option("Urbánkova", "c", 1.50),               # celkovo najlacnejší, ale nie v obľúbenej jedálni
    option("Urbánkova", "d", 2.00, protein=50),
]


def test_preferred_canteen_options_come_first():
    notices = []
    ranked = rank_with_preferred(OPTIONS, ["Jedlíkova"], Prefs(), False, notices)
    preferred = [o for o in ranked if o["group"] == "preferred"]
    assert preferred and ranked[:len(preferred)] == preferred
    assert {o["canteen"] for o in preferred} == {"Jedlíkova"}
    rest = [o for o in ranked if o["group"] == "all"]
    assert rest[0]["canteen"] == "Urbánkova" and rest[0]["pay"] == 1.50  # najlepší zo všetkých
    shown = {(o["canteen"], o["items"][0]["id"]) for o in preferred}
    assert not shown & {(o["canteen"], o["items"][0]["id"]) for o in rest}  # žiadne duplikáty
    assert notices == []


def test_without_preferred_everything_is_one_group():
    ranked = rank_with_preferred(OPTIONS, [], Prefs(), False, [])
    assert {o["group"] for o in ranked} == {"all"}
    assert ranked[0]["pay"] == 1.50


def test_preferred_canteen_without_options_falls_back_with_notice():
    notices = []
    ranked = rank_with_preferred(OPTIONS, ["Prešov"], Prefs(), False, notices)
    assert {o["group"] for o in ranked} == {"all"}
    assert notices == ["Tvoje obľúbené jedálne dnes nemajú návrh, ukazujem najlepšie zo všetkých."]
