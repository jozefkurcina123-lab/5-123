"""Automatické plánovanie obedov: režimy off / review / auto, schválenie, výmena, vynechanie a kalendár.

Bez databázy a AI: plán, preferencie, lístok a evidencia sú falošné; logiku robí skutočný PlanService.
"""
from datetime import date as Date
from datetime import time as clock
from datetime import timedelta

import pytest

from jedalen.profiles import Prefs
from jedalen.services.calendar import CalendarService
from jedalen.services.planning import PlanError, PlanService
from jedalen.services.recommend import NoMenu

TODAY = Date.today()
DAYS = [(TODAY + timedelta(days=i)).isoformat() for i in range(3)]
CLOSED = DAYS[2]  # v tento deň sa nevarí


def option(name, pay):
    return {"items": [{"id": f"id-{name}", "name": name, "qty": 1, "price": 4.40}], "canteen": "Bistro",
            "total": 4.40, "refund": 2.40, "pay": pay, "subsidies": 1, "nutrition": {"kcal": 600, "protein_g": 20}}


class FakeMenus:
    def get(self, date=None):
        return {"date": date or DAYS[0], "source": "live", "scraped_at": f"{DAYS[0]}T06:30:00",
                "days": [{"date": (TODAY - timedelta(days=1)).isoformat()}] + [{"date": d} for d in DAYS]}


class FakeRecommender:
    def __init__(self):
        self.menus = FakeMenus()
        self.calls = 0

    def recommend(self, user, req):
        self.calls += 1
        if req.date == CLOSED:
            raise NoMenu("nevarí sa")
        # najlepší podľa preferencií je druhý v poradí (explained_index) - plán ho musí dať prvý
        return {"options": [option("Lacné", 1.90), option("Najlepšie", 2.00), option("Iné", 2.10)],
                "explained_index": 1}


class FakePrefs:
    def __init__(self, mode):
        self.mode = mode

    def get(self, uid):
        return uid, "Študent", Prefs(auto_plan=self.mode)


class FakePlans:
    """V pamäti, rovnaké správanie ako database.PlanRepository."""

    def __init__(self):
        self.rows = {}

    def range(self, uid, first, last):
        return {d: dict(r) for (u, d), r in self.rows.items() if u == uid and first <= d <= last}

    def save(self, uid, date, status, choice, opt):
        self.rows[(uid, date)] = {"status": status, "choice": choice, "option": opt, "total": opt["total"],
                                  "pay": opt["pay"], "subsidies": opt["subsidies"]}

    def set_status(self, uid, date, status):
        self.rows[(uid, date)]["status"] = status
        return True

    def approve_proposed(self, uid, first):
        for (u, d), r in self.rows.items():
            if u == uid and d >= first and r["status"] == "proposed":
                r["status"] = "approved"

    def drop_proposed(self, uid, first):
        for key in [k for k, r in self.rows.items() if k[0] == uid and k[1] >= first and r["status"] == "proposed"]:
            del self.rows[key]


class FakeLedger:
    def __init__(self, bought=None):
        self.bought = bought or {}

    def day(self, uid, date):
        return {"eligible": self.bought.get(date, 0.0)}


def planner(mode, ledger=None):
    return PlanService(FakeRecommender(), FakePrefs(mode), FakePlans(), ledger or FakeLedger())


def statuses(week):
    return [(d["date"], d["plan"]["status"] if d["plan"] else None) for d in week["days"]]


def test_off_mode_plans_nothing():
    p = planner("off")
    assert p.week(7) == {"mode": "off", "days": []}
    assert p.recommender.calls == 0


def test_review_mode_proposes_best_option_and_does_not_recompute():
    p = planner("review")
    week = p.week(7)
    assert statuses(week) == [(DAYS[0], "proposed"), (DAYS[1], "proposed"), (CLOSED, None)]  # minulý deň nie
    assert week["days"][0]["plan"]["option"]["items"][0]["name"] == "Najlepšie"          # ako v kalendári
    calls = p.recommender.calls
    p.week(7)
    # uložený plán je stály: znova sa skúša iba zatvorený deň (lacné - nevarí sa, AI sa nevolá)
    assert p.recommender.calls == calls + 1


def test_auto_mode_approves_by_itself():
    p = planner("auto")
    assert statuses(p.week(7))[:2] == [(DAYS[0], "approved"), (DAYS[1], "approved")]


def test_switching_review_to_auto_approves_waiting_days():
    p = planner("review")
    p.week(7)
    p.preferences.mode = "auto"
    assert statuses(p.week(7))[:2] == [(DAYS[0], "approved"), (DAYS[1], "approved")]


def test_approve_skip_and_approve_all():
    p = planner("review")
    p.approve(7, DAYS[0])
    p.skip(7, DAYS[1])
    assert statuses(p.week(7))[:2] == [(DAYS[0], "approved"), (DAYS[1], "skipped")]
    assert list(p.approved(7)) == [DAYS[0]]        # vynechaný a čakajúci deň do kalendára nejdú


def test_swap_cycles_options_and_counts_as_approval():
    p = planner("review")
    p.week(7)                                        # študent najprv vidí plán (choice 0 = „Najlepšie“)
    names = []
    for _ in range(4):
        day = next(d for d in p.swap(7, DAYS[0])["days"] if d["date"] == DAYS[0])
        assert day["plan"]["status"] == "approved"
        names.append(day["plan"]["option"]["items"][0]["name"])
    assert names == ["Lacné", "Iné", "Najlepšie", "Lacné"]   # prvý plán bol „Najlepšie“ (choice 0)


def test_new_preferences_redo_proposals_but_keep_approved_days():
    p = planner("review")
    p.week(7)
    p.approve(7, DAYS[0])
    p.preferences_changed(7)
    assert (7, DAYS[0]) in p.plans.rows and (7, DAYS[1]) not in p.plans.rows
    assert statuses(p.week(7))[:2] == [(DAYS[0], "approved"), (DAYS[1], "proposed")]   # vyskladá nanovo


def test_days_outside_the_menu_are_refused():
    p = planner("review")
    with pytest.raises(PlanError):
        p.approve(7, (TODAY - timedelta(days=1)).isoformat())   # včerajšok sa už neplánuje
    with pytest.raises(PlanError):
        p.approve(7, CLOSED)                                    # v ten deň sa nevarí, niet čo schváliť


def test_calendar_shows_only_approved_and_bought_days():
    ledger = FakeLedger()
    p = planner("review", ledger)
    p.week(7)
    p.approve(7, DAYS[0])
    ledger.bought[DAYS[1]] = 4.30                               # druhý deň už kúpil (plán len čakal)
    cal = CalendarService(p.recommender, p.preferences, ledger, "secret", clock(11, 30), planner=p)
    ics = cal.feed(cal.token(7))
    assert ics.count("BEGIN:VEVENT") == 2
    assert "SUMMARY:Obed: Najlepšie · zaplatíš 2\\,00 €" in ics
    assert "SUMMARY:Obed kúpený · 4\\,30 €" in ics
