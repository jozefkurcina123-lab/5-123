"""Používateľské účty a prihlasovacie relácie nad tabuľkami "user" a user_session."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from psycopg import errors

from ..connection import Database


class EmailTaken(Exception):
    pass


@dataclass(frozen=True)
class User:
    id: int
    email: str | None
    name: str
    created_at: datetime
    avatar_url: str | None = None

    def public(self) -> dict:
        return {"id": self.id, "email": self.email, "name": self.name,
                "avatar_url": self.avatar_url, "created_at": self.created_at.isoformat()}


_COLUMNS = "id, email, name, avatar_url, created_at"


def _user(row: dict) -> User:
    return User(row["id"], row["email"], row["name"], row["created_at"], row.get("avatar_url"))


class UserRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(self, email: str, name: str, password_hash: str) -> User:
        """Nový účet s predvolenými preferenciami. EmailTaken, ak e-mail už existuje."""
        try:
            with self.db.connect() as con:
                row = con.execute(f'INSERT INTO "user" (email, name, password_hash) '
                                  f'VALUES (%s, %s, %s) RETURNING {_COLUMNS}',
                                  (email, name, password_hash)).fetchone()
                con.execute("INSERT INTO preferences (user_id) VALUES (%s)", (row["id"],))
        except errors.UniqueViolation as e:
            raise EmailTaken(email) from e
        return _user(row)

    def by_email(self, email: str) -> tuple[User, str | None] | None:
        """Účet a hash hesla podľa e-mailu (bez ohľadu na veľkosť písmen)."""
        with self.db.connect() as con:
            row = con.execute(f'SELECT {_COLUMNS}, password_hash FROM "user" WHERE lower(email) = lower(%s)',
                              (email,)).fetchone()
        return (_user(row), row["password_hash"]) if row else None

    def password_hash(self, user_id: int) -> str | None:
        with self.db.connect() as con:
            row = con.execute('SELECT password_hash FROM "user" WHERE id = %s', (user_id,)).fetchone()
        return row["password_hash"] if row else None

    def rename(self, user_id: int, name: str) -> User:
        with self.db.connect() as con:
            row = con.execute(f'UPDATE "user" SET name = %s WHERE id = %s RETURNING {_COLUMNS}',
                              (name, user_id)).fetchone()
        return _user(row)

    def update_email(self, user_id: int, email: str) -> User:
        try:
            with self.db.connect() as con:
                row = con.execute(f'UPDATE "user" SET email = %s WHERE id = %s RETURNING {_COLUMNS}',
                                  (email, user_id)).fetchone()
        except errors.UniqueViolation as e:
            raise EmailTaken(email) from e
        return _user(row)

    def update_password(self, user_id: int, password_hash: str) -> None:
        with self.db.connect() as con:
            con.execute('UPDATE "user" SET password_hash = %s WHERE id = %s', (password_hash, user_id))

    def update_avatar(self, user_id: int, avatar_url: str | None) -> User:
        with self.db.connect() as con:
            row = con.execute(f'UPDATE "user" SET avatar_url = %s WHERE id = %s RETURNING {_COLUMNS}',
                              (avatar_url, user_id)).fetchone()
        return _user(row)


class SessionRepository:
    """Relácie: v databáze je iba SHA-256 tokenu, takže únik databázy neprezradí platné cookies."""

    def __init__(self, db: Database):
        self.db = db

    def create(self, user_id: int, token_hash: str, expires_at: datetime) -> None:
        with self.db.connect() as con:
            con.execute("INSERT INTO user_session (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
                        (token_hash, user_id, expires_at))

    def user_for(self, token_hash: str) -> User | None:
        with self.db.connect() as con:
            row = con.execute('SELECT u.id, u.email, u.name, u.avatar_url, u.created_at FROM user_session s '
                              'JOIN "user" u ON u.id = s.user_id '
                              'WHERE s.token_hash = %s AND s.expires_at > now()', (token_hash,)).fetchone()
        return _user(row) if row else None

    def delete(self, token_hash: str) -> None:
        with self.db.connect() as con:
            con.execute("DELETE FROM user_session WHERE token_hash = %s", (token_hash,))

    def delete_expired(self) -> int:
        with self.db.connect() as con:
            return con.execute("DELETE FROM user_session WHERE expires_at <= now()").rowcount
