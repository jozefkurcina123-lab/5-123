"""Jedálny lístok z jedalen.tuke.sk: parsovanie, cache a fallback pri výpadku."""
from .roles import Role
from .service import MenuService, MenuUnavailable

__all__ = ["MenuService", "MenuUnavailable", "Role"]
