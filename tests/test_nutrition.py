from jedalen.profiles import Prefs
from jedalen.services.nutrition import NutritionService, summarize

ANNOTATIONS = {
    "Rizoto": {"status": "ok", "kcal": 640, "protein_g": 14, "confidence": 0.9},
    "Puding": {"status": "low", "kcal": 180, "protein_g": 4.5, "confidence": 0.4},
    "Záhadné jedlo": {"status": "unknown"},
}


def test_summarize_sums_estimates_and_counts_unknown():
    total = summarize([{"name": "Rizoto", "qty": 1}, {"name": "Puding", "qty": 2},
                       {"name": "Záhadné jedlo", "qty": 1}, {"name": "Nikdy nevidené", "qty": 1}], ANNOTATIONS.get)
    assert (total["kcal"], total["protein_g"]) == (640 + 2 * 180, 14 + 2 * 4.5)
    assert total["unknown_items"] == 2                       # neznáme makrá sa nehádajú (non-ideal C)
    assert total["confidence"] == 0.4                        # najnižšia istota v súčte
    assert [line["estimated"] for line in total["items"]] == [True, True, False, False]


def test_summarize_empty_day():
    assert summarize([], ANNOTATIONS.get) == {"kcal": 0, "protein_g": 0.0, "items": [], "unknown_items": 0,
                                              "confidence": None}


class FakeLedger:
    def eaten(self, uid, first, last):
        assert (first, last) == ("2026-11-24", "2026-11-30")   # 7 dní končiacich vybraným dňom
        return [{"date": "2026-11-30", "name": "Rizoto", "qty": 1},
                {"date": "2026-11-30", "name": "Puding", "qty": 1},
                {"date": "2026-11-26", "name": "Rizoto", "qty": 2}]


class FakePrefs:
    def get(self, uid):
        return uid, "Študent", Prefs(kcal_target=2000, min_protein_g=35)


def test_overview_day_week_average_and_targets():
    o = NutritionService(FakeLedger(), FakePrefs(), ANNOTATIONS.get).overview(1, "2026-11-30")
    assert (o["today"]["kcal"], o["today"]["protein_g"]) == (820, 18.5)
    assert [d["date"] for d in o["week"]][0] == "2026-11-24" and len(o["week"]) == 7
    assert [d["kcal"] for d in o["week"] if d["has_data"]] == [1280, 820]
    assert o["average"] == {"kcal": 1050, "protein_g": 23.2, "days": 2}   # iba dni, keď niečo zjedol
    assert o["targets"] == {"kcal": 2000, "protein_g": 35}
    assert o["label"] == "Odhad AI"
