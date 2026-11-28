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
    avatar_url    TEXT,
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
    kcal_target       INTEGER NOT NULL DEFAULT 0,
    preferred_canteens JSONB NOT NULL DEFAULT '[]',      -- (+) názvy obľúbených jedální
    auto_plan         TEXT NOT NULL DEFAULT 'off' CHECK (auto_plan IN ('off', 'review', 'auto'))  -- (+) plánovanie
);

-- Plán obedov (automatické plánovanie, rozšírenie): jeden návrh na deň. 'proposed' čaká na schválenie,
-- 'approved' ide do kalendára, 'skipped' = v ten deň obed neplánujem. Nákup to NIE JE (ten je v ledger).
CREATE TABLE IF NOT EXISTS meal_plan (
    user_id       BIGINT NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    date          DATE NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('proposed', 'approved', 'skipped')),
    choice        INTEGER NOT NULL DEFAULT 0,        -- poradie návrhu dňa (vymeniť = ďalší z top návrhov)
    option_json   JSONB NOT NULL,                    -- jedlá, jedáleň, výživa (na zobrazenie a kalendár)
    total_cents   INTEGER NOT NULL,
    pay_cents     INTEGER NOT NULL,
    subsidy_count INTEGER,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, date)
);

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
