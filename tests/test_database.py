import dataclasses
import threading

import httpx
import psycopg
import pytest

from database import (
    SCHEMA_VERSION,
    Database,
    DatabaseUnavailable,
    LedgerRepository,
    MenuStore,
    ProfileRepository,
    SchemaMismatch,
    seed_demo_data,
)
from database.repositories.profiles import write_prefs
from jedalen.menu.service import MenuFileCache, MenuService, MenuUnavailable
from jedalen.profiles import Prefs

MENU = {"date": "2026-12-01", "canteens": [
    {"name": "Jedáleň Jedlíkova 7", "items": [
        {"id": "i1", "name": "Box na jedlo", "category": "Ostatné", "price": 0.4, "allergens": [], "role": "packaging"},
        {"id": "i2", "name": "Kur.prsia 120g", "category": "Hlavné", "price": 3.8, "allergens": [], "role": "main"},
        {"id": "i3", "name": "Šalát bez ceny", "category": "Šaláty", "price": None, "allergens": [], "role": "salad"},
    ]}]}


@pytest.fixture
def db(pg_url):
    database = Database(pg_url)
    yield database
    database.close()


@pytest.fixture
def uid(db):
    with db.connect() as con:
        return con.execute('INSERT INTO "user"(name) VALUES (%s) RETURNING id', ("Test",)).fetchone()["id"]


def test_money_is_stored_as_exact_cents(db, uid):
    ledger = LedgerRepository(db)
    ledger.add_manual(uid, "2026-11-03", 4.10, "Bistro", True, "")
    ledger.add_manual(uid, "2026-11-03", 0.10, "Bistro", True, "")  # 4.10 + 0.10 vo float != 4.20
    ledger.add_manual(uid, "2026-11-03", 1.50, "Bistro", False, "PET")
    with db.connect() as con:
        assert [r["amount_cents"] for r in con.execute("SELECT amount_cents FROM ledger ORDER BY id")] == [410, 10, 150]
    day = ledger.day(uid, "2026-11-03")
    assert day["eligible"] == 4.20 and day["total"] == 5.70
    assert ledger.month(uid, "2026-11")["days"]["2026-11-03"]["subsidies"] == 1


def test_month_range_includes_whole_month_only(db, uid):
    ledger = LedgerRepository(db)
    for day in ("2026-11-30", "2026-12-01", "2026-12-31", "2027-01-01"):
        ledger.add_manual(uid, day, "4.20", "Bistro", True, "")
    assert list(ledger.month(uid, "2026-12")["days"]) == ["2026-12-01", "2026-12-31"]


def test_gap_day_is_marked_not_guessed(db, uid):
    LedgerRepository(db).add_manual(uid, "2026-11-04", "15.60", "Bistro", True, "")
    day = LedgerRepository(db).month(uid, "2026-11")["days"]["2026-11-04"]
    assert day["gap"] is True and day["subsidies"] == 3  # isté nižšie pásmo


def test_purchase_writes_basket_and_ledger_in_cents(db, uid):
    lines = [{"canteen": "J7", "eligible": True, "line_total": 3.80},
             {"canteen": "J7", "eligible": True, "line_total": 0.50},
             {"canteen": "J7", "eligible": False, "line_total": 0.40}]
    basket_id = LedgerRepository(db).add_purchase(uid, "2026-12-01", lines, 4.70, 1, 2.40)
    with db.connect() as con:
        b = con.execute("SELECT total_cents, subsidy_value_cents, items_json FROM basket WHERE id=%s",
                        (basket_id,)).fetchone()
        rows = con.execute("SELECT amount_cents, is_eligible FROM ledger WHERE basket_id=%s ORDER BY is_eligible",
                           (basket_id,)).fetchall()
    assert (b["total_cents"], b["subsidy_value_cents"]) == (470, 240)
    assert b["items_json"] == lines  # JSONB
    assert [(r["amount_cents"], r["is_eligible"]) for r in rows] == [(40, False), (430, True)]


def test_seed_entries_cannot_be_deleted(db, uid):
    with db.connect() as con:
        seed_id = con.execute("INSERT INTO ledger(user_id, date, amount_cents, source) "
                              "VALUES (%s, '2026-11-03', 420, 'seed') RETURNING id", (uid,)).fetchone()["id"]
    LedgerRepository(db).delete(seed_id)
    assert LedgerRepository(db).day(uid, "2026-11-03")["eligible"] == 4.20


def test_foreign_keys_are_enforced(db):
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.connect() as con:
        con.execute("INSERT INTO ledger(user_id, date, amount_cents, source) VALUES (999, '2026-11-03', 100, 'manual')")


def test_prefs_budget_roundtrip(db, uid):
    profiles = ProfileRepository(db)
    with db.connect() as con:
        write_prefs(con, uid, Prefs())
    profiles.save_prefs(uid, Prefs(max_budget=6.1, skip_types=["polievky"], allergens=[1, 7]))
    with db.connect() as con:
        assert con.execute("SELECT max_budget_cents FROM preferences").fetchone()["max_budget_cents"] == 610
    prefs = profiles.get(uid)[2]
    assert (prefs.max_budget, prefs.skip_types, prefs.allergens) == (6.1, ["polievky"], [1, 7])


def test_seed_creates_profiles(pg_url):
    db = Database(pg_url, seeder=seed_demo_data)
    profiles = ProfileRepository(db).list()
    db.close()
    assert [p["name"] for p in profiles] == ["Študent A", "Študent B"]
    assert profiles[0]["prefs"]["max_budget"] == 6.0


def test_concurrent_start_seeds_only_once(pg_url):
    """Dva procesy/workery naraz: advisory lock zabráni dvojitému seedu."""
    dbs = [Database(pg_url, seeder=seed_demo_data) for _ in range(4)]
    threads = [threading.Thread(target=lambda d=d: ProfileRepository(d).list()) for d in dbs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with dbs[0].connect() as con:
        assert con.execute('SELECT count(*) AS n FROM "user"').fetchone()["n"] == 2
    for d in dbs:
        d.close()


def test_schema_version_mismatch_is_reported_not_dropped(pg_url):
    db = Database(pg_url)
    with db.connect() as con:
        con.execute("UPDATE schema_meta SET version = %s", (SCHEMA_VERSION - 1,))
    db.close()
    with pytest.raises(SchemaMismatch):
        Database(pg_url).connect().__enter__()


def _create_old_schema(url: str, version: int | None) -> None:
    """Tabuľky staršej schémy (v3: "user" bez email/password_hash), voliteľne bez schema_meta."""
    with psycopg.connect(url, autocommit=True) as con:
        con.execute('CREATE TABLE "user" (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name TEXT NOT NULL)')
        if version is not None:
            con.execute("CREATE TABLE schema_meta (version INTEGER NOT NULL)")
            con.execute("INSERT INTO schema_meta VALUES (%s)", (version,))


def _has_email_column(url: str) -> bool:
    with psycopg.connect(url) as con:
        return con.execute("SELECT 1 FROM information_schema.columns "
                           "WHERE table_name = 'user' AND column_name = 'email'").fetchone() is not None


@pytest.mark.parametrize("version", [SCHEMA_VERSION - 1, None], ids=["old-version", "no-schema-meta"])
def test_old_schema_tables_raise_mismatch_before_touching_them(pg_url, version):
    """Nová schema.sql sa nad starými tabuľkami nesmie spustiť (padla by na stĺpci email -> HTTP 500)."""
    _create_old_schema(pg_url, version)
    db = Database(pg_url, seeder=seed_demo_data)
    with pytest.raises(SchemaMismatch, match="docker compose down -v"), db.connect():
        pass
    db.close()
    assert not _has_email_column(pg_url)  # staré tabuľky ostali nedotknuté


def test_schema_mismatch_returns_503_with_instructions(pg_url):
    from fastapi.testclient import TestClient

    from jedalen.api import create_app
    from jedalen.config import load_settings
    from jedalen.container import build_container

    _create_old_schema(pg_url, SCHEMA_VERSION - 1)
    settings = dataclasses.replace(load_settings(), database_url=pg_url)
    with TestClient(create_app(build_container(settings))) as client:
        r = client.post("/api/auth/register",
                        json={"email": "x@example.com", "name": "X", "password": "dlhe-heslo-123"})
    assert r.status_code == 503
    assert "docker compose down -v" in r.json()["detail"]


def test_database_down_raises_unavailable():
    db = Database("postgresql://dotacka:dotacka@127.0.0.1:1/dotacka", timeout_s=1)
    with pytest.raises(DatabaseUnavailable), db.connect():
        pass
    db.close()


def test_dishes_upsert_and_annotations(db):
    store = MenuStore(db)
    sid = store.record_snapshot("2026-12-01", "2026-12-01T10:00:00", "live", "abc")
    assert store.save_dishes(MENU, sid) == 3
    changed = {**MENU, "canteens": [{**MENU["canteens"][0], "items": [{**MENU["canteens"][0]["items"][1], "price": 3.9}]}]}
    store.save_dishes(changed, sid)
    store.apply_annotations({"Kur.prsia 120g": {"type": "hlavné jedlo", "is_vegetarian": False, "is_vegan": False,
                                                "protein_g": 30.0, "kcal": 250.0, "is_subsidy_eligible": True,
                                                "needs_side": True, "confidence": 0.9, "status": "ok"}})
    dishes = {d["name"]: d for d in store.dishes("2026-12-01")}
    assert len(dishes) == 3
    assert dishes["Kur.prsia 120g"]["price_cents"] == 390
    assert dishes["Kur.prsia 120g"]["kcal"] == 250.0 and dishes["Kur.prsia 120g"]["needs_side"] is True
    assert dishes["Šalát bez ceny"]["price_cents"] is None  # non-ideal D
    assert dishes["Box na jedlo"]["ai_status"] is None  # ešte neanotované
    assert dishes["Box na jedlo"]["date"] == "2026-12-01"


def test_invalid_snapshot_status_rejected(db):
    with pytest.raises(ValueError):
        MenuStore(db).record_snapshot(None, "2026-12-01T10:00:00", "weird")


def test_offline_menu_records_cache_snapshot(db, tmp_path):
    cache = MenuFileCache(tmp_path / "menu_cache.json")
    cache.save(None, {**MENU, "source": "live", "scraped_at": "2026-12-01T09:00:00"})
    store = MenuStore(db)
    menus = MenuService("http://invalid", cache, store=store)
    menus.offline = True
    assert menus.get()["source"] == "cache"
    snap = store.snapshots()[0]
    assert snap["status"] == "cache" and snap["date"] == "2026-12-01" and "výpadok" in snap["error"]


def test_failed_menu_records_failed_snapshot(db, tmp_path):
    store = MenuStore(db)
    menus = MenuService("http://invalid", MenuFileCache(tmp_path / "none.json"), store=store)
    menus.offline = True
    with pytest.raises(MenuUnavailable):
        menus.get()
    assert store.snapshots()[0]["status"] == "failed"


def test_live_menu_records_snapshot_and_dishes(db, tmp_path, monkeypatch):
    html = '<div class="jedalen-small"></div>'
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, text=html, request=httpx.Request("GET", a[0])))
    monkeypatch.setattr("jedalen.menu.service.parse_menu", lambda text, date: {"date": MENU["date"], "days": [],
                                                                                "canteens": MENU["canteens"]})
    store = MenuStore(db)
    MenuService("http://x", MenuFileCache(tmp_path / "c.json"), store=store).get()
    snap = store.snapshots()[0]
    assert snap["status"] == "live" and len(snap["raw_hash"]) == 64
    assert len(store.dishes(MENU["date"])) == 3


def test_database_down_does_not_break_menu(tmp_path):
    cache = MenuFileCache(tmp_path / "menu_cache.json")
    cache.save(None, {**MENU, "source": "live", "scraped_at": "2026-12-01T09:00:00"})
    db = Database("postgresql://dotacka:dotacka@127.0.0.1:1/dotacka", timeout_s=1)
    menus = MenuService("http://invalid", cache, store=MenuStore(db))
    menus.offline = True
    assert menus.get()["source"] == "cache"
    db.close()
