import dataclasses
import threading

import psycopg
import pytest

from database import (
    SCHEMA_VERSION,
    Database,
    DatabaseUnavailable,
    LedgerRepository,
    PlanRepository,
    ProfileRepository,
    SchemaMismatch,
    seed_demo_data,
)
from database.repositories.profiles import write_prefs
from jedalen.profiles import Prefs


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


def test_manual_entry_can_be_corrected_without_duplicating_it(db, uid):
    """Oprava sumy 4,10 € -> 4,30 €: záznam ostane jeden, denný súčet sa prepočíta na 1 dotáciu."""
    ledger = LedgerRepository(db)
    ledger.add_manual(uid, "2026-11-05", "4.10", "Bufet", True, "káva")
    entry_id = ledger.day(uid, "2026-11-05")["entries"][0]["id"]

    assert ledger.update_manual(uid, entry_id, "2026-11-05", "4.30", "Bufet", True, "káva a croissant")
    day = ledger.day(uid, "2026-11-05")
    assert len(day["entries"]) == 1  # nevznikol druhý záznam
    assert (day["entries"][0]["id"], day["entries"][0]["amount"]) == (entry_id, 4.30)
    assert day["entries"][0]["note"] == "káva a croissant"
    assert day["eligible"] == 4.30 and day["total"] == 4.30
    with db.connect() as con:
        assert con.execute("SELECT amount_cents FROM ledger WHERE id=%s", (entry_id,)).fetchone()["amount_cents"] == 430
        assert con.execute("SELECT count(*) AS n FROM ledger").fetchone()["n"] == 1
    assert ledger.month(uid, "2026-11")["days"]["2026-11-05"]["subsidies"] == 1


def test_only_own_manual_entry_can_be_corrected(db, uid):
    ledger = LedgerRepository(db)
    with db.connect() as con:
        other = con.execute('INSERT INTO "user"(name) VALUES (%s) RETURNING id', ("Iný",)).fetchone()["id"]
        seed_id = con.execute("INSERT INTO ledger(user_id, date, amount_cents, source) "
                              "VALUES (%s, '2026-11-06', 420, 'seed') RETURNING id", (uid,)).fetchone()["id"]
    ledger.add_manual(uid, "2026-11-06", "4.10", "Bufet", True, "")
    manual_id = ledger.day(uid, "2026-11-06")["entries"][-1]["id"]

    assert ledger.update_manual(other, manual_id, "2026-11-06", "9.99", "Cudzie", True, "") is False
    assert ledger.update_manual(uid, seed_id, "2026-11-06", "9.99", "Seed", True, "") is False
    day = ledger.day(uid, "2026-11-06")
    assert [(e["id"], e["amount"]) for e in day["entries"]] == [(seed_id, 4.20), (manual_id, 4.10)]


def test_eaten_lists_confirmed_basket_items_only(db, uid):
    repo = LedgerRepository(db)
    line = lambda name, qty=1: {"name": name, "qty": qty, "canteen": "J7", "eligible": True, "line_total": 1.0}
    repo.add_purchase(uid, "2026-12-01", [line("Rizoto"), line("Puding", 2)], 4.30, 1, 2.40)
    repo.add_purchase(uid, "2026-12-03", [line("Mimo rozsahu")], 1.0, 0, 0)
    deleted = repo.add_purchase(uid, "2026-12-02", [line("Zmazané")], 1.0, 0, 0)
    with db.connect() as con:
        con.execute("DELETE FROM ledger WHERE basket_id=%s", (deleted,))  # používateľ nákup zmazal
    assert repo.eaten(uid, "2026-12-01", "2026-12-02") == [
        {"date": "2026-12-01", "name": "Rizoto", "qty": 1}, {"date": "2026-12-01", "name": "Puding", "qty": 2}]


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
        con.execute("UPDATE schema_meta SET version = %s", (SCHEMA_VERSION + 1,))  # novšia DB než aplikácia
    db.close()
    with pytest.raises(SchemaMismatch):
        Database(pg_url).connect().__enter__()


def test_v5_database_is_migrated_without_data_loss(pg_url, uid):
    with psycopg.connect(pg_url, autocommit=True) as con:  # stav pred v6: bez stĺpca, verzia 5
        con.execute("ALTER TABLE preferences DROP COLUMN preferred_canteens")
        con.execute("UPDATE schema_meta SET version = 5")
        con.execute("INSERT INTO preferences(user_id, diet) VALUES (%s, 'vegan')", (uid,))
    db = Database(pg_url)
    uid_, _, prefs = ProfileRepository(db).get(uid)
    with db.connect() as con:
        assert con.execute("SELECT version FROM schema_meta").fetchone()["version"] == SCHEMA_VERSION
    db.close()
    assert (prefs.diet, prefs.preferred_canteens) == ("vegan", [])


def test_v6_database_is_migrated_to_auto_plan(pg_url, uid):
    with psycopg.connect(pg_url, autocommit=True) as con:  # stav pred v7: bez auto_plan a bez meal_plan
        con.execute("ALTER TABLE preferences DROP COLUMN auto_plan")
        con.execute("DROP TABLE meal_plan")
        con.execute("UPDATE schema_meta SET version = 6")
        con.execute("INSERT INTO preferences(user_id, diet) VALUES (%s, 'vegan')", (uid,))
    db = Database(pg_url)
    _, _, prefs = ProfileRepository(db).get(uid)
    assert (prefs.diet, prefs.auto_plan) == ("vegan", "off")
    PlanRepository(db).save(uid, "2026-12-01", "proposed", 0, {"items": [], "total": 4.30, "pay": 1.90})
    db.close()


def test_plan_roundtrip_in_cents_and_status_changes(db, uid):
    plans = PlanRepository(db)
    opt = {"items": [{"id": "i1", "name": "Rizoto", "qty": 1, "price": 3.80}], "canteen": "J7",
           "total": 4.30, "pay": 1.90, "subsidies": 1}
    plans.save(uid, "2026-12-01", "proposed", 0, opt)
    plans.save(uid, "2026-12-02", "proposed", 0, opt)
    with db.connect() as con:
        row = con.execute("SELECT total_cents, pay_cents FROM meal_plan WHERE date='2026-12-01'").fetchone()
    assert (row["total_cents"], row["pay_cents"]) == (430, 190)
    plans.set_status(uid, "2026-12-01", "approved")
    plans.drop_proposed(uid, "2026-12-01")                    # zmena preferencií: čakajúci deň zmizne
    assert {d: r["status"] for d, r in plans.range(uid, "2026-12-01", "2026-12-31").items()} == {"2026-12-01": "approved"}
    assert plans.range(uid, "2026-12-01", "2026-12-01")["2026-12-01"]["option"]["items"][0]["name"] == "Rizoto"
    with db.connect() as con:
        write_prefs(con, uid, Prefs(auto_plan="auto"))
    assert ProfileRepository(db).get(uid)[2].auto_plan == "auto"


def test_preferred_canteens_roundtrip(db, uid):
    with db.connect() as con:
        write_prefs(con, uid, Prefs())
    ProfileRepository(db).save_prefs(uid, Prefs(preferred_canteens=["Bistro Urbánkova 2", "Jedáleň Jedlíkova 7"]))
    assert ProfileRepository(db).get(uid)[2].preferred_canteens == ["Bistro Urbánkova 2", "Jedáleň Jedlíkova 7"]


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


OLD_VERSION = 3  # bez automatickej migrácie (tie sú len od v5, viď MIGRATIONS)


@pytest.mark.parametrize("version", [OLD_VERSION, None], ids=["old-version", "no-schema-meta"])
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

    _create_old_schema(pg_url, OLD_VERSION)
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
