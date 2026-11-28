# Databáza DoTácky — aktuálny stav

> **PostgreSQL 17** · schéma **verzia 7** (`SCHEMA_VERSION` v `connection.py`) · beží v Dockeri (`docker-compose.yml`, služba `db`)
> Zdroj pravdy pre schému: [`schema.sql`](schema.sql). Pri zmene schémy aktualizuj aj tento súbor.

## Spustenie a pripojenie

```bash
docker compose up -d db                 # iba databáza (pre `uv run app.py` a testy)
docker compose up -d --build            # databáza + aplikácia
docker compose exec db psql -U dotacka  # SQL konzola
```

| | Hodnota |
|---|---|
| Host z tvojho počítača | `localhost:5442` (iba 127.0.0.1, z internetu nedostupné) |
| Host z kontajnera `app` | `db:5432` |
| Databáza / používateľ / heslo | `dotacka` / `dotacka` / `dotacka` (zmeň cez `.env`: `POSTGRES_*`) |
| Testovacia databáza | `dotacka_test` (vytvorí `init/01-test-db.sql`, pytest ju pred každým testom vyčistí) |
| Connection string | `postgresql://dotacka:dotacka@localhost:5442/dotacka` (`DATABASE_URL`) |
| Dáta | Docker volume `dotacka_pgdata` (prežijú reštart aj `docker compose down`) |

Port **5442** (nie 5432), aby nekolidoval s lokálne nainštalovaným Postgresom. Zmena: `POSTGRES_PORT` v `.env`.

## Ako to funguje

- Pri prvom pripojení aplikácia vytvorí tabuľky (`schema.sql`, `CREATE TABLE IF NOT EXISTS`), zapíše verziu
  do `schema_meta` a naplní **demo dáta** (`seed.py`): profily *Študent A* (vegetarián, 35 g proteínu,
  max 6 €, bez polievok, všetko v jednom) a *Študent B* (bez obmedzení) + históriu nákupov v aktuálnom
  mesiaci pre mesačný report (`ledger.source = 'seed'`).
- Inicializácia beží pod `pg_advisory_xact_lock`, takže viac procesov naraz neseeduje dvakrát.
- **Peniaze sú vždy celé centy** (`*_cents INTEGER`). Prevod €↔centy robí iba `database/money.py`.
  Navonok (API) repozitáre vracajú € ako číslo a dátumy ako text `YYYY-MM-DD`, takže sa frontend nemenil.
- Spojenia drží pool (`psycopg_pool`, max 5). Pred použitím sa spojenie overí, takže po reštarte
  databázy aplikácia funguje ďalej bez reštartu.
- **Databáza nedostupná** → API pre profily, košík a report vráti **503** „Databáza je nedostupná“.
  Jedálny lístok funguje ďalej (číta sa z JSON cache, zápis do DB sa iba zaloguje).
- `"user"` je v Postgrese rezervované slovo. Názov tabuľky sme nechali podľa spec, preto ho v SQL
  **vždy píš v úvodzovkách**: `SELECT * FROM "user"`.

## Štruktúra priečinka

```
database/
  schema.sql              CREATE TABLE ... (jediné miesto so schémou)
  connection.py           Database: pool, inicializácia, verzia schémy, DatabaseUnavailable / SchemaMismatch
  money.py                to_cents / from_cents / eur_float
  seed.py                 demo profily a história nákupov
  init/01-test-db.sql     spustí Postgres pri prvom vytvorení volume (testovacia databáza)
  repositories/
    profiles.py           ProfileRepository   -> "user", preferences
    ledger.py             LedgerRepository    -> ledger, basket
    plans.py              PlanRepository      -> meal_plan (automatické plánovanie obedov)
    menu_store.py         MenuStore           -> menu_snapshot, dish
  README.md               tento súbor
```

Zvyšok aplikácie importuje iba `from database import ...` (napr. v `jedalen/container.py`).
SQL je **iba** v `database/`. Backend (`jedalen/`) a frontend (`static/`) sa tohto priečinka nedotýkajú,
takže zmeny databázy nerobia merge konflikty v ich kóde.

## JSON cache vs. PostgreSQL

| Údaj | Rýchly zdroj pre beh aplikácie | Trvalý záznam v PostgreSQL |
|---|---|---|
| Jedálny lístok | `data/menu_cache.json` (fallback pri výpadku webu, non-ideal B) | `menu_snapshot` + `dish` |
| AI anotácie jedál | `data/annotations_cache_v2.json` (podľa názvu, šetrí AI volania) | stĺpce AI v `dish` |
| Prílohy / párovanie | `data/side_check_cache.json`, `data/pairing_cache.json` | — (iba cache) |
| Profily, preferencie, nákupy, košíky | — | `"user"`, `preferences`, `ledger`, `basket` |

## Tabuľky

Stĺpce označené **(+)** nie sú v spec kap. 10, sú to rozšírenia. Všetky `id` sú
`BIGINT GENERATED ALWAYS AS IDENTITY`, cudzie kľúče sú vynucované.

### `schema_meta`
| stĺpec | typ | popis |
|---|---|---|
| version | INTEGER | verzia schémy (3) |

### `"user"`
| stĺpec | typ | popis |
|---|---|---|
| id | BIGINT PK | |
| name | TEXT | názov demo profilu |
| created_at | TIMESTAMPTZ | čas vytvorenia |

### `preferences` (1:1 s `"user"`)
| stĺpec | typ | popis |
|---|---|---|
| user_id | BIGINT PK → "user" | |
| diet | TEXT | `maso` / `vegetarian` / `vegan` (CHECK) |
| dislikes | TEXT | voľný text, vyhodnotí AI |
| min_protein_g | INTEGER | mäkký cieľ |
| max_budget_cents | INTEGER | denný strop v centoch, NULL = bez limitu |
| skip_types **(+)** | JSONB | vylúčené typy: `polievky`, `dezerty`, `šaláty`, `nápoje` |
| one_meal_only | BOOLEAN | „všetko v jednom jedle“ |
| allergens | JSONB | EU kódy alergénov, napr. `[1, 7]` |
| kcal_target | INTEGER | mäkký cieľ |
| preferred_canteens **(+)** | JSONB | názvy obľúbených jedální; odporúčanie z nich ukáže návrhy ako prvé |
| auto_plan **(+)** | TEXT | automatické plánovanie: `off` / `review` (navrhni, ja schválim) / `auto` (CHECK) |

### `meal_plan` **(+)** — plán obedov na týždeň (automatické plánovanie)
Jeden návrh na používateľa a deň. **Nie je to nákup** — nákup je až v `ledger` / `basket` po potvrdení.
| stĺpec | typ | popis |
|---|---|---|
| user_id, date | BIGINT → "user", DATE | spolu PRIMARY KEY |
| status | TEXT | `proposed` (čaká na schválenie) / `approved` (ide do kalendára) / `skipped` (v ten deň nie) — CHECK |
| choice | INTEGER | poradie návrhu optimalizátora (tlačidlo „vymeniť“ posúva na ďalší) |
| option_json | JSONB | jedlá (id, názov, počet, cena), jedáleň, doplatok, výživa — na zobrazenie a do kalendára |
| total_cents, pay_cents | INTEGER | súčet a doplatok v centoch |
| subsidy_count | INTEGER | počet dotácií návrhu |
| updated_at | TIMESTAMPTZ | |

### `menu_snapshot` — každé načítanie lístka
| stĺpec | typ | popis |
|---|---|---|
| id | BIGINT PK | |
| date | DATE | deň lístka (NULL, ak sa nepodarilo zistiť) |
| scraped_at | TIMESTAMPTZ | čas pokusu |
| raw_hash | TEXT | sha256 stiahnutého HTML |
| status | TEXT | `live` (web OK) · `cache` (web nedostupný, použitá cache) · `changed` (zmenená HTML štruktúra) · `failed` (web nedostupný a cache nie je) |
| error **(+)** | TEXT | dôvod pri `cache`/`changed`/`failed` |

Ak sa `raw_hash` nezmenil od posledného `live` snapshotu pre ten deň, položky `dish` sa neprepisujú.

### `dish` — položky lístka po dňoch a prevádzkach
| stĺpec | typ | popis |
|---|---|---|
| id | BIGINT PK | |
| date, canteen, name | DATE, TEXT, TEXT | **UNIQUE spolu** |
| category **(+)**, role **(+)** | TEXT | kategória z webu, rola (`main`, `soup`, `side`, `packaging`, ...) |
| price_cents | INTEGER | NULL = chýba cena (non-ideal D) |
| allergens | JSONB | alergény z webu |
| type | TEXT | AI: `polievka`, `hlavné jedlo`, `príloha`, ... |
| is_vegetarian, is_vegan **(+)** | BOOLEAN | AI |
| protein_g, kcal | REAL | odhad AI (nie peniaze, preto REAL) |
| is_eligible | BOOLEAN | dotovateľné (obal, PET = false) |
| needs_side **(+)** | BOOLEAN | hlavné jedlo potrebuje prílohu |
| confidence | REAL | istota AI 0–1 (CHECK) |
| ai_status **(+)** | TEXT | `ok` / `low` / `unknown`, NULL = ešte neanotované |
| snapshot_id **(+)** | BIGINT → menu_snapshot | z ktorého načítania pochádza |

### `basket` — potvrdené (simulované) košíky
| stĺpec | typ | popis |
|---|---|---|
| id | BIGINT PK | |
| user_id | BIGINT → "user" | |
| date | DATE | |
| items_json | JSONB | riadky košíka |
| total_cents | INTEGER | |
| subsidy_count | INTEGER | NULL = diera v pásmach (non-ideal A) |
| subsidy_value_cents | INTEGER | |
| status | TEXT | zatiaľ vždy `simulated` |
| created_at **(+)** | TIMESTAMPTZ | |

### `ledger` — denné nákupy naprieč prevádzkami
| stĺpec | typ | popis |
|---|---|---|
| id | BIGINT PK | |
| user_id | BIGINT → "user" | |
| date | DATE | |
| amount_cents | INTEGER | |
| canteen | TEXT | prevádzka |
| is_eligible | BOOLEAN | započíta sa do dotácie |
| note **(+)** | TEXT | poznámka |
| source **(+)** | TEXT | `seed` / `manual` / `basket` (CHECK; seed sa nedá zmazať) |
| basket_id **(+)** | BIGINT → basket | z ktorého košíka nákup pochádza |

## Bežné úlohy

```bash
# prehľad
docker compose exec db psql -U dotacka -c '\dt'
docker compose exec db psql -U dotacka -c "SELECT id, date, status, error FROM menu_snapshot ORDER BY id DESC LIMIT 5"
docker compose exec db psql -U dotacka -c "SELECT canteen, name, price_cents, kcal, ai_status FROM dish WHERE date = CURRENT_DATE"

# záloha a obnova
docker compose exec db pg_dump -U dotacka dotacka > backup.sql
docker compose exec -T db psql -U dotacka dotacka < backup.sql

# začať odznova (ZMAŽE všetky dáta v Postgres volume, pri ďalšom štarte sa znova naseeduje)
docker compose down -v && docker compose up -d --build
```

## Zmena schémy

1. Uprav `schema.sql`.
2. Zvýš `SCHEMA_VERSION` v `connection.py`.
3. Uprav repozitár v `repositories/` a testy v `tests/test_database.py`.
4. Aktualizuj tabuľky v tomto README.

Ak aplikácia nájde v databáze inú verziu schémy, **nič nemaže**. Vráti chybu `SchemaMismatch` (API 503)
s návodom. Pri demo dátach stačí `docker compose down -v`. Na serveri so skutočnými dátami treba napísať
migráciu (`ALTER TABLE ...`) a potom zvýšiť verziu v `schema_meta`.

## História verzií

| verzia | zmena |
|---|---|
| 1 | SQLite: `user`, `preferences`, `basket`, `ledger`; peniaze ako REAL |
| 2 | SQLite: + `menu_snapshot`, `dish`; peniaze ako celé centy; foreign keys; kód v `database/` |
| 3 | **PostgreSQL 17** v Dockeri: natívne typy (DATE, TIMESTAMPTZ, BOOLEAN, JSONB, IDENTITY), `schema_meta`, pool spojení, 503 pri výpadku DB |
| 4 | účty a relácie |
| 5 | `"user".avatar_url` |
| 6 | `preferences.preferred_canteens`; databáza v5 sa zmigruje automaticky (`MIGRATIONS` v `connection.py`) |
| 7 | `preferences.auto_plan` + tabuľka `meal_plan` (automatické plánovanie); v6 sa zmigruje automaticky, bez `down -v` |
