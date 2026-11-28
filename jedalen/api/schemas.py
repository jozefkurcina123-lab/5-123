"""Tvary požiadaviek API."""
from __future__ import annotations

from pydantic import BaseModel, Field

from ..profiles import Prefs


class CartLine(BaseModel):
    id: str
    qty: int = Field(1, ge=1, le=10)


class CartRequest(BaseModel):
    date: str | None = None
    items: list[CartLine] = Field([], max_length=50)
    avoid_allergens: list[int] = []

    def lines(self) -> list[tuple[str, int]]:
        return [(line.id, line.qty) for line in self.items]


class RecommendRequest(BaseModel):
    date: str | None = None
    canteens: list[str] = Field(default_factory=list, max_length=20)  # prázdne = všetky jedálne
    canteen: str | None = None  # staršie API: jedna jedáleň (pridá sa k `canteens`)
    craving: str = Field("", max_length=500)
    tier: str = "auto"          # "1".."8" (počet dotácií) | "auto" (porovnať 1 vs 2)
    prefs: Prefs | None = None  # voliteľné preferencie pre neprihláseného hosťa


class LedgerEntry(BaseModel):
    date: str
    amount: float = Field(gt=0, le=200)
    canteen: str = Field("Iná prevádzka TUKE", max_length=100)
    is_eligible: bool = True
    note: str = Field("", max_length=200)


class RegisterRequest(BaseModel):
    email: str = Field(max_length=254)
    name: str = Field(max_length=200)
    password: str = Field(max_length=2000)


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=2000)


class DemoLoginRequest(BaseModel):
    name: str = Field(max_length=100)


class RenameRequest(BaseModel):
    name: str = Field(max_length=200)


class ChangeEmailRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=2000)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=2000)
    new_password: str = Field(max_length=2000)


class AvatarRequest(BaseModel):
    avatar_url: str | None = Field(None, max_length=260_000)
