"""Nastavenia aplikácie z premenných prostredia (a súboru .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

PROJECT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    menu_base_url: str
    llm_base_url: str
    llm_api_key: str
    # Jeden model na všetko. deepseek-v4.1-flash s vypnutým reasoningom ("none") v našich testoch chytil všetky
    # podstrčené chyby v prílohách bez jedinej zlej odpovede; glm-5.3-flash mal 1 zlú zo 14 pri rovnakej rýchlosti.
    model: str
    reasoning_effort: str  # "none" = bez reasoningu, "low" = krátky reasoning
    database_url: str
    session_days: int      # ako dlho platí prihlásenie
    cookie_secure: bool    # za HTTPS nastav COOKIE_SECURE=true
    demo_mode: bool        # demo účty (rýchle prihlásenie) a simulácia výpadku webu
    port: int
    prefetch_times: str    # kedy pripraviť lístok + AI na pozadí (pracovné dni), "off" = iba pri štarte
    menu_refresh_seconds: int  # ako často znova stiahnuť predvolený deň z jedalen.tuke.sk (0 = vypnuté)
    calendar_secret: str   # podpis odkazov na kalendár; prázdne = vygeneruje sa a uloží do data/
    calendar_lunch: str    # kedy je obed v kalendári (HH:MM)
    public_url: str        # verejná adresa appky pre odkazy (za reverse proxy); prázdne = z požiadavky
    data_dir: Path        # cache lístka a AI výsledkov (nie databáza)
    static_dir: Path
    ai_rate_limit: int = 25  # max požiadaviek na /api/recommend za minútu na používateľa/IP (0 = vypnuté)


def _load_dotenv(path: Path) -> None:
    """Načíta KEY=VALUE riadky z .env (existujúce premenné prostredia majú prednosť)."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def _flag(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _database_url() -> str:
    """DATABASE_URL, inak zložená z POSTGRES_* (compose publikuje databázu na localhost:DB_PORT)."""
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    user = os.environ.get("POSTGRES_USER", "dotacka")
    password = quote(os.environ.get("POSTGRES_PASSWORD", "dotacka"), safe="")
    host = os.environ.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT", os.environ.get("DB_PORT", "5442"))
    db = os.environ.get("POSTGRES_DB", "dotacka")
    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


def load_settings(project_dir: Path = PROJECT_DIR) -> Settings:
    _load_dotenv(project_dir / ".env")
    return Settings(
        menu_base_url="https://jedalen.tuke.sk",
        llm_base_url=os.environ.get("LLM_BASE_URL", "https://api.telit-hackathon2026.com/v1"),
        llm_api_key=os.environ.get("LLM_API_KEY", ""),
        model=os.environ.get("LLM_MODEL", "deepseek-v4.1-flash"),
        reasoning_effort=os.environ.get("LLM_REASONING", "none"),
        database_url=_database_url(),
        session_days=int(os.environ.get("SESSION_DAYS", 30)),
        cookie_secure=_flag("COOKIE_SECURE", False),
        demo_mode=_flag("DEMO_MODE", True),
        port=int(os.environ.get("PORT", 8000)),
        ai_rate_limit=int(os.environ.get("AI_RATE_LIMIT_PER_MIN", 25)),
        prefetch_times=os.environ.get("PREFETCH_TIMES", "06:30,10:00"),
        menu_refresh_seconds=int(os.environ.get("MENU_REFRESH_SECONDS", 60)),
        calendar_secret=os.environ.get("CALENDAR_SECRET", ""),
        calendar_lunch=os.environ.get("CALENDAR_LUNCH", "11:30"),
        public_url=os.environ.get("PUBLIC_URL", "").rstrip("/"),
        data_dir=project_dir / "data",
        static_dir=project_dir / "static",
    )
