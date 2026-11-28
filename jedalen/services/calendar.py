"""Kalendár obedov: študent si raz pridá osobný odkaz a každý deň mu v kalendári pribudne návrh obeda.

Kalendárová aplikácia (Google / Apple / Outlook) si odkaz sama pravidelne sťahuje. Pri každom stiahnutí
server zoberie aktuálny lístok + uložené preferencie a cez existujúci optimalizátor vyskladá najlepší
návrh na každý deň, pre ktorý TUKE zverejnila lístok. Peniaze počíta optimalizátor (Decimal), AI nie.

Udalosť je iba návrh (Draft): do evidencie sa nič nezapíše, kým študent nákup nepotvrdí v appke.
Kalendár sa nevie prihlásiť, preto odkaz nesie podpísaný token (HMAC z ID používateľa) - bez zmeny databázy.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import date as Date
from datetime import UTC, datetime, timedelta
from datetime import time as clock
from pathlib import Path

from database import LedgerRepository, ProfileRepository, User

from ..money import ZERO, dec, eur
from ..profiles import ProfileNotFound
from ..subsidy import subsidy_band
from .planning import PlanService
from .recommend import NoMenu, RecommendService
from .recommend import Request as RecommendInput

log = logging.getLogger(__name__)

MAX_DAYS = 5            # koľko dní dopredu (iba dni, na ktoré je zverejnený lístok)
CACHE_TTL_S = 3600      # kalendár sa sťahuje opakovane; návrh na deň prepočítame najviac raz za hodinu
TOKEN_SIG_LEN = 32      # hex znakov podpisu v odkaze


class InvalidCalendarToken(Exception):
    """Odkaz na kalendár je neplatný alebo podvrhnutý."""


# --- token v odkaze

def load_or_create_secret(configured: str, path: Path) -> str:
    """CALENDAR_SECRET z .env; inak náhodný kľúč uložený v data/ (prežije reštart, odkazy ostanú platné)."""
    if configured.strip():
        return configured.strip()
    try:
        existing = path.read_text().strip()
        if existing:
            return existing
    except OSError:
        pass
    secret = secrets.token_hex(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(secret)
    return secret


def sign(uid: int, secret: str) -> str:
    sig = hmac.new(secret.encode(), f"calendar:{uid}".encode(), hashlib.sha256).hexdigest()[:TOKEN_SIG_LEN]
    return f"{uid}-{sig}"


def verify(token: str, secret: str) -> int:
    uid_text, _, sig = token.partition("-")
    if not uid_text.isdigit() or not sig or not hmac.compare_digest(sign(int(uid_text), secret), token):
        raise InvalidCalendarToken("Neplatný odkaz na kalendár.")
    return int(uid_text)


# --- formát iCalendar (RFC 5545), bez externej knižnice

def ics_escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\n").replace("\n", "\\n"))


def fold(line: str) -> str:
    """Riadky dlhšie ako 75 bajtov (UTF-8) sa zalomia: CRLF + medzera. Nikdy nerozdelí viacbajtový znak."""
    out, current, size = [], "", 0
    for ch in line:
        width = len(ch.encode())
        if size + width > (75 if not out else 74):  # pokračovací riadok začína medzerou
            out.append(current)
            current, size = "", 0
        current += ch
        size += width
    out.append(current)
    return "\r\n ".join(out)


@dataclass
class LunchEvent:
    uid: str
    day: Date
    start: clock
    minutes: int
    summary: str
    description: str
    location: str = ""
    url: str = ""
    alarm_minutes: int = 15


def render_calendar(events: list[LunchEvent], name: str, now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DoTacka//Obedy TUKE//SK", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{ics_escape(name)}", "X-WR-TIMEZONE:Europe/Bratislava",
             "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for e in events:
        start = datetime.combine(e.day, e.start)
        end = start + timedelta(minutes=e.minutes)
        lines += ["BEGIN:VEVENT", f"UID:{e.uid}", f"DTSTAMP:{stamp}",
                  # plávajúci lokálny čas: obed o 11:30 je 11:30 v kalendári študenta (TZ jedálne = TZ študenta)
                  f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}",
                  f"SUMMARY:{ics_escape(e.summary)}", f"DESCRIPTION:{ics_escape(e.description)}",
                  "TRANSP:TRANSPARENT", "STATUS:TENTATIVE"]  # návrh, neblokuje čas v kalendári
        if e.location:
            lines.append(f"LOCATION:{ics_escape(e.location)}")
        if e.url:
            lines.append(f"URL:{e.url}")
        if e.alarm_minutes:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{ics_escape(e.summary)}",
                      f"TRIGGER:-PT{e.alarm_minutes}M", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"


# --- obsah udalosti (čisté funkcie, testovateľné bez databázy a AI)

def _item_names(option: dict) -> str:
    return ", ".join((f'{i["qty"]}× ' if i["qty"] > 1 else "") + i["name"] for i in option["items"])


def suggestion_event(uid: int, day: str, option: dict, menu: dict, notices: list[str], explanation: str,
                     start: clock, app_url: str) -> LunchEvent:
    """Udalosť z najlepšieho návrhu optimalizátora."""
    pay = eur(option["pay"])
    summary = (f'Spolu {eur(option["total"])} → {option["subsidies"]}× dotácia, '
               f'vrátia {eur(option["refund"])}, zaplatíš {pay}.')
    lines = [_item_names(option), "", summary]
    if option.get("base"):
        lines.append(f'Započítané dnešné nákupy z evidencie: {eur(option["base"])}.')
    nutrition = option.get("nutrition") or {}
    if nutrition.get("protein_g"):
        lines.append(f'Odhad AI: ~{round(nutrition.get("kcal", 0))} kcal · bielkoviny {round(nutrition["protein_g"])} g'
                     f' · sacharidy {round(nutrition.get("carbs_g", 0))} g · tuky {round(nutrition.get("fat_g", 0))} g.')
    if explanation:
        lines += ["", explanation]
    lines += [""] + notices
    lines += ["Návrh (Draft) · dotácia očakávaná (Simulácia) - pripíše sa po polnočnom reporte.",
              _source_label(menu), "Potvrď nákup v appke DoTácka, nech sa započíta do evidencie."]
    if app_url:
        lines.append(app_url)
    return LunchEvent(uid=f"obed-{uid}-{day}@dotacka", day=Date.fromisoformat(day), start=start, minutes=30,
                      summary=f"Obed: {_item_names(option)} · zaplatíš {pay}",
                      description="\n".join(lines).strip(),
                      location=option.get("canteen", ""), url=app_url)


def purchased_event(uid: int, day: str, eligible, start: clock, app_url: str) -> LunchEvent:
    """Študent už v ten deň nákup potvrdil: kalendár ukáže skutočný stav, nie nový návrh."""
    band = subsidy_band(dec(eligible))
    if band.status == "gap":
        state = "pásmo nie je v pravidlách definované, over v pokladni"  # non-ideal A: nehádame
    elif band.status == "none":
        state = "pod hranicou 4,20 € - zatiaľ bez dotácie"
    else:
        state = f"{band.count}× dotácia ({eur(band.value_or_zero)}) očakávaná"
    return LunchEvent(uid=f"obed-{uid}-{day}@dotacka", day=Date.fromisoformat(day), start=start, minutes=30,
                      summary=f"Obed kúpený · {eur(eligible)}",
                      description=f"Dotovateľné nákupy dňa: {eur(eligible)} → {state}.\n"
                                  f"Údaje z tvojej evidencie v appke DoTácka.\n{app_url}".strip(),
                      url=app_url, alarm_minutes=0)


def _source_label(menu: dict) -> str:
    when = (menu.get("scraped_at") or "").replace("T", " ")[:16]
    if menu.get("source") == "cache":
        return f"Ceny: uložená kópia lístka z {when} (web jedálne bol nedostupný) - over v pokladni."
    return f"Ceny: web jedálne TUKE (Merané, {when})."


# --- služba

class CalendarService:
    def __init__(self, recommender: RecommendService, preferences: ProfileRepository, ledger: LedgerRepository,
                 secret: str, lunch_time: clock, max_days: int = MAX_DAYS, planner: PlanService | None = None):
        self.recommender = recommender
        self.planner = planner  # automatické plánovanie: kalendár ukáže iba schválené dni
        self.preferences = preferences
        self.ledger = ledger
        self.secret = secret
        self.lunch_time = lunch_time
        self.max_days = max_days
        self._cache: dict[tuple, tuple[float, LunchEvent | None]] = {}

    def token(self, uid: int) -> str:
        return sign(uid, self.secret)

    def feed(self, token: str, app_url: str = "") -> str:
        """Celý kalendár pre odkaz. Neplatný token -> InvalidCalendarToken; nedostupný lístok -> MenuUnavailable
        (API vráti chybu, takže kalendárová aplikácia si nechá staré udalosti namiesto prázdneho kalendára)."""
        uid = verify(token, self.secret)
        try:
            _, name, prefs = self.preferences.get(uid)
        except ProfileNotFound as e:  # účet medzičasom zmazaný
            raise InvalidCalendarToken("Neplatný odkaz na kalendár.") from e
        user = User(id=uid, email=None, name=name, created_at=datetime.now())
        if self.planner and prefs.auto_plan != "off":
            return render_calendar(self._planned_events(uid, app_url), "Obedy DoTácka")
        prefs_key = json.dumps(prefs.model_dump(), sort_keys=True)
        events = []
        for day in self._upcoming_days():
            event = self._event(user, day, prefs_key, app_url)
            if event:
                events.append(event)
        return render_calendar(events, "Obedy DoTácka")

    def _planned_events(self, uid: int, app_url: str) -> list[LunchEvent]:
        """Režim plánovania: kúpený deň = „Obed kúpený“, schválený = návrh z plánu, ostatné dni nič."""
        approved = self.planner.approved(uid)
        events = []
        for day in self._upcoming_days():
            eligible = dec(self.ledger.day(uid, day)["eligible"])
            if eligible > ZERO:
                events.append(purchased_event(uid, day, eligible, self.lunch_time, app_url))
            elif day in approved:
                events.append(suggestion_event(uid, day, approved[day], self.recommender.menus.get(day), [], "",
                                               self.lunch_time, app_url))
        return events

    def _upcoming_days(self) -> list[str]:
        menu = self.recommender.menus.get(None)
        today = Date.today().isoformat()
        days = sorted({d["date"] for d in menu.get("days", [])} | {menu["date"]})
        return [d for d in days if d >= today][: self.max_days]

    def _event(self, user: User, day: str, prefs_key: str, app_url: str) -> LunchEvent | None:
        eligible = dec(self.ledger.day(user.id, day)["eligible"])
        key = (user.id, day, prefs_key, str(eligible), app_url)
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < CACHE_TTL_S:
            return hit[1]
        if eligible > ZERO:
            event = purchased_event(user.id, day, eligible, self.lunch_time, app_url)
        else:
            event = self._suggestion(user, day, app_url)
        self._cache[key] = (time.time(), event)
        return event

    def _suggestion(self, user: User, day: str, app_url: str) -> LunchEvent | None:
        try:
            result = self.recommender.recommend(user, RecommendInput(day, [], "", "auto"))
        except NoMenu:
            return None  # v ten deň sa nevarí
        options = result["options"]
        if not options:
            return None
        index = result.get("explained_index")
        best = options[index] if index is not None else options[0]
        menu = self.recommender.menus.get(day)
        explanation = result.get("explanation", "") if index is not None else ""
        return suggestion_event(user.id, day, best, menu, result.get("notices", []), explanation,
                                self.lunch_time, app_url)
