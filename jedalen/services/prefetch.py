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
AHEAD_DAYS = 4                  # + dnešok = 5 dní dopredu (prepínanie dní v lístku je potom okamžité)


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
    ahead: int = 0                # koľko ďalších dní dopredu sa pripravilo
    seconds: float = 0.0
    error: str | None = None
    next_run: str | None = None
    last_refresh: str | None = None   # posledná pravidelná obnova predvoleného dňa (každú minútu)
    refresh_error: str | None = None  # None = posledná obnova prešla


class MenuPrefetcher:
    def __init__(self, menus: MenuService, annotator: MenuAnnotator, pairing: PairingScorer,
                 times: tuple[clock, ...] = ()):
        self.menus = menus
        self.annotator = annotator
        self.pairing = pairing
        self.times = times
        self.status = PrefetchStatus()
        self._last_hash: str | None = None  # content_hash posledného obnoveného lístka (raw_hash sa mení vždy)

    def run_once(self, date: str | None = None) -> PrefetchStatus:
        """Načíta lístok a predpočíta AI anotácie + párovanie. Nikdy nevyhodí výnimku."""
        started = time.time()
        status = PrefetchStatus(last_run=_iso(datetime.now()), next_run=self.status.next_run)
        try:
            data = self.menus.get(date)
            items = self._warm(data)
            status.ok, status.date, status.source = True, data["date"], data.get("source")
            status.items = len(items)
            status.unknown_macros = sum(it["ai"].get("status") == "unknown" for it in items)
            if date is None:  # ďalšie zverejnené dni (aby bol lístok pripravený aj na ne)
                status.ahead = self._warm_ahead(data)
            log.info("prefetch: %s (%s) - %d položiek, %d bez makier, +%d dní dopredu, %.1f s", status.date,
                     status.source, status.items, status.unknown_macros, status.ahead, time.time() - started)
        except Exception as e:  # noqa: BLE001 - príprava na pozadí nesmie zhodiť server
            status.ok, status.error = False, str(e)
            log.warning("prefetch failed: %s", e)
        status.seconds = round(time.time() - started, 1)
        status.last_refresh, status.refresh_error = self.status.last_refresh, self.status.refresh_error
        self.status = status
        return status

    def refresh_once(self) -> bool:
        """Znova stiahne predvolený deň (mimo pamäťovej cache). AI beží len pri zmene lístka. Nikdy nevyhodí výnimku.

        Vracia True, ak sa lístok od poslednej obnovy zmenil."""
        try:
            data = self.menus.get(None, fresh=True)
            changed = data.get("source") == "live" and data.get("content_hash") != self._last_hash
            if changed:
                self._warm(data)  # anotácie sú v cache podľa názvu jedla: AI dostane len nové jedlá
                self._last_hash = data.get("content_hash")
            self.status.refresh_error = None if data.get("source") == "live" else data.get("error", "live načítanie zlyhalo")
        except Exception as e:  # noqa: BLE001 - obnova na pozadí nesmie zhodiť server
            changed = False
            self.status.refresh_error = str(e)
            log.warning("menu refresh failed: %s", e)
        self.status.last_refresh = _iso(datetime.now())
        return changed

    async def refresh_forever(self, interval: float) -> None:
        """Každých `interval` sekúnd obnoví predvolený deň. Ukončí sa zrušením úlohy (vypnutie servera)."""
        while True:
            await asyncio.sleep(interval)  # prvé načítanie robí run_forever hneď po štarte
            await asyncio.to_thread(self.refresh_once)

    def _warm(self, menu: dict) -> list[dict]:
        canteens = [c for c in menu["canteens"] if c["items"]]
        items = [it for c in canteens for it in c["items"]]
        self.annotator.enrich(items)
        self.pairing.scores(canteens)
        return items

    def _warm_ahead(self, menu: dict) -> int:
        """Pripraví aj nasledujúce zverejnené dni; zlyhanie jedného dňa nezastaví ostatné."""
        today = datetime.now().date().isoformat()
        ahead = sorted({d["date"] for d in menu.get("days", [])} - {menu["date"]})
        done = 0
        for day in [d for d in ahead if d >= today][:AHEAD_DAYS]:
            try:
                self._warm(self.menus.get(day))
                done += 1
            except Exception as e:  # noqa: BLE001
                log.warning("prefetch %s failed: %s", day, e)
        return done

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
