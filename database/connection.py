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
SCHEMA_VERSION = 4  # 1-2 = pôvodná SQLite schéma, 3 = PostgreSQL, 4 = účty a relácie (email, password_hash, user_session)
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
        con.execute(SCHEMA_PATH.read_text())
        row = con.execute("SELECT version FROM schema_meta").fetchone()
        if row is None:
            con.execute("INSERT INTO schema_meta(version) VALUES (%s)", (SCHEMA_VERSION,))
            log.info("database schema v%s created", SCHEMA_VERSION)
        elif row["version"] != SCHEMA_VERSION:
            raise SchemaMismatch(
                f"Databáza má schému v{row['version']}, aplikácia potrebuje v{SCHEMA_VERSION}. "
                "Ak sú v nej iba demo dáta: `docker compose down -v` a znova `docker compose up`.")
        if self.seeder:
            self.seeder(con)
