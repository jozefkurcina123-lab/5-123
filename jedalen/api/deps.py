"""Spoločné závislosti endpointov: prihlásený používateľ z cookie."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Request

from ..auth.service import NotAuthenticated
from ..container import Container
from database import User

COOKIE_NAME = "dotacka_session"


def current_user_dependency(container: Container) -> Callable[[Request], User]:
    """Závislosť pre `Depends(...)`: vráti prihláseného používateľa alebo vyhodí NotAuthenticated (HTTP 401)."""
    def current_user(request: Request) -> User:
        return container.auth.user_for_token(request.cookies.get(COOKIE_NAME))
    return current_user


def optional_user_dependency(container: Container) -> Callable[[Request], User | None]:
    """Závislosť pre `Depends(...)`: vráti prihláseného používateľa alebo None pre hosťa."""
    def optional_user(request: Request) -> User | None:
        token = request.cookies.get(COOKIE_NAME)
        if not token:
            return None
        try:
            return container.auth.user_for_token(token)
        except NotAuthenticated:
            return None
    return optional_user
