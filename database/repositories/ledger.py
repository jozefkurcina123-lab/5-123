"""Evidencia denných nákupov naprieč prevádzkami (ledger) a simulované objednávky (basket).

V databáze sú celé centy, súčty robí SQL nad INTEGER (presne). Navonok vraciame € ako float pre JSON
a dátumy ako text 'YYYY-MM-DD', aby sa API nezmenilo.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date as Date

from psycopg.types.json import Jsonb

from jedalen.subsidy import monthly_limit, subsidy_band

from ..connection import Database
from ..money import eur_float, from_cents, to_cents


def _month_range(month: str) -> tuple[Date, Date]:
    """'YYYY-MM' -> [prvý deň mesiaca, prvý deň ďalšieho mesiaca)."""
    year, mon = int(month[:4]), int(month[5:7])
    return Date(year, mon, 1), Date(year + mon // 12, mon % 12 + 1, 1)


def _day(rows: list[dict]) -> dict:
    """Riadky ledgera jedného dňa -> položky, dotovateľný a celkový súčet (€ ako float, súčty v centoch)."""
    entries = [{"id": r["id"], "amount": eur_float(r["amount_cents"]), "canteen": r["canteen"],
                "is_eligible": int(r["is_eligible"]), "note": r["note"], "source": r["source"]} for r in rows]
    eligible = sum(r["amount_cents"] for r in rows if r["is_eligible"])
    total = sum(r["amount_cents"] for r in rows)
    return {"entries": entries, "eligible": eur_float(eligible), "total": eur_float(total)}


class LedgerRepository:
    def __init__(self, db: Database):
        self.db = db

    def day(self, uid: int, date: str) -> dict:
        """Nákupy v daný deň (všetky prevádzky): položky, dotovateľný súčet a celkový súčet."""
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT id, amount_cents, canteen, is_eligible, note, source FROM ledger "
                "WHERE user_id=%s AND date=%s ORDER BY id", (uid, date)).fetchall()
        return _day(rows)

    def days(self, uid: int, first: str, last: str) -> dict[str, dict]:
        """Ako `day`, ale pre dni [first, last] jedným dotazom: {deň: {...}}; dni bez nákupu chýbajú."""
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT id, date, amount_cents, canteen, is_eligible, note, source FROM ledger "
                "WHERE user_id=%s AND date BETWEEN %s AND %s ORDER BY date, id", (uid, first, last)).fetchall()
        by_day = defaultdict(list)
        for r in rows:
            by_day[r["date"].isoformat()].append(r)
        return {day: _day(day_rows) for day, day_rows in by_day.items()}

    def month(self, uid: int, month: str, exclude_date: str | None = None) -> dict:
        """Získané dotácie v mesiaci 'YYYY-MM' podľa denných súčtov a mesačný limit."""
        first, after = _month_range(month)
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT date, SUM(amount_cents) FILTER (WHERE is_eligible) AS elig, SUM(amount_cents) AS tot "
                "FROM ledger WHERE user_id=%s AND date >= %s AND date < %s GROUP BY date ORDER BY date",
                (uid, first, after)).fetchall()
        days = {}
        for r in rows:
            day = r["date"].isoformat()
            if day == exclude_date:
                continue
            elig = int(r["elig"] or 0)
            band = subsidy_band(from_cents(elig))
            # v diere tabuľky rátame len isté nižšie pásmo (a označíme to)
            days[day] = {"eligible": eur_float(elig), "total": eur_float(int(r["tot"])),
                         "subsidies": band.safe_count, "gap": band.status == "gap"}
        return {"days": days, "earned": sum(d["subsidies"] for d in days.values()), "limit": monthly_limit(month)}

    def add_manual(self, uid: int, date: str, amount, canteen: str, eligible: bool, note: str) -> None:
        """Nákup mimo lístka (napr. káva v bufete)."""
        with self.db.connect() as con:
            con.execute("INSERT INTO ledger(user_id,date,amount_cents,canteen,is_eligible,note,source) "
                        "VALUES (%s,%s,%s,%s,%s,%s,'manual')",
                        (uid, date, to_cents(amount), canteen, bool(eligible), note))

    def add_purchase(self, uid: int, date: str, lines: list[dict], total,
                     subsidies: int | None, subsidy_value) -> int:
        """Simulovaná objednávka z košíka: basket + ledger po prevádzkach (dotovateľné a nedotovateľné zvlášť)."""
        per_outlet: dict[tuple[str, bool], int] = defaultdict(int)
        for line in lines:
            per_outlet[(line["canteen"], bool(line["eligible"]))] += to_cents(line["line_total"])
        with self.db.connect() as con:
            basket_id = con.execute(
                "INSERT INTO basket(user_id,date,items_json,total_cents,subsidy_count,subsidy_value_cents,status) "
                "VALUES (%s,%s,%s,%s,%s,%s,'simulated') RETURNING id",
                (uid, date, Jsonb(lines), to_cents(total), subsidies, to_cents(subsidy_value))).fetchone()["id"]
            for (canteen, eligible), amount in per_outlet.items():
                con.execute("INSERT INTO ledger(user_id,date,amount_cents,canteen,is_eligible,note,source,basket_id) "
                            "VALUES (%s,%s,%s,%s,%s,'nákup z košíka','basket',%s)",
                            (uid, date, amount, canteen, eligible, basket_id))
        return basket_id

    def update_manual(self, uid: int, entry_id: int, date: str, amount, canteen: str,
                      eligible: bool, note: str) -> bool:
        """Opraví vlastný ručne zadaný nákup (napr. preklep v sume); seed a košík sa neupravujú."""
        with self.db.connect() as con:
            return con.execute(
                "UPDATE ledger SET date=%s, amount_cents=%s, canteen=%s, is_eligible=%s, note=%s "
                "WHERE id=%s AND user_id=%s AND source='manual'",
                (date, to_cents(amount), canteen, bool(eligible), note, entry_id, uid)).rowcount > 0

    def eaten(self, uid: int, first: str, last: str) -> list[dict]:
        """Jedlá z potvrdených nákupov (košíkov) v dňoch [first, last] - pre sledovanie kcal a bielkovín.

        Košík, ktorého nákupy používateľ z evidencie zmazal, sa nepočíta (ledger -> basket nemá kaskádu)."""
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT b.date, b.items_json FROM basket b WHERE b.user_id=%s AND b.date BETWEEN %s AND %s "
                "AND EXISTS (SELECT 1 FROM ledger l WHERE l.basket_id = b.id) ORDER BY b.date, b.id",
                (uid, first, last)).fetchall()
        return [{"date": r["date"].isoformat(), "name": line["name"], "qty": int(line.get("qty", 1))}
                for r in rows for line in r["items_json"]]

    def delete(self, entry_id: int) -> None:
        """Zmaže ručný alebo potvrdený nákup; seed dáta ostávajú."""
        with self.db.connect() as con:
            con.execute("DELETE FROM ledger WHERE id=%s AND source <> 'seed'", (entry_id,))

    def delete_for_user(self, uid: int, entry_id: int) -> bool:
        """Zmaže ručný alebo potvrdený nákup patriaci danému používateľovi."""
        with self.db.connect() as con:
            return con.execute("DELETE FROM ledger WHERE id=%s AND user_id=%s AND source <> 'seed'",
                               (entry_id, uid)).rowcount > 0
