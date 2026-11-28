from datetime import date as Date
from datetime import UTC, datetime, timedelta
from datetime import time as clock

import pytest

from jedalen.profiles import Prefs, ProfileNotFound
from jedalen.services.calendar import (
    CalendarService,
    InvalidCalendarToken,
    fold,
    ics_escape,
    load_or_create_secret,
    purchased_event,
    render_calendar,
    sign,
    suggestion_event,
    verify,
)

SECRET = "test-secret"
LUNCH = clock(11, 30)
MENU = {"date": "2026-11-30", "source": "live", "scraped_at": "2026-11-30T06:30:12", "canteens": []}

# demo scenár (spec kap. 12): hlavné jedlo 3,80 € + 0,50 € -> 4,30 € -> 1 dotácia, zaplatí 1,90 €
DEMO_OPTION = {
    "canteen": "Jedáleň Němcovej", "total": 4.30, "refund": 2.40, "pay": 1.90, "subsidies": 1, "base": 0.0,
    "items": [{"name": "Zeleninové rizoto", "qty": 1}, {"name": "Ovocný šalát", "qty": 1}],
    "nutrition": {"protein_g": 21.4, "carbs_g": 88, "fat_g": 22, "kcal": 640},
}


# --- token

def test_token_roundtrip():
    assert verify(sign(42, SECRET), SECRET) == 42


@pytest.mark.parametrize("token", ["", "42", "42-", "abc-def", "43-" + sign(42, SECRET).split("-")[1],
                                   sign(42, "iny-kluc"), sign(42, SECRET)[:-1] + "0"])
def test_forged_token_rejected(token):
    if token == sign(42, SECRET):
        pytest.skip("náhodne zhodný podpis")
    with pytest.raises(InvalidCalendarToken):
        verify(token, SECRET)


def test_secret_is_generated_once_and_reused(tmp_path):
    path = tmp_path / "calendar_secret"
    first = load_or_create_secret("", path)
    assert len(first) == 64 and load_or_create_secret("", path) == first
    assert load_or_create_secret("z-env", path) == "z-env"


# --- formát iCalendar

def test_escape_special_characters():
    assert ics_escape("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"


def test_fold_long_lines_by_utf8_bytes():
    line = "DESCRIPTION:" + "ž" * 100  # 2 bajty na znak
    folded = fold(line)
    parts = folded.split("\r\n")
    assert all(len(p.encode()) <= 75 for p in parts)
    assert parts[0] + "".join(p[1:] for p in parts[1:]) == line  # pokračovanie = medzera + text


def test_calendar_structure():
    event = suggestion_event(7, "2026-11-30", DEMO_OPTION, MENU, [], "", LUNCH, "http://x")
    ics = render_calendar([event], "Obedy", now=datetime(2026, 11, 28, 12, tzinfo=UTC))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert "\n" not in ics.replace("\r\n", "")
    assert "UID:obed-7-2026-11-30@dotacka" in ics
    assert "DTSTART:20261130T113000" in ics and "DTEND:20261130T120000" in ics
    assert "TRIGGER:-PT15M" in ics
    assert ics.count("BEGIN:VEVENT") == ics.count("END:VEVENT") == 1


# --- obsah udalosti

def test_demo_scenario_event():
    event = suggestion_event(7, "2026-11-30", DEMO_OPTION, MENU, [], "", LUNCH, "http://x")
    assert event.summary == "Obed: Zeleninové rizoto, Ovocný šalát · zaplatíš 1,90 €"
    assert "Spolu 4,30 € → 1× dotácia, vrátia 2,40 €, zaplatíš 1,90 €." in event.description
    assert "Návrh (Draft)" in event.description and "Merané" in event.description
    assert "Odhad AI: ~640 kcal · bielkoviny 21 g · sacharidy 88 g · tuky 22 g." in event.description
    assert event.location == "Jedáleň Němcovej"


def test_cached_menu_is_labelled():
    event = suggestion_event(7, "2026-11-30", DEMO_OPTION, {**MENU, "source": "cache"}, [], "", LUNCH, "")
    assert "uložená kópia" in event.description


def test_purchased_day_shows_ledger_not_new_suggestion():
    event = purchased_event(7, "2026-11-30", 4.30, LUNCH, "")
    assert event.summary == "Obed kúpený · 4,30 €" and "1× dotácia (2,40 €)" in event.description
    assert event.alarm_minutes == 0


def test_purchased_in_band_gap_is_not_guessed():  # non-ideal A
    event = purchased_event(7, "2026-11-30", 16.00, LUNCH, "")
    assert "nie je v pravidlách definované" in event.description


# --- služba s falošnými závislosťami (bez databázy a AI)

class FakeMenus:
    def get(self, date=None):
        today = Date.today()
        days = [today - timedelta(days=1), today, today + timedelta(days=1), today + timedelta(days=2)]
        return {**MENU, "date": (date or today.isoformat()), "days": [{"date": d.isoformat()} for d in days]}


class FakeRecommender:
    def __init__(self):
        self.menus = FakeMenus()
        self.calls = 0

    def recommend(self, user, req):
        from jedalen.services.recommend import NoMenu
        self.calls += 1
        if req.date == (Date.today() + timedelta(days=2)).isoformat():
            raise NoMenu("zatvorené")
        return {"options": [DEMO_OPTION], "explained_index": None, "notices": [], "explanation": ""}


class FakePrefs:
    def get(self, uid):
        if uid != 7:
            raise ProfileNotFound("nie")
        return uid, "Študent", Prefs()


class FakeLedger:
    def __init__(self, bought=None):
        self.bought = bought or {}

    def day(self, uid, date):
        return {"eligible": self.bought.get(date, 0.0)}


def service(ledger=None):
    return CalendarService(FakeRecommender(), FakePrefs(), ledger or FakeLedger(), SECRET, LUNCH)


def test_feed_has_upcoming_days_only_and_skips_closed_days():
    cal = service()
    ics = cal.feed(cal.token(7))
    today = Date.today()
    assert f"UID:obed-7-{today.isoformat()}@dotacka" in ics
    assert f"UID:obed-7-{(today + timedelta(days=1)).isoformat()}@dotacka" in ics
    assert (today - timedelta(days=1)).isoformat() not in ics   # minulosť nie
    assert ics.count("BEGIN:VEVENT") == 2                        # zatvorený deň bez udalosti


def test_feed_is_cached_between_calendar_refreshes():
    cal = service()
    cal.feed(cal.token(7))
    calls = cal.recommender.calls
    cal.feed(cal.token(7))
    assert cal.recommender.calls == calls


def test_feed_uses_ledger_for_purchased_day():
    today = Date.today().isoformat()
    cal = service(FakeLedger({today: 4.30}))
    assert "Obed kúpený · 4\\,30 €" in cal.feed(cal.token(7))


def test_feed_rejects_bad_token_and_deleted_user():
    cal = service()
    with pytest.raises(InvalidCalendarToken):
        cal.feed("7-zly")
    with pytest.raises(InvalidCalendarToken):
        cal.feed(cal.token(8))
