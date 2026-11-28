import pytest

from jedalen.ai.sides import side_decision, side_rule


@pytest.mark.parametrize("name, expected", [
    ("Brav.pikantné stehno 94g", True),
    ("Kur.na paprike 94g/220g", True),             # 220 g je omáčka, nie príloha
    ("Vyp.syr polot.125g", True),
    ("Fliačky s kapustou 470g", False),
    ("Kur.soté s ryžou 94g/200g", False),
    ("Kur.prsia s opekanými zemiakmi 120g/200g", False),
    ("Pečená kačica s lokšami a dusenou kapustou 1/4", False),
    ("Kur.rezeň v žemli 200g", False),
    ("Kur.prsia v zemiakovom cestíčku 120g", None),  # sporné -> rozhodne AI
    ("Šišky s džemom 240g", None),
])
def test_side_rule(name, expected):
    assert side_rule(name) is expected


def _main(name, check=None):
    return {"name": name, "role": "main", "side_check": check}


def test_ai_agreeing_keeps_rule():
    assert side_decision(_main("Brav.pikantné stehno 94g", {"needs_side": True})) == (True, "rule")


def test_ai_can_fix_rule():
    assert side_decision(_main("Brav.pikantné stehno 94g", {"needs_side": False})) == (False, "ai-fix")


def test_ai_decides_when_rule_unsure_and_default_is_safe():
    assert side_decision(_main("Šišky s džemom 240g", {"needs_side": False})) == (False, "ai")
    assert side_decision(_main("Šišky s džemom 240g")) == (True, "default")


def test_preference_matcher_takes_meal_decision_from_ai():
    from jedalen.ai.preferences import PreferenceMatcher

    class LLM:
        def complete_json(self, system, user):
            return {"override_goals": True, "items": [{"id": "a", "match": 9, "as_main": True},
                                                      {"id": "b", "match": 2, "as_main": True},
                                                      {"id": "c", "match": 5}]}

    items = [{"id": k, "name": n, "category": "x"} for k, n in [("a", "Závin"), ("b", "Rez"), ("c", "Rezeň")]]
    found = PreferenceMatcher(LLM()).match(items, "", "niečo sladké", "aspoň 35 g bielkovín")
    assert found.as_main == {"a"} and found.override_goals  # "b" AI nesedí s chuťou -> nie je jedlo
    assert found.scores == {"a": 9.0, "b": 2.0, "c": 5.0}


def test_preference_matcher_bad_json_is_neutral():
    from jedalen.ai.preferences import PreferenceMatcher

    class LLM:
        def complete_json(self, system, user):
            raise ValueError("bad json")

    found = PreferenceMatcher(LLM()).match([{"id": "a", "name": "Závin", "category": "x"}], "", "sladké")
    assert found.scores == {"a": 5.0} and not found.as_main and not found.override_goals
