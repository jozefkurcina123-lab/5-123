"""Registrácia, prihlásenie, demo prihlásenie a overenie relácie."""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta

from database import EmailTaken, SessionRepository, User, UserRepository
from .passwords import DUMMY_HASH, MAX_PASSWORD_BYTES, hash_password, verify_password
from .throttle import LoginThrottle

MIN_PASSWORD_LENGTH = 8
MAX_NAME_LENGTH = 60
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    """Základ pre chyby autentifikácie; správa je určená používateľovi."""


class InvalidInput(AuthError):
    pass


class InvalidCredentials(AuthError):
    pass


class TooManyAttempts(AuthError):
    pass


class NotAuthenticated(AuthError):
    pass


class EmailAlreadyRegistered(AuthError):
    pass


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise InvalidInput("Zadaj platný e-mail.")
    return email


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME_LENGTH:
        raise InvalidInput(f"Meno musí mať 1 až {MAX_NAME_LENGTH} znakov.")
    return name


class AuthService:
    def __init__(self, users: UserRepository, sessions: SessionRepository, throttle: LoginThrottle,
                 session_days: int = 30):
        self.users = users
        self.sessions = sessions
        self.throttle = throttle
        self.session_days = session_days

    def register(self, email: str, name: str, password: str) -> tuple[User, str]:
        email, name = normalize_email(email), clean_name(name)
        if len(password) < MIN_PASSWORD_LENGTH:
            raise InvalidInput(f"Heslo musí mať aspoň {MIN_PASSWORD_LENGTH} znakov.")
        if len(password.encode()) > MAX_PASSWORD_BYTES:
            raise InvalidInput("Heslo je príliš dlhé.")
        try:
            user = self.users.create(email, name, hash_password(password))
        except EmailTaken as e:
            raise EmailAlreadyRegistered("Tento e-mail je už zaregistrovaný. Skús sa prihlásiť.") from e
        return user, self._open_session(user)

    def login(self, email: str, password: str) -> tuple[User, str]:
        key = email.strip().lower()
        if self.throttle.blocked(key):
            raise TooManyAttempts("Príliš veľa neúspešných pokusov. Skús to o pár minút.")
        found = self.users.by_email(key)
        # overujeme aj pri neznámom e-maile (proti fiktívnemu hashu), aby sa účty nedali zisťovať podľa času odpovede
        user, stored = found if found else (None, None)
        valid = verify_password(password, stored or DUMMY_HASH) and stored is not None
        if not (user and valid):
            self.throttle.record_failure(key)
            raise InvalidCredentials("Nesprávny e-mail alebo heslo.")
        self.throttle.reset(key)
        return user, self._open_session(user)

    def demo_accounts(self) -> list[str]:
        return [u.name for u in self.users.demo_users()]

    def demo_login(self, name: str) -> tuple[User, str]:
        user = next((u for u in self.users.demo_users() if u.name == name), None)
        if not user:
            raise InvalidCredentials("Taký demo účet neexistuje.")
        return user, self._open_session(user)

    def user_for_token(self, token: str | None) -> User:
        user = self.sessions.user_for(hash_token(token)) if token else None
        if not user:
            raise NotAuthenticated("Najprv sa prihlás.")
        return user

    def logout(self, token: str | None) -> None:
        if token:
            self.sessions.delete(hash_token(token))

    def rename(self, user: User, name: str) -> User:
        return self.users.rename(user.id, clean_name(name))

    def _open_session(self, user: User) -> str:
        token = secrets.token_urlsafe(32)
        expires = datetime.now(UTC) + timedelta(days=self.session_days)
        self.sessions.create(user.id, hash_token(token), expires)
        self.sessions.delete_expired()
        return token
