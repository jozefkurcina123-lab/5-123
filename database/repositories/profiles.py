"""Profily a ich preferencie (tabuľky "user" + preferences). Namiesto registrácie a hesiel prepínač profilov."""
from __future__ import annotations

import psycopg
from psycopg.types.json import Jsonb

from jedalen.profiles import Prefs, ProfileNotFound

from ..connection import Database
from ..money import eur_float, to_cents


def write_prefs(con: psycopg.Connection, uid: int, prefs: Prefs) -> None:
    con.execute(
        "INSERT INTO preferences (user_id, diet, dislikes, min_protein_g, max_budget_cents, skip_types, "
        "one_meal_only, allergens, kcal_target, preferred_canteens, auto_plan) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (user_id) DO UPDATE SET diet=excluded.diet, dislikes=excluded.dislikes, "
        "min_protein_g=excluded.min_protein_g, max_budget_cents=excluded.max_budget_cents, "
        "skip_types=excluded.skip_types, one_meal_only=excluded.one_meal_only, allergens=excluded.allergens, "
        "kcal_target=excluded.kcal_target, preferred_canteens=excluded.preferred_canteens, "
        "auto_plan=excluded.auto_plan",
        (uid, prefs.diet, prefs.dislikes, prefs.min_protein_g, to_cents(prefs.max_budget),
         Jsonb(prefs.skip_types), prefs.one_meal_only, Jsonb(prefs.allergens), prefs.kcal_target,
         Jsonb(prefs.preferred_canteens), prefs.auto_plan))


def _read_prefs(row: dict) -> Prefs:
    return Prefs(diet=row["diet"], dislikes=row["dislikes"] or "", min_protein_g=row["min_protein_g"] or 0,
                 max_budget=eur_float(row["max_budget_cents"]), skip_types=row["skip_types"] or [],
                 one_meal_only=row["one_meal_only"], allergens=row["allergens"] or [],
                 kcal_target=row["kcal_target"] or 0, preferred_canteens=row["preferred_canteens"] or [],
                 auto_plan=row.get("auto_plan") or "off")


class ProfileRepository:
    def __init__(self, db: Database):
        self.db = db

    def resolve_id(self, profile_id: int | None) -> int:
        """Bez zadaného profilu použijeme prvý (predvolený)."""
        if profile_id:
            return profile_id
        with self.db.connect() as con:
            return con.execute('SELECT min(id) AS id FROM "user"').fetchone()["id"]

    def list(self) -> list[dict]:
        with self.db.connect() as con:
            users = con.execute('SELECT id, name FROM "user" ORDER BY id').fetchall()
            return [{"id": u["id"], "name": u["name"], "prefs": self._prefs(con, u["id"]).model_dump()}
                    for u in users]

    def get(self, profile_id: int | None) -> tuple[int, str, Prefs]:
        uid = self.resolve_id(profile_id)
        with self.db.connect() as con:
            user = con.execute('SELECT name FROM "user" WHERE id=%s', (uid,)).fetchone()
            if not user:
                raise ProfileNotFound("Profil neexistuje.")
            return uid, user["name"], self._prefs(con, uid)

    def save_prefs(self, uid: int, prefs: Prefs) -> Prefs:
        with self.db.connect() as con:
            self._prefs(con, uid)  # overí, že profil existuje
            write_prefs(con, uid, prefs)
        return prefs

    @staticmethod
    def _prefs(con: psycopg.Connection, uid: int) -> Prefs:
        row = con.execute("SELECT * FROM preferences WHERE user_id=%s", (uid,)).fetchone()
        if not row:
            raise ProfileNotFound("Profil neexistuje.")
        return _read_prefs(row)
