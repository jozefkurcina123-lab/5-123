"""Chuť bez zodpovedajúceho hlavného jedla ("niečo sladké"): dezert do každého návrhu, ráta sa do dotácie, upozornenie."""
import copy
from decimal import Decimal

from jedalen.ai.pairing import PairScores
from jedalen.planner.craving import (
    SWEET_PROBE,
    has_craving_main,
    pick_sweet_treat,
    pick_treat,
    sweet_mains,
    treat_words,
    wants_sweet,
)
from jedalen.planner.optimizer import ComboSearch
from jedalen.planner.scoring import ItemScores
from jedalen.profiles import Prefs
from jedalen.services.recommend import RecommendService, Request

DATE = "2026-11-30"


def item(i, name, price, role, category="Hlavné jedlá", eligible=True):
    return {"id": i, "name": name, "price": price, "role": role, "category": category, "allergens": [],
            "needs_side": False, "side_src": "rule", "ai": {"status": "unknown", "is_subsidy_eligible": eligible}}


def scores(**by_id):
    return ItemScores(scores=dict(by_id))


BISTRO = {"name": "Bistro", "color": "#000", "open": "07:00", "close": "14:00", "unpriced": [], "items": [
    item("rizoto", "Zeleninové rizoto 400g", 4.40, "main"),
    item("fliacky", "Fliačky s kapustou 470g", 3.80, "main"),
    item("ovocie", "Čerstvé ovocie krájané 200g", 2.20, "dessert", "Sladké poháriky"),
    item("puding", "Puding 150g", 0.50, "dessert", "Dezerty"),
    item("kakao", "Kakao 0,3l", 1.00, "drink", "Nápoje"),
]}
JEDALEN = {"name": "Jedáleň", "color": "#000", "open": "11:00", "close": "14:00", "unpriced": [], "items": [
    item("sulance", "Šúľance s makom 300g", 3.90, "main", "Múčne jedlá"),
    item("gulas", "Hovädzí guláš 150g", 4.50, "main"),
    item("caj", "Čaj 0,3l", 0.40, "drink", "Nápoje"),  # šúľance 3,90 € + čaj = 4,30 € nad prahom
]}
SWEET = {"ovocie": 9, "kakao": 9, "puding": 6, "sulance": 9, "rizoto": 5, "fliacky": 5, "gulas": 5}
RYBY = {"name": "Ryby", "color": "#000", "open": "11:00", "close": "14:00", "unpriced": [], "items": [
    item("ryba", "Rybie filé na masle 130g", 5.20, "main", "Ryby"),  # drahšia ako rizoto: zhoda musí prebiť cenu
    item("rizoto2", "Hubové rizoto 350g", 4.40, "main", "Bezmäsité jedlá"),
    item("kasa", "Zemiaková kaša 280g", 1.60, "side", "Prílohy"),
    item("kolac", "Jahodový koláč 100g", 1.80, "dessert", "Dezerty"),
    item("caj2", "Čaj 0,3l", 0.40, "drink", "Nápoje"),
]}
# sladkosť jedál (AI zvlášť, chuť SWEET_PROBE): zemiaková kaša ani ryba sladké nie sú
SWEETNESS = {"ovocie": 9, "puding": 6, "kakao": 8, "sulance": 9, "rizoto": 2, "fliacky": 3, "gulas": 1,
             "ryba": 1, "rizoto2": 2, "kasa": 2, "kolac": 9, "sladkokysle": 8, "polievka": 1}


# --- čisté pravidlá

def test_pick_treat_prefers_best_match_then_dessert_over_drink():
    assert pick_treat(BISTRO, scores(**SWEET))["id"] == "ovocie"          # 9 = 9, dezert pred kakaom
    assert pick_treat(BISTRO, scores(**{**SWEET, "kakao": 10}))["id"] == "kakao"  # vyššia zhoda vyhrá


def test_pick_treat_skips_excluded_ineligible_and_weak_matches():
    assert pick_treat(BISTRO, scores(ovocie=0, kakao=0, puding=6)) is None  # 0 = alergén / vynechané dezerty
    canteen = {"items": [item("pet", "Kofola PET", 0.50, "drink", eligible=False)]}
    assert pick_treat(canteen, scores(pet=9)) is None                     # nedotovateľné (non-ideal F)


def test_has_craving_main():
    assert has_craving_main(JEDALEN, scores(**SWEET))
    assert not has_craving_main(BISTRO, scores(**SWEET))                  # sladké sú len dezerty
    assert not has_craving_main(JEDALEN, scores(**{**SWEET, "sulance": 0}))  # vylúčené profilom


def test_wants_sweet():
    for text in ("niečo sladké s rybou", "sladke", "Sladké na koniec", "palacinky", "dezert", "koláčik"):
        assert wants_sweet(text), text
    for text in ("kuracie", "polievka", "niečo ľahké", "poriadne sa najesť", ""):
        assert not wants_sweet(text), text


def test_sweet_main_must_be_meatless():
    canteen = {"items": [item("sulance", "Šúľance s makom 300g", 3.90, "main", "Múčne jedlá"),
                         item("sladkokysle", "Kur. na sladkokyslo 150g", 4.20, "main", "Mäsité jedlá"),
                         item("kolac", "Jahodový koláč 100g", 1.80, "dessert", "Dezerty")]}
    assert [it["id"] for it in sweet_mains(canteen, scores(**SWEETNESS))] == ["sulance"]  # sladkokyslé kura nie
    assert pick_sweet_treat(canteen, scores(**SWEETNESS))["id"] == "kolac"


def test_treat_words():
    assert treat_words([{"role": "dessert", "name": "Puding"}]) == ("dezert", "ktorý", "Dezert")
    assert treat_words([{"role": "soup", "name": "Pol. hŕstková"}]) == ("polievku", "ktorá", "Polievka")
    assert treat_words([{"role": "dessert", "name": "Koláč"}, {"role": "drink", "name": "Kakao"}])[0] == "niečo"
    # kompót je v lístku pod "Šaláty a kompóty", pre študenta je to ale dezert
    assert treat_words([{"role": "dessert", "name": "Puding"}, {"role": "salad", "name": "Kompót broskyňový"}])[0] == "dezert"


# --- optimalizátor: povinná položka sa ráta do sumy aj do prahu dotácie

def test_required_item_is_in_every_combo_and_counts_toward_threshold():
    pudding = BISTRO["items"][3]
    search = ComboSearch(BISTRO["items"], scores(**{**SWEET, "ovocie": 5, "kakao": 5}), PairScores({}), Prefs(),
                         required=pudding)
    combos = search.best(Decimal("4.20"), 1)
    assert combos and all(any(it["id"] == "puding" for it, _ in c.items) for c in combos)
    best = combos[0]
    assert {it["id"] for it, _ in best.items} == {"fliacky", "puding"} and best.total_cents == 430  # 3,80 + 0,50


def test_required_item_over_budget_gives_no_combo():
    search = ComboSearch(BISTRO["items"], scores(**SWEET), PairScores({}), Prefs(max_budget=5.0),
                         required=BISTRO["items"][2])  # 3,80 + 2,20 = 6,00 > 5,00
    assert search.best(Decimal("4.20"), 1) == []


# --- celé odporúčanie (bez DB a AI)

class FakeMenus:
    def __init__(self, *canteens):
        self.menu = {"date": DATE, "source": "live", "scraped_at": f"{DATE}T06:30:00", "days": [],
                     "canteens": list(canteens)}

    def get(self, date=None):
        return copy.deepcopy(self.menu)


class NoAnnotator:
    def enrich(self, items):
        pass


class FakePairing:
    def scores(self, canteens):
        return PairScores({})


class FakeMatcher:
    """Zhoda s chuťou podľa `by_id`; na otázku sladkosti (SWEET_PROBE) odpovedá zvlášť podľa SWEETNESS."""

    def __init__(self, by_id):
        self.by_id, self.facts, self.cravings = by_id, None, []
        self.llm = type("LLM", (), {"model": "fake"})()

    def match(self, items, dislikes, craving):
        self.cravings.append(craving)
        table = SWEETNESS if craving == SWEET_PROBE else self.by_id
        return {it["id"]: (table.get(it["id"], 5.0) if craving else 5.0) for it in items}

    def explain(self, option, others, dislikes, craving, facts=()):
        self.facts = list(facts)
        return "vysvetlenie"


def recommend(craving, *canteens, prefs=None, by_id=None):
    matcher = FakeMatcher(SWEET if by_id is None else by_id)
    service = RecommendService(FakeMenus(*canteens), NoAnnotator(), FakePairing(), matcher, None, None)
    return service.recommend(None, Request(DATE, [], craving, "1", prefs or Prefs())), matcher


def ids(option):
    return {it["id"] for it in option["items"]}


NO_SWEET_MAIN = ("Dnešná ponuka neobsahuje sladké hlavné jedlo, ktoré by sedelo s tvojím profilom. Jedlo som preto "
                 "vyskladal podľa tvojich preferencií a pridal k nemu dezert, ktorý tvojej chuti zodpovedá. "
                 "Dezert sa započítava do dotácie.")


def test_no_sweet_main_adds_dessert_to_every_option_and_warns():
    result, matcher = recommend("niečo sladké", BISTRO)
    assert result["options"]
    for o in result["options"]:
        assert o["treat"]["id"] == "ovocie" and "ovocie" in ids(o)
        assert Decimal(str(o["total"])) == sum(Decimal(str(it["price"])) * it["qty"] for it in o["items"])
        assert o["subsidies"] == 1 and o["pay"] == round(o["total"] - 2.40, 2)  # dezert je v sume aj v dotácii
    assert NO_SWEET_MAIN in result["notices"]
    assert any("nie je sladké hlavné jedlo" in f for f in matcher.facts)
    assert "Sladké je v tomto návrhu iba: Čerstvé ovocie krájané 200g; nič iné v ňom sladké nie je." in matcher.facts


def test_sweet_with_fish_gives_fish_and_dessert_not_sweet_potatoes():
    """„niečo sladké s rybou“: ryba sedí s chuťou, ale sladké musí byť v návrhu aj tak - povinný koláč."""
    result, matcher = recommend("niečo sladké s rybou", RYBY, by_id={"ryba": 9, "kolac": 7})
    assert result["options"] and all("kolac" in ids(o) and o["treat"]["id"] == "kolac" for o in result["options"])
    best = result["options"][result["explained_index"]]
    assert {"ryba", "kolac"} <= ids(best)
    assert NO_SWEET_MAIN in result["notices"]
    assert "Sladké je v tomto návrhu iba: Jahodový koláč 100g; nič iné v ňom sladké nie je." in matcher.facts


def test_canteen_with_sweet_main_must_serve_something_sweet():
    result, _ = recommend("niečo sladké", BISTRO, JEDALEN)
    jedalen = [o for o in result["options"] if o["canteen"] == "Jedáleň"]
    assert jedalen and all("sulance" in ids(o) and o["treat"] is None for o in jedalen)  # šúľance, nie guláš
    assert all(o["treat"] for o in result["options"] if o["canteen"] == "Bistro")
    assert any(n.startswith("Sladké hlavné jedlo majú dnes len: Jedáleň. Inde som jedlo vyskladal")
               for n in result["notices"])


def test_without_craving_nothing_changes():
    result, matcher = recommend("", BISTRO)
    assert all(o["treat"] is None for o in result["options"]) and not result["notices"]
    assert SWEET_PROBE not in matcher.cravings


def test_dessert_over_budget_falls_back_and_says_so():
    result, _ = recommend("niečo sladké", BISTRO, prefs=Prefs(max_budget=5.0))
    assert result["options"] and all(o["treat"] is None for o in result["options"])
    # podrobnosť patrí na kartu jedálne, nad návrhmi je len všeobecné upozornenie bez mien jedální
    assert all(o["craving_note"] == "„Čerstvé ovocie krájané 200g“ na tvoju chuť sa sem do rozpočtu 5,00 € nezmestí."
               for o in result["options"])
    assert ("Dnešná ponuka neobsahuje sladké hlavné jedlo, ktoré by sedelo s tvojím profilom, a dezert sa do návrhov "
            "nezmestí. Jedlo som preto vyskladal podľa tvojich preferencií.") in result["notices"]


PRESOV = {**JEDALEN, "name": "Prešov", "items": [item("gulas", "Hovädzí guláš 150g", 4.50, "main")]}


def test_canteen_without_anything_sweet_is_left_out_when_sweet_exists_elsewhere():
    """Kto chce sladké, musí ho dostať: jedáleň bez sladkého nesmie vyhrať len preto, že je bez dezertu lacnejšia."""
    result, _ = recommend("niečo sladké", BISTRO, PRESOV)
    assert result["options"] and {o["canteen"] for o in result["options"]} == {"Bistro"}
    assert not any("Prešov" in n for n in result["notices"])


def test_nothing_sweet_anywhere_falls_back_to_preferences():
    result, _ = recommend("niečo sladké", PRESOV)
    assert result["options"] and all(o["treat"] is None and "craving_note" not in o for o in result["options"])
    assert ("Dnešná ponuka neobsahuje nič sladké, čo by sedelo s tvojím profilom. "
            "Jedlo som preto vyskladal podľa tvojich preferencií.") in result["notices"]


def test_best_match_keeps_the_rest_of_the_craving():
    """„niečo sladké s rybou“: Najlepšia zhoda má rybu aj dezert, aj keď je drahšia ako rizoto s dezertom."""
    result, _ = recommend("niečo sladké s rybou", RYBY, by_id={"ryba": 9, "kolac": 7, "rizoto2": 5})
    best = next(o for o in result["options"] if o["criterion"]["key"] == "match")
    assert {"ryba", "kolac"} <= ids(best)


def test_other_craving_without_main_adds_matching_item():
    """Nie sladké ("polievka"): bez hlavného jedla na chuť sa pridá položka na chuť, sladkosť sa nehodnotí."""
    soup = {**BISTRO, "items": BISTRO["items"][:2] + [item("polievka", "Pol. hŕstková 350ml", 1.50, "soup", "Polievky")]}
    result, matcher = recommend("polievka", soup, by_id={"polievka": 9})
    assert result["options"] and all(o["treat"]["id"] == "polievka" for o in result["options"])
    assert ("Dnešná ponuka neobsahuje hlavné jedlo na tvoju chuť „polievka“, ktoré by sedelo s tvojím profilom. "
            "Jedlo som preto vyskladal podľa tvojich preferencií a pridal k nemu polievku, ktorá tvojej chuti "
            "zodpovedá. Polievka sa započítava do dotácie.") in result["notices"]
    assert SWEET_PROBE not in matcher.cravings
