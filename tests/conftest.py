"""Databázové testy bežia proti samostatnej Postgres databáze dotacka_test (vytvorí ju docker-compose)."""
import os

import psycopg
import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://dotacka:dotacka@localhost:5442/dotacka_test")


def _reset_schema(url: str) -> None:
    with psycopg.connect(url, connect_timeout=2, autocommit=True) as con:
        if not con.info.dbname.endswith("_test"):  # poistka: nikdy nemažeme inú než testovaciu databázu
            raise RuntimeError(f"TEST_DATABASE_URL musí ukazovať na *_test databázu, nie {con.info.dbname}")
        con.execute("DROP SCHEMA public CASCADE")
        con.execute("CREATE SCHEMA public")


@pytest.fixture
def pg_url():
    """Čistá testovacia databáza pre každý test; bez bežiaceho Postgres sa test preskočí."""
    try:
        _reset_schema(TEST_DATABASE_URL)
    except psycopg.OperationalError:
        pytest.skip("Postgres nebeží - spusti `docker compose up -d db`")
    return TEST_DATABASE_URL
