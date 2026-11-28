"""Ranná príprava lístka na pozadí: študent otvorí aplikáciu a všetko je už pripravené.

Pri štarte servera a v nastavené časy pracovných dní (predvolene 06:30 a 10:00) načíta lístok,
spustí AI anotáciu a párovanie príloh. Výsledky sa cachujú podľa názvu jedla, takže prvé
otvorenie dňa už nečaká na AI a AI beží raz denne pre všetkých, nie pri každej návšteve.

Zlyhanie (web jedálne dole, AI nedostupná) nikdy nezhodí server: zapíše sa do stavu a do logu
a ďalší pokus príde v ďalší naplánovaný čas. Pri výpadku webu MenuService sám použije cache (non-ideal B).
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from datetime import time as clock

from ..ai.annotator import MenuAnnotator
from ..ai.pairing import PairingScorer
from ..menu.service import MenuService

log = logging.getLogger(__name__)

WORKDAYS = frozenset(range(5))  # pondelok-piatok (jedálne cez víkend nevaria)


def parse_times(spec: str) -> tuple[clock, ...]:
    """"06:30,10:00" -> (06:30, 10:00). Prázdne / "off" = plánovanie vypnuté. Zlé položky preskočí."""
    if spec.strip().lower() in ("", "off", "none", "0"):
        return ()
    out = set()
    for part in spec.split(","):
        try:
            hours, minutes = part.strip().split(":")
            out.add(clock(int(hours), int(minutes)))
        except ValueError:
            log.warning("PREFETCH_TIMES: ignorujem neplatný čas %r (očakávam HH:MM)", part)
    return tuple(sorted(out))


def next_run(now: datetime, times: tuple[clock, ...], days: frozenset[int] = WORKDAYS) -> datetime | None:
    """Najbližší naplánovaný čas prísne po `now` (iba v dňoch `days`); None ak nie je čo plánovať."""
    if not times or not days:
        return None
    for offset in range(8):
        day = now.date() + timedelta(days=offset)
        if day.weekday() not in days:
            continue
        for t in times:
            candidate = datetime.combine(day, t)
            if candidate > now:
                return candidate
    return None


@dataclass
class PrefetchStatus:
    last_run: str | None = None   # kedy príprava naposledy bežala
    ok: bool | None = None        # None = ešte nebežala
    date: str | None = None       # deň lístka, ktorý sa pripravil
    source: str | None = None     # "live" alebo "cache" (Measured z webu / uložená kópia)
    items: int = 0
    unknown_macros: int = 0       # položky, ktorým AI nedala odhad (non-ideal C)
    seconds: float = 0.0
    error: str | None = None
    next_run: str | None = None


class MenuPrefetcher:
    def __init__(self, menus: MenuService, annotator: MenuAnnotator, pairing: PairingScorer,
                 times: tuple[clock, ...] = ()):
        self.menus = menus
        self.annotator = annotator
        self.pairing = pairing
        self.times = times
        self.status = PrefetchStatus()

    def run_once(self, date: str | None = None) -> PrefetchStatus:
        """Načíta lístok a predpočíta AI anotácie + párovanie. Nikdy nevyhodí výnimku."""
        started = time.time()
        status = PrefetchStatus(last_run=_iso(datetime.now()), next_run=self.status.next_run)
        try:
            data = self.menus.get(date)
            canteens = [c for c in data["canteens"] if c["items"]]
            items = [it for c in canteens for it in c["items"]]
            self.annotator.enrich(items)
            self.pairing.scores(canteens)
            status.ok, status.date, status.source = True, data["date"], data.get("source")
            status.items = len(items)
            status.unknown_macros = sum(it["ai"].get("status") == "unknown" for it in items)
            log.info("prefetch: %s (%s) - %d položiek, %d bez makier, %.1f s", status.date, status.source,
                     status.items, status.unknown_macros, time.time() - started)
        except Exception as e:  # noqa: BLE001 - príprava na pozadí nesmie zhodiť server
            status.ok, status.error = False, str(e)
            log.warning("prefetch failed: %s", e)
        status.seconds = round(time.time() - started, 1)
        self.status = status
        return status

    async def run_forever(self) -> None:
        """Hneď po štarte jedna príprava, potom podľa rozvrhu. Ukončí sa zrušením úlohy (vypnutie servera)."""
        while True:
            when = next_run(datetime.now(), self.times)
            self.status.next_run = _iso(when) if when else None
            await asyncio.to_thread(self.run_once)
            when = next_run(datetime.now(), self.times)
            self.status.next_run = _iso(when) if when else None
            if when is None:
                return
            await asyncio.sleep(max(1.0, (when - datetime.now()).total_seconds()))

    def snapshot(self) -> dict:
        return asdict(self.status)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S")
