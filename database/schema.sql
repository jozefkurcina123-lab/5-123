-- DoTácka - schéma PostgreSQL databázy (spec kap. 10). Verzia: SCHEMA_VERSION v database/connection.py.
-- Peniaze sú VŽDY celé centy (INTEGER, *_cents), nikdy REAL/NUMERIC v aplikácii - žiadne float chyby.
-- Zmenu schémy zapíš sem, zvýš SCHEMA_VERSION a aktualizuj database/README.md.
-- "user" je v Postgres rezervované slovo - názov držíme podľa spec, preto ho vždy píšeme v úvodzovkách.

CREATE TABLE IF NOT EXISTS schema_meta (
    version     INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS "user" (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         TEXT,
    name          TEXT NOT NULL,
    password_hash TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS user_email_key ON "user" (lower(email)) WHERE email IS NOT NULL;

CREATE TABLE IF NOT EXISTS user_session (
    token_hash TEXT PRIMARY KEY,                     -- SHA-256 tokenu z cookie, samotný token sa neukladá
    user_id    BIGINT NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS user_session_user_idx ON user_session(user_id);

CREATE TABLE IF NOT EXISTS preferences (
    user_id           BIGINT PRIMARY KEY REFERENCES "user"(id) ON DELETE CASCADE,
    diet              TEXT NOT NULL DEFAULT 'maso' CHECK (diet IN ('maso', 'vegetarian', 'vegan')),
    dislikes          TEXT NOT NULL DEFAULT '',          -- voľný text, vyhodnotí AI
    min_protein_g     INTEGER NOT NULL DEFAULT 0,
    max_budget_cents  INTEGER,                           -- NULL = bez limitu
    skip_types        JSONB NOT NULL DEFAULT '[]',       -- ["polievky", ...] (rozšírenie)
    one_meal_only     BOOLEAN NOT NULL DEFAULT false,
    allergens         JSONB NOT NULL DEFAULT '[]',       -- EU kódy alergénov [1, 7]
    kcal_target       INTEGER NOT NULL DEFAULT 0
);

-- Každý pokus o načítanie lístka (aj neúspešný) - dôkaz pre cache fallback a zmenu štruktúry webu.
CREATE TABLE IF NOT EXISTS menu_snapshot (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    date        DATE,                                    -- deň lístka (NULL ak sa nepodarilo zistiť)
    scraped_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw_hash    TEXT,                                    -- sha256 stiahnutého HTML
    status      TEXT NOT NULL CHECK (status IN ('live', 'cache', 'changed', 'failed')),
    error       TEXT                                     -- dôvod pri cache/changed/failed (rozšírenie)
);
CREATE INDEX IF NOT EXISTS menu_snapshot_date ON menu_snapshot(date);

-- Položky lístka po dňoch a prevádzkach + AI anotácia (zrkadlo menu_cache.json a annotations_cache_v2.json).
CREATE TABLE IF NOT EXISTS dish (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    date          DATE NOT NULL,
    canteen       TEXT NOT NULL,
    name          TEXT NOT NULL,
    category      TEXT,                                  -- kategória z webu (rozšírenie)
    role          TEXT,                                  -- soup | main | side | ... (rozšírenie)
    price_cents   INTEGER,                               -- NULL = chýba cena (non-ideal D)
    allergens     JSONB NOT NULL DEFAULT '[]',           -- z webu
    type          TEXT,                                  -- AI: polievka | hlavné jedlo | ...
    is_vegetarian BOOLEAN,
    is_vegan      BOOLEAN,                               -- (rozšírenie)
    protein_g     REAL,                                  -- odhad AI, nie peniaze
    kcal          REAL,
    is_eligible   BOOLEAN,                               -- dotovateľné (obal / PET = false)
    needs_side    BOOLEAN,                               -- (rozšírenie)
    confidence    REAL CHECK (confidence BETWEEN 0 AND 1),
    ai_status     TEXT,                                  -- ok | low | unknown | NULL = ešte neanotované
    snapshot_id   BIGINT REFERENCES menu_snapshot(id) ON DELETE SET NULL,
    UNIQUE (date, canteen, name)
);
CREATE INDEX IF NOT EXISTS dish_name ON dish(name);

CREATE TABLE IF NOT EXISTS basket (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id              BIGINT NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    date                 DATE NOT NULL,
    items_json           JSONB NOT NULL,
    total_cents          INTEGER NOT NULL,
    subsidy_count        INTEGER,                        -- NULL = diera v pásmach (non-ideal A)
    subsidy_value_cents  INTEGER,
    status               TEXT NOT NULL DEFAULT 'simulated',
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Denné nákupy naprieč prevádzkami TUKE (zo seed dát, ručne zadané alebo z košíka).
CREATE TABLE IF NOT EXISTS ledger (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    date          DATE NOT NULL,
    amount_cents  INTEGER NOT NULL,
    canteen       TEXT,
    is_eligible   BOOLEAN NOT NULL DEFAULT true,
    note          TEXT,                                  -- (rozšírenie)
    source        TEXT NOT NULL CHECK (source IN ('seed', 'manual', 'basket')),  -- (rozšírenie)
    basket_id     BIGINT REFERENCES basket(id) ON DELETE CASCADE                -- (rozšírenie)
);
CREATE INDEX IF NOT EXISTS ledger_user_date ON ledger(user_id, date);
