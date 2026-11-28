"""Ktorá príloha k jedlu patrí (stehno + zemiaky, paprikáš + knedľa) - podľa zvyklostí slovenskej kuchyne.

Kód vie, ŽE jedlo potrebuje prílohu; AI posúdi, KTORÁ sa k nemu hodí. Cache podľa dvojice názvov.
"""
from __future__ import annotations

import logging
from itertools import permutations

from ..menu.roles import Role
from .cache import JsonFileCache, run_parallel
from .client import LLMClient

log = logging.getLogger(__name__)

PAIR_MIN = 5       # dvojice s nižším skóre optimalizátor nepustí
PAIR_UNKNOWN = 5   # chýbajúce skóre (AI nedostupná) = neutrálne, teda povolené

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["pairs"],
    "properties": {"pairs": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["main", "side", "score"],
        "properties": {"main": {"type": "string"}, "side": {"type": "string"}, "score": {"type": "integer"}}}}},
}
SYSTEM = """Si skúsený kuchár slovenskej školskej jedálne. Dostaneš hlavné jedlá a prílohy, ktoré sa dnes
predávajú zvlášť. Pre KAŽDÚ dvojicu (hlavné jedlo, príloha) urči score 0-10: ako bežne sa táto príloha
k tomuto jedlu podáva v slovenskej kuchyni. Neposudzuj chuť ani kvalitu, iba kulinárske zvyklosti.
Vodítka: knedľa (kysnutá, karlovarská) patrí k jedlám s omáčkou (guláš, sviečková, paprikáš, segedín),
nie k pečenému či vyprážanému mäsu. Pečené stehno a rezne: zemiaky, kaša, ryža. Soté a čína: ryža.
Ryba: zemiaky, kaša. Omáčkové jedlá: ryža, cestoviny, knedľa, nokerle. Chlieb je slabá náhrada (3-5).
10 = klasika, 5-7 = bežné a v poriadku, 0-3 = takto sa to neje."""


def pair_key(main: str, side: str) -> str:
    return f"{main} || {side}"


class PairScores:
    """Skóre 0-10 pre dvojicu (jedlo, príloha)."""

    def __init__(self, scores: dict[str, int]):
        self._scores = scores

    def score(self, main: dict, side: dict) -> int:
        return self._scores.get(pair_key(main["name"], side["name"]), PAIR_UNKNOWN)


class PairingScorer:
    def __init__(self, llm: LLMClient, cache: JsonFileCache):
        self.llm = llm
        self.cache = cache

    def scores(self, canteens: list[dict]) -> PairScores:
        """Skóre pre všetky dvojice v rámci každej jedálne; chýbajúce dopočíta AI (jedno volanie na jedáleň)."""
        jobs = []
        for c in canteens:
            mains = sorted({it["name"] for it in c["items"] if it.get("needs_side")})
            sides = sorted({it["name"] for it in c["items"] if it["role"] == Role.SIDE})
            if mains and sides and any(pair_key(m, s) not in self.cache for m in mains for s in sides):
                jobs.append((mains, sides))
        for result in run_parallel(lambda job: self._score_canteen(*job), jobs):
            self.cache.update(result)
        return PairScores(self.cache.data)

    def _score_canteen(self, mains: list[str], sides: list[str]) -> dict[str, int]:
        ids_m = {f"m{i}": n for i, n in enumerate(mains)}
        ids_s = {f"s{i}": n for i, n in enumerate(sides)}
        user = ("Hlavné jedlá:\n" + "\n".join(f"{k} | {n}" for k, n in ids_m.items())
                + "\n\nPrílohy:\n" + "\n".join(f"{k} | {n}" for k, n in ids_s.items())
                + "\n\nV poli pairs použi id (napr. main=m0, side=s1) a vráť všetky kombinácie.")
        try:
            raw = self.llm.complete_json(SYSTEM, user, schema=SCHEMA, temperature=0)
        except Exception as e:  # AI nedostupná -> neutrálne skóre
            log.warning("pairing failed: %s", e)
            return {}
        out = {}
        for p in raw.get("pairs", []):
            main, side = ids_m.get(str(p.get("main"))), ids_s.get(str(p.get("side")))
            if main and side and isinstance(p.get("score"), (int, float)):
                out[pair_key(main, side)] = int(max(0, min(10, p["score"])))
        return out


def assign_sides(mains: list[dict], sides: list[dict], pairs: PairScores) -> list[tuple[dict, dict, int]] | None:
    """Najlepšie priradenie príloh k jedlám (každé jedlo práve jednu) ako [(jedlo, príloha, skóre)].
    None, ak sa nedá spárovať rozumne (niektorá dvojica pod PAIR_MIN)."""
    if len(sides) != len(mains):
        return None
    best, best_total = None, -1
    for perm in set(permutations(range(len(sides)))):
        scores = [pairs.score(m, sides[j]) for m, j in zip(mains, perm, strict=True)]
        if min(scores, default=10) < PAIR_MIN:
            continue
        if sum(scores) > best_total:
            best, best_total = [(m, sides[j], s) for m, j, s in zip(mains, perm, scores, strict=True)], sum(scores)
    return best
