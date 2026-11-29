"""Dnešná chuť bez zodpovedajúceho hlavného jedla ("niečo sladké", ale sladké hlavné jedlo v ponuke nie je).

Jedlo sa vtedy vyskladá podľa profilu a do každého návrhu jedálne pribudne položka, ktorá chuti zodpovedá
(typicky dezert). Jej cena sa započíta do sumy aj do prahu dotácie (ComboSearch ju dostane ako povinnú).
Zhodu s chuťou určuje AI (PreferenceMatcher, 0-10); tu sú len deterministické pravidlá nad týmto skóre.

Sladké má prísnejšie pravidlo, lebo chuť býva zložená ("niečo sladké s rybou" - ryba by inak prebila sladké):
sladkosť jedál hodnotí AI zvlášť (SWEET_PROBE). Sladké hlavné jedlo sa hľadá len medzi nemäsitými jedlami
(šúľance, palacinky); keď ho jedáleň má, návrh musí obsahovať sladké hlavné jedlo alebo dezert, inak je dezert
povinný. Študent, ktorý chce niečo sladké, ho v návrhu vždy dostane (ak to dovolí profil a rozpočet).
"""
from __future__ import annotations

import re
import unicodedata

from ..menu.roles import Role
from .scoring import ItemScores

CRAVING_HIT = 7.0  # na škále AI je 6-10 "zodpovedá chuti"; od 7 ide o jasnú zhodu
TREAT_ROLES = (Role.DESSERT, Role.SALAD, Role.SOUP, Role.DRINK)  # poradie = prednosť pri rovnakej zhode
# ako o pridanej položke hovoriť v upozornení: (koho/čo, vzťažné zámeno, kto/čo na začiatku vety)
TREAT_WORDS = {Role.DESSERT: ("dezert", "ktorý", "Dezert"), Role.SALAD: ("šalát", "ktorý", "Šalát"),
               Role.SOUP: ("polievku", "ktorá", "Polievka"), Role.DRINK: ("nápoj", "ktorý", "Nápoj")}
MIXED_WORDS = ("niečo", "čo", "Jeho cena")

SWEET_PROBE = ("niečo sladké ako sladké hlavné jedlo (šúľance, palacinky) alebo samostatná sladká maškrta po jedle "
               "(koláč, závin, zákusok, puding); kompót, šalát či ovocie podávané k hlavnému jedlu to nie je")  # chuť pre AI zhodu
_SWEET_WORDS = re.compile(r"sladk|dezert|kolac|zakus|tort|cokolad|palacin|sulan|buchti|lievan|puding|nakyp|zmrzlin|"
                          r"cukr|sweet")
_MEATLESS_CATEGORY = re.compile(r"bezmas|mucn|sladk|vegan|vegetar")


def _ascii(text: str) -> str:
    """Malé písmená bez diakritiky ("Šúľance" -> "sulance"), aby "sladke" aj "sladké" znamenalo to isté."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def wants_sweet(craving: str) -> bool:
    """Chce študent niečo sladké? Deterministicky podľa slov (sladké, dezert, koláč, palacinky...)."""
    return bool(_SWEET_WORDS.search(_ascii(craving)))


def is_meatless(item: dict) -> bool:
    """Nemäsité jedlo: podľa AI anotácie alebo kategórie lístka (bezmäsité, múčne...)."""
    return item.get("ai", {}).get("is_vegetarian") is True or bool(_MEATLESS_CATEGORY.search(_ascii(item["category"])))


def sweet_mains(canteen: dict, sweetness: ItemScores) -> list[dict]:
    """Sladké hlavné jedlá (šúľance, palacinky): iba nemäsité - "sladkokyslé kuracie" nie je sladké jedlo."""
    return [it for it in canteen["items"]
            if it["role"] == Role.MAIN and is_meatless(it) and hits_craving(it, sweetness)]


def pick_sweet_treat(canteen: dict, sweetness: ItemScores) -> dict | None:
    """Sladký dezert (aj kompót): najsladší podľa AI, potom najlacnejší."""
    candidates = [it for it in canteen["items"] if treat_kind(it) == Role.DESSERT and hits_craving(it, sweetness)]
    return min(candidates, key=lambda it: (-sweetness.score(it), it["price"])) if candidates else None


def treat_kind(item: dict) -> str:
    """Druh položky pre výber a znenie: kompót je pre študenta dezert, hoci ho TUKE dáva do "Šaláty a kompóty"."""
    if item["role"] == Role.SALAD and "kompót" in item["name"].lower():
        return Role.DESSERT
    return item["role"]


def _eligible(item: dict) -> bool:
    """Dotovateľná podľa anotácie (obal ani zálohovaná PET fľaša nie, non-ideal F)."""
    return item.get("ai", {}).get("is_subsidy_eligible", True) is not False


def hits_craving(item: dict, scores: ItemScores) -> bool:
    """Položka, ktorú profil dovoľuje a AI ju vyhodnotila ako jasnú zhodu s dnešnou chuťou."""
    return scores.allowed(item) and _eligible(item) and scores.score(item) >= CRAVING_HIT


def has_craving_main(canteen: dict, scores: ItemScores) -> bool:
    """Má jedáleň hlavné jedlo na dnešnú chuť (a dovolené profilom)?"""
    return any(it["role"] == Role.MAIN and hits_craving(it, scores) for it in canteen["items"])


def pick_treat(canteen: dict, scores: ItemScores) -> dict | None:
    """Najlepšia položka na chuť, ktorá nie je hlavné jedlo: najvyššia zhoda, dezert pred ostatnými, potom najlacnejšia."""
    candidates = [it for it in canteen["items"] if it["role"] in TREAT_ROLES and hits_craving(it, scores)]
    if not candidates:
        return None
    return min(candidates, key=lambda it: (-scores.score(it), TREAT_ROLES.index(treat_kind(it)), it["price"]))


def treat_words(treats: list[dict]) -> tuple[str, str, str]:
    """Slová pre upozornenie: ("dezert", "ktorý", "Dezert"), ak sú všetky pridané položky dezerty; zmes = "niečo"."""
    words = {TREAT_WORDS.get(treat_kind(t), MIXED_WORDS) for t in treats}
    return words.pop() if len(words) == 1 else MIXED_WORDS
