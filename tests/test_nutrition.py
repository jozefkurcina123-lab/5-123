from jedalen.ai.annotator import Annotation, energy_consistent
from jedalen.profiles import Prefs
from jedalen.services.nutrition import NutritionService, day_money, summarize

ANNOTATIONS = {
    "Rizoto": {"status": "ok", "kcal": 640, "protein_g": 14, "carbs_g": 90, "fat_g": 22, "fiber_g": 4, "sugar_g": 6,
               "salt_g": 2.4, "confidence": 0.9},
    "Puding": {"status": "low", "kcal": 180, "protein_g": 4.5, "carbs_g": 28, "fat_g": 5, "fiber_g": 0, "sugar_g": 20,
               "salt_g": 0.2, "confidence": 0.4},
    "Stará cache": {"status": "ok", "kcal": 300, "protein_g": 10, "confidence": 0.8},   # v2 bez S/T/V
    "Záhadné jedlo": {"status": "unknown"},
}


def test_summarize_sums_estimates_and_counts_unknown():
    total = summarize([{"name": "Rizoto", "qty": 1}, {"name": "Puding", "qty": 2},
                       {"name": "Záhadné jedlo", "qty": 1}, {"name": "Nikdy nevidené", "qty": 1}], ANNOTATIONS.get)
    assert (total["kcal"], total["protein_g"]) == (640 + 2 * 180, 14 + 2 * 4.5)
    assert (total["carbs_g"], total["fat_g"], total["fiber_g"]) == (90 + 2 * 28, 22 + 2 * 5, 4)
    assert (total["sugar_g"], total["salt_g"]) == (6 + 2 * 20, 2.8)
    assert total["unknown_items"] == 2                       # neznáme makrá sa nehádajú (non-ideal C)
    assert total["confidence"] == 0.4                        # najnižšia istota v súčte
    assert [line["estimated"] for line in total["items"]] == [True, True, False, False]


def test_summarize_empty_day():
    assert summarize([], ANNOTATIONS.get) == {"kcal": 0, "protein_g": 0.0, "carbs_g": 0.0, "fat_g": 0.0, "fiber_g": 0.0,
                                              "sugar_g": 0.0, "salt_g": 0.0, "items": [], "unknown_items": 0, "confidence": None}


def test_old_cache_without_new_nutrients_does_not_crash():
    total = summarize([{"name": "Stará cache", "qty": 1}], ANNOTATIONS.get)
    assert (total["kcal"], total["protein_g"], total["carbs_g"]) == (300, 10, 0)


def test_energy_check_flags_inconsistent_ai_macros():
    base = dict(is_vegetarian=True, is_vegan=False, type="hlavné jedlo", is_subsidy_eligible=True,
                needs_side=False, confidence=0.9)
    sane = Annotation(**base, protein_g=14, carbs_g=90, fat_g=22, fiber_g=4, sugar_g=6, salt_g=2.4, kcal=640)  # 622
    nonsense = Annotation(**base, protein_g=5, carbs_g=5, fat_g=1, fiber_g=0, sugar_g=1, salt_g=1, kcal=600)  # 49 kcal
    more_sugar = Annotation(**base, protein_g=14, carbs_g=10, fat_g=22, fiber_g=4, sugar_g=40, salt_g=1, kcal=310)
    assert energy_consistent(sane) and not energy_consistent(nonsense)
    assert not energy_consistent(more_sugar)                 # cukry sú časť sacharidov, nemôže ich byť viac


class FakeLedger:
    def eaten(self, uid, first, last):
        assert (first, last) == ("2026-11-24", "2026-11-30")   # 7 dní končiacich vybraným dňom
        return [{"date": "2026-11-30", "name": "Rizoto", "qty": 1},
                {"date": "2026-11-30", "name": "Puding", "qty": 1},
                {"date": "2026-11-26", "name": "Rizoto", "qty": 2}]

    def days(self, uid, first, last):
        return {"2026-11-30": {"eligible": 5.3, "total": 6.5, "entries": [
            {"canteen": "Jedáleň A", "amount": 5.3, "note": "nákup z košíka", "source": "basket", "is_eligible": 1},
            {"canteen": "Bufet", "amount": 1.2, "note": "káva", "source": "manual", "is_eligible": 0}]}}


class FakePrefs:
    def get(self, uid):
        return uid, "Študent", Prefs(kcal_target=2000, min_protein_g=35)


def test_overview_day_week_average_and_targets():
    o = NutritionService(FakeLedger(), FakePrefs(), ANNOTATIONS.get).overview(1, "2026-11-30")
    assert (o["today"]["kcal"], o["today"]["protein_g"]) == (820, 18.5)
    assert [d["date"] for d in o["week"]][0] == "2026-11-24" and len(o["week"]) == 7
    assert [d["kcal"] for d in o["week"] if d["has_data"]] == [1280, 820]
    assert (o["average"]["kcal"], o["average"]["protein_g"], o["average"]["days"]) == (1050, 23.2, 2)  # iba dni s jedlom
    assert o["average"]["carbs_g"] == (2 * 90 + 90 + 28) / 2
    assert o["targets"] == {"kcal": 2000, "protein_g": 35}
    assert o["label"] == "Odhad AI"


def test_week_has_money_and_order_per_day():
    o = NutritionService(FakeLedger(), FakePrefs(), ANNOTATIONS.get).overview(1, "2026-11-30")
    last = o["week"][-1]
    assert [it["name"] for it in last["items"]] == ["Rizoto", "Puding"]
    assert last["money"] == {"total": 6.5, "eligible": 5.3, "gap": False, "subsidies": 1, "subsidy_value": 2.4,
                             "paid": 4.1, "extra": [{"canteen": "Bufet", "amount": 1.2, "note": "káva"}]}
    assert o["week"][0]["money"]["subsidies"] == 0 and o["week"][0]["money"]["paid"] == 0.0


def test_day_money_in_band_gap_does_not_guess():
    money = day_money({"eligible": 15.8, "total": 15.8, "entries": []})
    assert money["gap"] and money["subsidies"] is None and money["paid"] is None  # non-ideal A
