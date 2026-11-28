"""Plán obedov (automatické plánovanie): jeden návrh na deň a jeho stav. Peniaze v centoch."""
from __future__ import annotations

from psycopg.types.json import Jsonb

from ..connection import Database
from ..money import eur_float, to_cents


class PlanRepository:
    def __init__(self, db: Database):
        self.db = db

    def range(self, uid: int, first: str, last: str) -> dict[str, dict]:
        """{deň: {status, choice, option, total, pay, subsidies}} pre dni [first, last]."""
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT date, status, choice, option_json, total_cents, pay_cents, subsidy_count FROM meal_plan "
                "WHERE user_id=%s AND date BETWEEN %s AND %s ORDER BY date", (uid, first, last)).fetchall()
        return {r["date"].isoformat(): {"status": r["status"], "choice": r["choice"], "option": r["option_json"],
                                        "total": eur_float(r["total_cents"]), "pay": eur_float(r["pay_cents"]),
                                        "subsidies": r["subsidy_count"]} for r in rows}

    def save(self, uid: int, date: str, status: str, choice: int, option: dict) -> None:
        """Uloží (alebo prepíše) plán dňa."""
        with self.db.connect() as con:
            con.execute(
                "INSERT INTO meal_plan (user_id, date, status, choice, option_json, total_cents, pay_cents, "
                "subsidy_count) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (user_id, date) DO UPDATE SET "
                "status=excluded.status, choice=excluded.choice, option_json=excluded.option_json, "
                "total_cents=excluded.total_cents, pay_cents=excluded.pay_cents, "
                "subsidy_count=excluded.subsidy_count, updated_at=now()",
                (uid, date, status, choice, Jsonb(option), to_cents(option["total"]), to_cents(option["pay"]),
                 option.get("subsidies")))

    def set_status(self, uid: int, date: str, status: str) -> bool:
        with self.db.connect() as con:
            return con.execute("UPDATE meal_plan SET status=%s, updated_at=now() WHERE user_id=%s AND date=%s",
                               (status, uid, date)).rowcount > 0

    def approve_proposed(self, uid: int, first: str) -> int:
        """Režim „plne automaticky“: všetky čakajúce návrhy od dňa `first` sa schvália samy."""
        with self.db.connect() as con:
            return con.execute("UPDATE meal_plan SET status='approved', updated_at=now() "
                               "WHERE user_id=%s AND date >= %s AND status='proposed'", (uid, first)).rowcount

    def drop_proposed(self, uid: int, first: str) -> int:
        """Po zmene preferencií: neschválené návrhy zahodíme (vyskladajú sa nanovo), schválené ostanú."""
        with self.db.connect() as con:
            return con.execute("DELETE FROM meal_plan WHERE user_id=%s AND date >= %s AND status='proposed'",
                               (uid, first)).rowcount
