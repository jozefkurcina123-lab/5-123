"""Záznam lístka do PostgreSQL (tabuľky menu_snapshot + dish).

JSON cache (`menu_cache.json`, `annotations_cache_v2.json`) ostávajú rýchlym zdrojom pre beh aplikácie;
sem zapisujeme trvalý záznam podľa dátového modelu spec kap. 10: každé načítanie lístka (aj zlyhané)
a každú položku po dňoch a prevádzkach s jej AI anotáciou.
"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime

from psycopg.types.json import Jsonb

from ..connection import Database
from ..money import to_cents

SNAPSHOT_STATUSES = ("live", "cache", "changed", "failed")


def _flag(value) -> bool | None:
    return None if value is None else bool(value)


def _plain(row: dict) -> dict:
    """Dátumy ako ISO text, nech výstup vyzerá rovnako ako v JSON API."""
    return {k: v.isoformat() if isinstance(v, (Date, datetime)) else v for k, v in row.items()}


class MenuStore:
    def __init__(self, db: Database):
        self.db = db

    def record_snapshot(self, date: str | None, scraped_at: str, status: str,
                        raw_hash: str | None = None, error: str | None = None) -> int:
        if status not in SNAPSHOT_STATUSES:
            raise ValueError(f"neznámy stav snapshotu: {status}")
        when = datetime.fromisoformat(scraped_at).astimezone()  # naivný čas aplikácie = lokálny čas
        with self.db.connect() as con:
            return con.execute(
                "INSERT INTO menu_snapshot(date, scraped_at, raw_hash, status, error) "
                "VALUES (%s,%s,%s,%s,%s) RETURNING id",
                (date, when, raw_hash, status, error)).fetchone()["id"]

    def last_live_hash(self, date: str) -> str | None:
        with self.db.connect() as con:
            row = con.execute("SELECT raw_hash FROM menu_snapshot WHERE date=%s AND status='live' "
                              "ORDER BY id DESC LIMIT 1", (date,)).fetchone()
        return row["raw_hash"] if row else None

    def save_dishes(self, menu: dict, snapshot_id: int | None) -> int:
        """Upsert všetkých položiek lístka (kľúč: deň + prevádzka + názov). AI stĺpce nemení."""
        rows = [(menu["date"], canteen["name"], it["name"], it.get("category"), it.get("role"),
                 to_cents(it.get("price")), Jsonb(it.get("allergens", [])), snapshot_id)
                for canteen in menu.get("canteens", []) for it in canteen.get("items", [])]
        with self.db.connect() as con, con.cursor() as cur:
            cur.executemany(
                "INSERT INTO dish(date, canteen, name, category, role, price_cents, allergens, snapshot_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (date, canteen, name) DO UPDATE SET "
                "category=excluded.category, role=excluded.role, price_cents=excluded.price_cents, "
                "allergens=excluded.allergens, snapshot_id=excluded.snapshot_id", rows)
        return len(rows)

    def apply_annotations(self, annotations: dict[str, dict]) -> None:
        """AI anotácie podľa názvu jedla (rovnako ako JSON cache) do všetkých zodpovedajúcich riadkov dish."""
        rows = [(a.get("type"), _flag(a.get("is_vegetarian")), _flag(a.get("is_vegan")), a.get("protein_g"),
                 a.get("kcal"), _flag(a.get("is_subsidy_eligible")), _flag(a.get("needs_side")),
                 a.get("confidence"), a.get("status"), name)
                for name, a in annotations.items()]
        with self.db.connect() as con, con.cursor() as cur:
            cur.executemany(
                "UPDATE dish SET type=%s, is_vegetarian=%s, is_vegan=%s, protein_g=%s, kcal=%s, is_eligible=%s, "
                "needs_side=%s, confidence=%s, ai_status=%s WHERE name=%s", rows)

    def dishes(self, date: str) -> list[dict]:
        with self.db.connect() as con:
            return [_plain(r) for r in con.execute(
                "SELECT * FROM dish WHERE date=%s ORDER BY canteen, id", (date,)).fetchall()]

    def snapshots(self, limit: int = 20) -> list[dict]:
        with self.db.connect() as con:
            return [_plain(r) for r in con.execute(
                "SELECT * FROM menu_snapshot ORDER BY id DESC LIMIT %s", (limit,)).fetchall()]
