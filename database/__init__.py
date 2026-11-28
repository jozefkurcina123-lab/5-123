"""Databázová vrstva DoTácky (PostgreSQL, spec kap. 10). Popis aktuálneho stavu: database/README.md.

Zvyšok aplikácie importuje iba z tohto balíka:
    from database import Database, LedgerRepository, ProfileRepository, UserRepository, SessionRepository, seed_demo_data
"""
from .connection import SCHEMA_VERSION, Database, DatabaseUnavailable, SchemaMismatch
from .repositories import (
    EmailTaken,
    LedgerRepository,
    PlanRepository,
    ProfileRepository,
    SessionRepository,
    User,
    UserRepository,
)
from .seed import seed_demo_data

__all__ = [
    "SCHEMA_VERSION",
    "Database",
    "DatabaseUnavailable",
    "EmailTaken",
    "LedgerRepository",
    "PlanRepository",
    "ProfileRepository",
    "SchemaMismatch",
    "SessionRepository",
    "User",
    "UserRepository",
    "seed_demo_data",
]
