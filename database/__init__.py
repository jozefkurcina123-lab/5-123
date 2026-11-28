"""Databázová vrstva DoTácky (PostgreSQL, spec kap. 10). Popis aktuálneho stavu: database/README.md.

Zvyšok aplikácie importuje iba z tohto balíka:
    from database import Database, LedgerRepository, MenuStore, ProfileRepository, seed_demo_data
"""
from .connection import SCHEMA_VERSION, Database, DatabaseUnavailable, SchemaMismatch
from .repositories import LedgerRepository, MenuStore, ProfileRepository
from .seed import seed_demo_data

__all__ = ["SCHEMA_VERSION", "Database", "DatabaseUnavailable", "LedgerRepository", "MenuStore", "ProfileRepository", "SchemaMismatch", "seed_demo_data"]
