from datetime import datetime
from datetime import time as clock

from jedalen.services.prefetch import MenuPrefetcher, next_run, parse_times

TIMES = (clock(6, 30), clock(10, 0))


def test_parse_times_sorts_dedupes_and_skips_garbage():
    assert parse_times("10:00, 06:30,10:00,zle,25:99") == TIMES
    assert parse_times("off") == ()
    assert parse_times("") == ()


def test_next_run_same_day_later_slot():
    assert next_run(datetime(2026, 11, 26, 8, 0), TIMES) == datetime(2026, 11, 26, 10, 0)  # štvrtok


def test_next_run_is_strictly_after_now():
    assert next_run(datetime(2026, 11, 26, 10, 0), TIMES) == datetime(2026, 11, 27, 6, 30)


def test_next_run_skips_weekend():
    friday_evening = datetime(2026, 11, 27, 18, 0)
    assert next_run(friday_evening, TIMES) == datetime(2026, 11, 30, 6, 30)  # pondelok
    assert next_run(datetime(2026, 11, 28, 9, 0), TIMES) == datetime(2026, 11, 30, 6, 30)  # sobota


def test_next_run_disabled():
    assert next_run(datetime(2026, 11, 26, 8, 0), ()) is None


class FakeMenus:
    def __init__(self, fail=False):
        self.fail = fail

    def get(self, date=None):
        if self.fail:
            raise RuntimeError("web jedálne nedostupný a cache prázdna")
        return {"date": "2026-11-26", "source": "cache", "canteens": [
            {"name": "Jedáleň A", "items": [{"name": "Rizoto"}, {"name": "Šalát"}]},
            {"name": "Zatvorená", "items": []},
        ]}


class FakeAnnotator:
    def enrich(self, items):
        for it in items:
            it["ai"] = {"status": "unknown"} if it["name"] == "Šalát" else {"status": "ok"}


class FakePairing:
    def __init__(self):
        self.canteens = None

    def scores(self, canteens):
        self.canteens = canteens


def test_run_once_warms_annotations_and_pairing():
    pairing = FakePairing()
    status = MenuPrefetcher(FakeMenus(), FakeAnnotator(), pairing).run_once()
    assert status.ok and status.date == "2026-11-26" and status.source == "cache"
    assert status.items == 2 and status.unknown_macros == 1
    assert [c["name"] for c in pairing.canteens] == ["Jedáleň A"]  # zatvorené jedálne AI nepýtame


def test_run_once_never_raises():
    prefetcher = MenuPrefetcher(FakeMenus(fail=True), FakeAnnotator(), FakePairing())
    status = prefetcher.run_once()
    assert status.ok is False and "nedostupný" in status.error
    assert prefetcher.snapshot()["ok"] is False
