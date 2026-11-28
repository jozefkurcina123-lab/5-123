"""Zdroj lístka: live z webu, s pamäťovou cache a fallbackom na uloženú kópiu (non-ideal B)."""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Protocol

import httpx

from .parser import StructureChanged, parse_menu

log = logging.getLogger(__name__)
MEMORY_TTL_S = 60  # predvolený deň obnovuje MenuPrefetcher.refresh_forever každú minútu


class MenuUnavailable(Exception):
    """Live lístok sa nedá načítať a uloženú kópiu pre daný deň nemáme."""


class MenuFileCache:
    """Posledná úspešná kópia lístka pre každý deň (+ kľúč "latest" pre predvolený deň)."""

    def __init__(self, path: Path):
        self.path = path

    def read(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}

    def get(self, key: str) -> dict | None:
        return self.read().get(key)

    def save(self, requested_date: str | None, data: dict) -> None:
        cache = self.read()
        cache[data["date"]] = data
        if requested_date is None:
            cache["latest"] = data
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_text(json.dumps(cache, ensure_ascii=False))


class MenuRecorder(Protocol):
    """Trvalý záznam lístka (implementuje `database.MenuStore`). Menu služba od databázy nezávisí."""

    def record_snapshot(self, date: str | None, scraped_at: str, status: str,
                        raw_hash: str | None = None, error: str | None = None) -> int: ...
    def last_live_hash(self, date: str) -> str | None: ...
    def save_dishes(self, menu: dict, snapshot_id: int | None) -> int: ...


class MenuService:
    def __init__(self, base_url: str, file_cache: MenuFileCache, store: MenuRecorder | None = None):
        self.base_url = base_url
        self.file_cache = file_cache
        self.store = store
        self.offline = False  # demo: simulovaný výpadok webu jedálne
        self._memory: dict[str, tuple[float, dict]] = {}

    def get(self, date: str | None = None, fresh: bool = False) -> dict:
        """Lístok pre deň (None = predvolený deň webu). Vracia kópiu, ktorú volajúci smie upravovať.

        fresh=True preskočí pamäťovú cache (pravidelná obnova); výpadok webu má rovnaký fallback ako vždy."""
        return copy.deepcopy(self._load(date, fresh))

    def _load(self, date: str | None, fresh: bool = False) -> dict:
        key = date or "today"
        hit = self._memory.get(key)
        if hit and not fresh and time.time() - hit[0] < MEMORY_TTL_S and not self.offline:
            return hit[1]
        try:
            data = self._fetch_live(date)
        except (httpx.HTTPError, StructureChanged) as e:
            return self._fallback(date, e)
        self.file_cache.save(date, data)
        self._record_live(data)
        self._memory[key] = self._memory[data["date"]] = (time.time(), data)
        return data

    def _fetch_live(self, date: str | None) -> dict:
        if self.offline:
            raise httpx.ConnectError("simulovaný výpadok (demo)")
        url = f"{self.base_url}/jedalny-listok" + (f"/{date}" if date else "")
        r = httpx.get(url, timeout=8, follow_redirects=True)
        r.raise_for_status()
        raw_hash = hashlib.sha256(r.content).hexdigest()
        try:
            menu = parse_menu(r.text, date)
        except StructureChanged as e:
            e.raw_hash = raw_hash  # zapíše sa do menu_snapshot
            raise
        return {**menu, "source": "live", "scraped_at": _now(), "raw_hash": raw_hash, "content_hash": content_hash(menu)}

    def _fallback(self, date: str | None, error: Exception) -> dict:
        cached = self.file_cache.get(date or "latest")
        status = "changed" if isinstance(error, StructureChanged) else ("cache" if cached else "failed")
        self._record(lambda s: s.record_snapshot((cached or {}).get("date", date), _now(), status,
                                                 getattr(error, "raw_hash", None), str(error)))
        if not cached:
            raise MenuUnavailable(f"Nepodarilo sa načítať jedálny lístok ({error}) "
                                  f"a uloženú kópiu pre tento deň nemám.") from error
        log.warning("live scrape failed, using cache from %s: %s", cached["scraped_at"], error)
        return {**cached, "source": "cache", "error": str(error)}

    def _record_live(self, data: dict) -> None:
        """Snapshot + položky do databázy; ak sa HTML od posledného live načítania nezmenilo, položky nepíšeme."""
        def write(store: MenuRecorder) -> None:
            unchanged = store.last_live_hash(data["date"]) == data["raw_hash"]
            sid = store.record_snapshot(data["date"], data["scraped_at"], "live", data["raw_hash"])
            if not unchanged:
                store.save_dishes(data, sid)
        self._record(write)

    def _record(self, action) -> None:
        """Chyba databázy nesmie zhodiť lístok (non-ideal: aplikácia beží ďalej aj bez záznamu)."""
        if self.store is None:
            return
        try:
            action(self.store)
        except Exception as e:  # noqa: BLE001
            log.warning("menu record to database failed: %s", e)


def content_hash(menu: dict) -> str:
    """Hash samotnej ponuky (deň, jedálne, jedlá, ceny, alergény, otváracie hodiny).

    raw_hash celého HTML sa mení pri každom stiahnutí (web vkladá do jedál token s časom platnosti),
    preto zmenu ponuky (obnova každú minútu) porovnávame podľa tohto hashu."""
    payload = json.dumps({"date": menu.get("date"), "canteens": menu.get("canteens", [])},
                         ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")
