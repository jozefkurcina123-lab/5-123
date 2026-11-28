"""Pripojenie k PostgreSQL: pool spojení, schéma zo schema.sql, verzia schémy a seed pri prvom štarte."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

log = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 8  # 1-2 = pôvodná SQLite schéma, 3 = PostgreSQL, 4 = účty a relácie, 5 = avatar_url,
                    # 6 = preferences.preferred_canteens, 7 = preferences.auto_plan + meal_plan,
                    # 8 = plánovanie obedov odstránené (bez auto_plan a meal_plan)
# bezpečné migrácie bez straty dát: verzia -> SQL, ktoré ju posunie o 1 vyššie
MIGRATIONS = {
    5: "ALTER TABLE preferences ADD COLUMN IF NOT EXISTS preferred_canteens JSONB NOT NULL DEFAULT '[]'",
    # tabuľku meal_plan vytvorí schema.sql (CREATE TABLE IF NOT EXISTS), tu stačí nový stĺpec
    6: "ALTER TABLE preferences ADD COLUMN IF NOT EXISTS auto_plan TEXT NOT NULL DEFAULT 'off' "
       "CHECK (auto_plan IN ('off', 'review', 'auto'))",
    # plánovanie obedov (a kalendár) sme z appky odstránili: stĺpec aj tabuľku zahodíme
    7: "ALTER TABLE preferences DROP COLUMN IF EXISTS auto_plan; DROP TABLE IF EXISTS meal_plan",
}
INIT_LOCK_ID = 727_001  # pg_advisory_xact_lock: dva procesy naraz neinicializujú/neseedujú dvakrát

Seeder = Callable[[psycopg.Connection], None]


class DatabaseUnavailable(Exception):
    """Databáza nebeží alebo sa k nej nedá pripojiť (API vráti 503)."""


class SchemaMismatch(Exception):
    """V databáze je iná verzia schémy. Automaticky ju nemažeme - na serveri môžu byť skutočné dáta."""


class Database:
    """PostgreSQL s lenivou inicializáciou. `seeder` naplní prázdnu databázu demo dátami."""

    def __init__(self, url: str, seeder: Seeder | None = None, pool_size: int = 5, timeout_s: float = 5):
        self.url = url
        self.seeder = seeder
        # check_connection: po reštarte databázy pool zahodí mŕtve spojenia namiesto vrátenia chyby
        self._pool = ConnectionPool(url, min_size=1, max_size=pool_size, timeout=timeout_s, open=False,
                                    check=ConnectionPool.check_connection,
                                    kwargs={"row_factory": dict_row, "connect_timeout": int(timeout_s)})
        self._initialized = False
        self._lock = threading.Lock()

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection]:
        """Spojenie z poolu: commit na konci bloku, rollback pri výnimke."""
        self._ensure_ready()
        try:
            with self._pool.connection() as con:
                yield con
        except (psycopg.OperationalError, PoolTimeout) as e:
            raise DatabaseUnavailable(f"Databáza je nedostupná ({e.__class__.__name__}).") from e

    def close(self) -> None:
        self._pool.close()

    def ping(self) -> bool:
        try:
            with self.connect() as con:
                con.execute("SELECT 1")
            return True
        except (psycopg.Error, DatabaseUnavailable):
            return False

    def _ensure_ready(self) -> None:
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            try:
                self._pool.open(wait=False)
                with self._pool.connection() as con, con.transaction():
                    self._initialize(con)
            except (psycopg.OperationalError, PoolTimeout) as e:
                raise DatabaseUnavailable(f"Databáza je nedostupná ({e.__class__.__name__}).") from e
            self._initialized = True

    def _initialize(self, con: psycopg.Connection) -> None:
        con.execute("SELECT pg_advisory_xact_lock(%s)", (INIT_LOCK_ID,))
        # verziu overíme PRED spustením schema.sql: nová schéma nad starými tabuľkami by padla
        # na chýbajúcom stĺpci (napr. index na "user".email) a namiesto jasnej správy by bola HTTP 500
        found = self._stored_version(con)
        while found in MIGRATIONS:
            con.execute(MIGRATIONS[found])
            found += 1
            con.execute("UPDATE schema_meta SET version = %s", (found,))
            log.info("database schema migrated to v%s", found)
        if found is not None and found != SCHEMA_VERSION:
            raise SchemaMismatch(
                f"Databáza má schému v{found or '?'}, aplikácia potrebuje v{SCHEMA_VERSION}. "
                "Ak sú v nej iba demo dáta: `docker compose down -v` a znova `docker compose up`.")
        con.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        if found is None:
            con.execute("INSERT INTO schema_meta(version) VALUES (%s)", (SCHEMA_VERSION,))
            log.info("database schema v%s created", SCHEMA_VERSION)
        if self.seeder:
            self.seeder(con)

    @staticmethod
    def _stored_version(con: psycopg.Connection) -> int | None:
        """Verzia schémy v databáze: None = prázdna databáza, 0 = tabuľky bez schema_meta (neznáma stará schéma)."""
        if con.execute("SELECT to_regclass('public.schema_meta') AS t").fetchone()["t"] is None:
            has_tables = con.execute("SELECT 1 FROM pg_tables WHERE schemaname = 'public' LIMIT 1").fetchone()
            return 0 if has_tables else None
        row = con.execute("SELECT version FROM schema_meta").fetchone()
        return row["version"] if row else None
