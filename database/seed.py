"""Demo dáta: dva profily a história nákupov pre mesačný report (označené source='seed')."""
from __future__ import annotations

import time

import psycopg

from jedalen.profiles import Prefs
from jedalen.subsidy import workdays

from .money import to_cents
from .repositories.profiles import write_prefs

SEED_PROFILES = [
    ("Študent A", Prefs(diet="vegetarian", min_protein_g=35, max_budget=6.0, skip_types=["polievky"],
                        one_meal_only=True)),
    ("Študent B", Prefs()),
]

# denné dotovateľné útraty (€, ako text kvôli presnosti) v pracovné dni pred dneškom, cyklicky
SEED_SPENDING = {
    "Študent A": ["4.40", "0", "3.90", "4.75", "0", "0", "4.20", "0", "4.10", "5.20",
                  "0", "0", "8.60", "0", "0", "4.30", "0", "3.80", "0", "0"],
    "Študent B": ["5.20", "8.90", "4.80", "0", "4.60", "9.10", "5.50", "4.15", "0", "8.40",
                  "4.40", "0", "5.00", "9.30", "4.70", "0", "4.25", "8.80", "4.90", "0"],
}
SEED_CANTEENS = ["Jedáleň Jedlíkova 7", "Bistro Urbánkova 2", "Bistro ZP, Němcovej 9", "Jedáleň Němcovej 1"]


def seed_demo_data(con: psycopg.Connection) -> None:
    """Idempotentné: profily iba do prázdnej DB, históriu iba ak ešte nie je."""
    if not con.execute('SELECT 1 FROM "user"').fetchone():
        for name, prefs in SEED_PROFILES:
            uid = con.execute('INSERT INTO "user"(name) VALUES (%s) RETURNING id', (name,)).fetchone()["id"]
            write_prefs(con, uid, prefs)
    if not con.execute("SELECT 1 FROM ledger WHERE source='seed'").fetchone():
        _seed_history(con)


def _seed_history(con: psycopg.Connection) -> None:
    today = time.strftime("%Y-%m-%d")
    past_days = [d for d in workdays(int(today[:4]), int(today[5:7])) if d < today]
    for user in con.execute('SELECT id, name FROM "user" ORDER BY id').fetchall():
        pattern = SEED_SPENDING.get(user["name"])
        if not pattern:
            continue
        for i, day in enumerate(past_days):
            amount = to_cents(pattern[i % len(pattern)])
            if amount:
                con.execute("INSERT INTO ledger(user_id,date,amount_cents,canteen,is_eligible,note,source) "
                            "VALUES (%s,%s,%s,%s,true,'seed','seed')", (user["id"], day, amount, SEED_CANTEENS[i % 4]))
