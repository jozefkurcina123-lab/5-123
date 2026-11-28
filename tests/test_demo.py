from collections import defaultdict
from decimal import Decimal

from jedalen.demo import DEMO_EMAILS, history_amounts
from jedalen.subsidy import monthly_limit, subsidy_band

TODAY = "2026-11-28"


def _daily_eligible(entries):
    days = defaultdict(Decimal)
    for e in entries:
        if e.eligible:
            days[e.date] += Decimal(e.amount)
    return days


def test_hana_reaches_monthly_limit_last_month():
    days = _daily_eligible(history_amounts("hana", TODAY))
    earned = sum(subsidy_band(v).safe_count for d, v in days.items() if d.startswith("2026-10"))
    assert earned >= monthly_limit("2026-10")  # non-ideal E


def test_simon_has_days_in_band_gaps():
    days = _daily_eligible(history_amounts("simon", TODAY))
    gaps = [v for v in days.values() if subsidy_band(v).status == "gap"]
    assert Decimal("15.80") in gaps and Decimal("20.80") in gaps  # non-ideal A


def test_viktor_has_near_misses():
    days = _daily_eligible(history_amounts("viktor", TODAY))
    assert sum(Decimal("3.20") <= v < Decimal("4.20") for v in days.values()) >= 3


def test_history_is_before_today_skips_given_days_and_is_deterministic():
    skip = frozenset({"2026-11-27", "2026-11-26"})
    entries = history_amounts("hana", TODAY, skip)
    assert entries == history_amounts("hana", TODAY, skip)
    assert all(e.date < TODAY and e.date not in skip for e in entries)
    assert all(Decimal(e.amount) > 0 for e in entries)
    assert any(not e.eligible for e in entries)  # káva v bufete je nedotovateľná


def test_demo_accounts_are_distinct_tuke_emails():
    assert len(set(DEMO_EMAILS)) == 3 and all(e.endswith("@tuke.sk") for e in DEMO_EMAILS)


def test_reset_accounts_is_idempotent_and_keeps_other_users(pg_url):
    from types import SimpleNamespace

    from database import Database, ProfileRepository, UserRepository
    from jedalen.demo import reset_accounts

    db = Database(pg_url)
    try:
        users = UserRepository(db)
        other = users.create("ja@tuke.sk", "Ja", "hash")
        menus = SimpleNamespace(get=lambda date=None: {"canteens": [{"name": "Jedáleň Jedlíkova 7", "items": []}]})
        c = SimpleNamespace(db=db, menus=menus, auth=SimpleNamespace(users=users), preferences=ProfileRepository(db))
        reset_accounts(c)
        ids = reset_accounts(c)
        with db.connect() as con:
            emails = {r["email"] for r in con.execute('SELECT email FROM "user"').fetchall()}
        assert emails == set(DEMO_EMAILS) | {"ja@tuke.sk"} and users.by_email(other.email)
        hana = ProfileRepository(db).get(ids["hana"])[2]
        assert hana.preferred_canteens == ["Jedáleň Jedlíkova 7"]
        assert ProfileRepository(db).get(ids["viktor"])[2].preferred_canteens == []  # nie sú v lístku
    finally:
        db.close()
