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


class LiveMenus:
    """Predvolený deň z webu; content_hash sa mení podľa toho, čo vráti `pages`, raw_hash vždy (ako na webe)."""

    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def get(self, date=None, fresh=False):
        self.calls.append((date, fresh))
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return {"date": "2026-11-30", "source": page.get("source", "live"), "content_hash": page.get("hash"), "raw_hash": str(len(self.calls)),
                "error": page.get("error"), "canteens": [{"name": "Jedáleň A", "items": [{"name": "Rizoto"}]}]}


class CountingAnnotator(FakeAnnotator):
    def __init__(self):
        self.runs = 0

    def enrich(self, items):
        self.runs += 1
        super().enrich(items)


def test_refresh_skips_memory_cache_and_runs_ai_only_on_change():
    menus, annotator = LiveMenus([{"hash": "a"}, {"hash": "a"}, {"hash": "b"}]), CountingAnnotator()
    prefetcher = MenuPrefetcher(menus, annotator, FakePairing())
    assert [prefetcher.refresh_once() for _ in range(3)] == [True, False, True]
    assert menus.calls == [(None, True)] * 3  # vždy predvolený deň, mimo pamäťovej cache
    assert annotator.runs == 2
    assert prefetcher.snapshot()["last_refresh"] and prefetcher.snapshot()["refresh_error"] is None


def test_refresh_never_raises_and_reports_outage():
    menus = LiveMenus([RuntimeError("web dole, cache prázdna"), {"source": "cache", "hash": "a", "error": "timeout"}])
    prefetcher = MenuPrefetcher(menus, CountingAnnotator(), FakePairing())
    assert prefetcher.refresh_once() is False
    assert "web dole" in prefetcher.snapshot()["refresh_error"]
    assert prefetcher.refresh_once() is False  # uložená kópia nie je "zmena" ponuky
    assert prefetcher.snapshot()["refresh_error"] == "timeout"


def test_menu_service_fresh_bypasses_memory_cache(tmp_path, monkeypatch):
    from jedalen.menu.service import MenuFileCache, MenuService

    service = MenuService("http://x", MenuFileCache(tmp_path / "menu.json"))
    fetched = []

    def fake_fetch(date):
        fetched.append(date)
        return {"date": "2026-11-30", "days": [], "canteens": [], "source": "live",
                "scraped_at": "2026-11-30T10:00:00", "raw_hash": str(len(fetched))}

    monkeypatch.setattr(service, "_fetch_live", fake_fetch)
    assert service.get()["raw_hash"] == "1"
    assert service.get()["raw_hash"] == "1"  # z pamäte
    assert service.get(fresh=True)["raw_hash"] == "2"
    assert service.get("2026-11-30")["raw_hash"] == "2"  # obnova aktualizovala aj kľúč podľa dátumu


def test_content_hash_ignores_scrape_metadata_but_not_prices():
    from jedalen.menu.service import content_hash

    menu = {"date": "2026-11-30", "canteens": [{"name": "A", "items": [{"id": "i1", "name": "Rizoto", "price": "4.40"}]}]}
    same = {**menu, "raw_hash": "iné HTML", "scraped_at": "2026-11-30T10:01:00", "source": "live"}
    pricier = {"date": "2026-11-30", "canteens": [{"name": "A", "items": [{"id": "i1", "name": "Rizoto", "price": "4.60"}]}]}
    assert content_hash(menu) == content_hash(same)
    assert content_hash(menu) != content_hash(pricier)
