import threading

import psycopg
import pytest

from database import (
    SCHEMA_VERSION,
    Database,
    DatabaseUnavailable,
    LedgerRepository,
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


def test_database_down_raises_unavailable():
    db = Database("postgresql://dotacka:dotacka@127.0.0.1:1/dotacka", timeout_s=1)
    with pytest.raises(DatabaseUnavailable), db.connect():
        pass
    db.close()
