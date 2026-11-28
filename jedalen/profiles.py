"""Doménový model preferencií študenta (spec kap. 3.1 a 3.2). Uloženie rieši `database.ProfileRepository`."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .menu.roles import Role

# "Vynechať" z formulára -> rola položky
SKIP_TYPES = {"polievky": Role.SOUP, "dezerty": Role.DESSERT, "šaláty": Role.SALAD, "nápoje": Role.DRINK}


class Prefs(BaseModel):
    diet: Literal["maso", "vegetarian", "vegan"] = "maso"
    dislikes: str = ""                                     # voľný text, vyhodnotí AI
    min_protein_g: int = Field(0, ge=0, le=300)            # mäkký cieľ
    max_budget: float | None = Field(None, ge=0, le=100)   # € za deň, tvrdý strop
    skip_types: list[str] = []                             # kľúče zo SKIP_TYPES
    one_meal_only: bool = False
    allergens: list[int] = []
    kcal_target: int = Field(0, ge=0, le=6000)             # mäkký cieľ
    preferred_canteens: list[str] = Field(default_factory=list, max_length=20)  # návrhy z nich idú prvé
    auto_plan: Literal["off", "review", "auto"] = "off"   # automatické plánovanie obedov na týždeň


class ProfileNotFound(Exception):
    pass
