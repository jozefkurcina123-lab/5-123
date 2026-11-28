"""Automatické plánovanie obedov na týždeň (prepínač v appke, uložený v preferenciách ako `auto_plan`).

- off    — vypnuté (kalendár ukazuje živé návrhy ako doteraz)
- review — „Navrhni, ja schválim“: appka vyskladá návrh na každý deň, do kalendára ide až schválený deň
- auto   — „Plne automaticky“: návrhy sa schvália samé a idú rovno do kalendára

Plán sa skladá tým istým optimalizátorom ako AI návrh (preferencie, obľúbené jedálne, prah dotácie).
Uložený plán je stály: po schválení sa už sám nemení (na rozdiel od živého návrhu, ktorý sa prepočítava).
Plán NIE JE nákup — do evidencie (ledger) sa obed dostane až potvrdením „Pridať nákup“ (spec kap. 7).
"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime

from database import LedgerRepository, PlanRepository, ProfileRepository, User

from ..menu import MenuService
from ..money import ZERO, dec
from .recommend import NoMenu, RecommendService
from .recommend import Request as RecommendInput

MAX_DAYS = 5
OPTION_FIELDS = ("canteen", "total", "refund", "pay", "subsidies", "nutrition")


class PlanError(Exception):
    """Deň mimo plánu alebo pre deň nie je čo navrhnúť (API vráti 400)."""


def upcoming_days(menus: MenuService, max_days: int = MAX_DAYS) -> list[str]:
    """Dni s lístkom od dneška (TUKE zverejňuje lístok dopredu), najviac `max_days`."""
    menu = menus.get(None)
    today = Date.today().isoformat()
    days = sorted({d["date"] for d in menu.get("days", [])} | {menu["date"]})
    return [d for d in days if d >= today][:max_days]


def trim(option: dict) -> dict:
    """Návrh optimalizátora -> to, čo treba uložiť (zobrazenie v appke a udalosť v kalendári)."""
    items = [{"id": it["id"], "name": it["name"], "qty": it["qty"], "price": it["price"]} for it in option["items"]]
    return {"items": items, **{key: option.get(key) for key in OPTION_FIELDS}}


class PlanService:
    def __init__(self, recommender: RecommendService, preferences: ProfileRepository, plans: PlanRepository,
                 ledger: LedgerRepository, max_days: int = MAX_DAYS):
        self.recommender = recommender
        self.preferences = preferences
        self.plans = plans
        self.ledger = ledger
        self.max_days = max_days

    # --- čítanie (a doplnenie chýbajúcich dní)
    def week(self, uid: int) -> dict:
        """Plán na dni s lístkom. Chýbajúce dni sa vyskladajú; v režime auto sa návrhy schvália samé."""
        user, mode = self._user(uid)
        days = upcoming_days(self.recommender.menus, self.max_days)
        if mode == "off" or not days:
            return {"mode": mode, "days": []}
        if mode == "auto":
            self.plans.approve_proposed(uid, days[0])
        stored = self.plans.range(uid, days[0], days[-1])
        out = []
        for day in days:
            plan = stored.get(day) or self._create(user, day, "approved" if mode == "auto" else "proposed")
            bought = dec(self.ledger.day(uid, day)["eligible"]) > ZERO
            out.append({"date": day, "plan": plan, "bought": bought})
        return {"mode": mode, "days": out}

    def approved(self, uid: int) -> dict[str, dict]:
        """Schválené dni {deň: návrh} - pre kalendár."""
        return {d["date"]: d["plan"]["option"] for d in self.week(uid)["days"]
                if d["plan"] and d["plan"]["status"] == "approved"}

    # --- akcie študenta
    def approve(self, uid: int, day: str) -> dict:
        self._ensure(uid, day)
        self.plans.set_status(uid, day, "approved")
        return self.week(uid)

    def skip(self, uid: int, day: str) -> dict:
        """V ten deň obed neplánujem (napr. nie som v škole)."""
        self._ensure(uid, day)
        self.plans.set_status(uid, day, "skipped")
        return self.week(uid)

    def swap(self, uid: int, day: str) -> dict:
        """Iný návrh na deň (ďalší z top návrhov optimalizátora); výmena = študent si vybral -> schválené."""
        user, _ = self._user(uid)
        self._check_day(day)
        options = self._options(user, day)
        if not options:
            raise PlanError("Na tento deň nemám iný návrh.")
        current = self.plans.range(uid, day, day).get(day)
        choice = (current["choice"] + 1) % len(options) if current else 0
        self.plans.save(uid, day, "approved", choice, options[choice])
        return self.week(uid)

    def approve_all(self, uid: int) -> dict:
        days = upcoming_days(self.recommender.menus, self.max_days)
        if days:
            self.plans.approve_proposed(uid, days[0])
        return self.week(uid)

    def preferences_changed(self, uid: int) -> None:
        """Nové preferencie = neschválené návrhy sa vyskladajú nanovo; schválené dni ostanú, ako boli."""
        self.plans.drop_proposed(uid, Date.today().isoformat())

    # --- pomocné
    def _user(self, uid: int) -> tuple[User, str]:
        _, name, prefs = self.preferences.get(uid)
        return User(id=uid, email=None, name=name, created_at=datetime.now()), prefs.auto_plan

    def _check_day(self, day: str) -> None:
        if day not in upcoming_days(self.recommender.menus, self.max_days):
            raise PlanError("Tento deň sa nedá plánovať (nie je v lístku alebo už prešiel).")

    def _ensure(self, uid: int, day: str) -> None:
        """Deň musí mať plán (inak ho vyskladáme), aby sa dal schváliť alebo vynechať."""
        self._check_day(day)
        if day not in self.plans.range(uid, day, day):
            user, _ = self._user(uid)
            if not self._create(user, day, "proposed"):
                raise PlanError("Na tento deň nemám návrh.")

    def _create(self, user: User, day: str, status: str) -> dict | None:
        options = self._options(user, day)
        if not options:
            return None
        self.plans.save(user.id, day, status, 0, options[0])
        return self.plans.range(user.id, day, day).get(day)

    def _options(self, user: User, day: str) -> list[dict]:
        """Návrhy optimalizátora na deň, najlepší (rovnaký ako v kalendári) prvý."""
        try:
            result = self.recommender.recommend(user, RecommendInput(day, [], "", "auto"))
        except NoMenu:
            return []
        options = result["options"]
        index = result.get("explained_index")
        if index is not None:
            options = [options[index]] + [o for i, o in enumerate(options) if i != index]
        return [trim(o) for o in options]
