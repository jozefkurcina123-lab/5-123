# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

**DoTacka — TUKE Meal & Subsidy Optimizer** (Hackathon Challenge 5: *Make It Disappear*).
An assistant for TUKE students that loads the daily canteen menu (jedalen.tuke.sk), annotates dishes with AI (vegetarian, type, protein, kcal, allergens), and deterministically finds the meal combination that crosses the daily subsidy threshold at the lowest out-of-pocket cost.

The full specification (Slovak) is in `documentation.md` (source: `TUKE_Jedalen_AI_Asistent_v2-1.docx`). **Treat it as the source of truth** — read the relevant chapter before implementing a feature. UI texts are in Slovak.
Chapters 1–14 are the spec (don't edit); chapters 15+ are the team's implementation notes (what was added, how to try it, "Čo ďalej") — update them with every change. There is no separate `docs/` folder.

Status: working app (FastAPI backend + vanilla JS frontend + PostgreSQL), runnable with `docker compose up -d --build`. How to run, ports and stack: `README.md`. Current DB schema: `database/README.md`.

## Tech stack (actual; the spec's ch. 4 suggested Streamlit + SQLite)

- **Backend:** Python + FastAPI (`jedalen/`), entry point `app.py`, deps in `pyproject.toml` (managed by `uv`).
- **Frontend:** plain HTML/CSS/JS ES modules in `static/`, served by the same server (port 8000).
- **Scraping:** httpx + BeautifulSoup4.
- **AI layer:** batch LLM calls with Structured Outputs (strict JSON schema), OpenAI-compatible API.
- **Storage:** JSON caches in `data/` (menu, AI annotations) + **PostgreSQL 17** (`database/`, psycopg 3).
- **Run:** Docker Compose — `db` (Postgres, host port 5442, localhost only) + `app` (port 8000).

## Repo layout / ownership

- `database/` — all SQL lives here only: `schema.sql`, `connection.py`, `repositories/`, `seed.py`. The rest of the app imports `from database import ...`. Changing the schema: edit `schema.sql`, bump `SCHEMA_VERSION` in `database/connection.py`, update `database/README.md` and `tests/test_database.py`.
- `jedalen/` — backend (menu, ai, planner, services, api). `static/` — frontend.
- Tests: `docker compose up -d db && uv run --with pytest pytest` (DB tests use the `dotacka_test` database and skip if Postgres is down).

## Non-negotiable rules

1. **No AI in money math.** All prices, sums, subsidy bands and effective prices use `decimal.Decimal` (construct from strings, never floats). AI is only for annotating dishes.
2. **Subsidy bands exactly as in the spec table (ch. 2)** — 1 subsidy = 2,40 €:

   | Daily spend (€) | Subsidies |
   |---|---|
   | < 4,20 | 0 |
   | 4,20 – 8,39 | 1 |
   | 8,40 – 12,59 | 2 |
   | 12,60 – 15,59 | 3 |
   | 16,80 – 20,59 | 4 |
   | 21,00 – 25,19 | 5 |
   | 25,20 – 29,39 | 6 |
   | 29,40 – 33,59 | 7 |
   | ≥ 33,60 | 8 |

   **Gaps 15,60–16,79 and 20,60–20,99 are undefined — never guess.** Return an explicit "undefined band" state and warn (Non-ideal case A).
3. Daily spend sums **across all TUKE outlets** (ledger). Only eligible items count (green price tag); packaging and deposit PET bottles are excluded.
4. Monthly maximum = working days × 2 × 2,40 €.
5. Label data provenance everywhere: **Measured** (price from web), **Estimated** (AI macros + confidence 0–1), **Simulated** (subsidy impact). Baskets are **Draft**; subsidy is "expected" until the midnight report credits it.
6. The app must never crash on bad input — every non-ideal case (ch. 8, A–G) has a defined fallback: cache banner when scraping fails, "unknown macros" when AI JSON is invalid/low confidence, skip priceless items with a warning, etc.

## Architecture (spec ch. 5–6)

Pipeline: scrape → save `menu_cache.json` → batch AI enrichment (`is_vegetarian`, `type`, `protein_g`, `kcal`, `allergens[]`, `is_subsidy_eligible`, `confidence`) → cache annotations → profile filters (hard: diet, allergens, excluded types, budget; soft: kcal, protein) → optimizer → draft + explain log → user confirms → write to PostgreSQL.

Optimizer: menu has ≤ ~15 items, so **exhaustively enumerate combinations of 1–3 items** (exact, instant). Score = w1·effective price + w2·protein + w3·|kcal − target| + w4·item count (if "one meal"). Prefer "just above threshold" combos. Return **top 3** (lowest cost / most protein / closest to budget), each with a "Prečo tento výber?" explanation incl. rejected alternatives and the amount missing to the next band.

Keep deterministic logic (subsidy, optimizer) in pure, UI-independent modules so it can be unit-tested; API routes only call into services.

## Data model (spec ch. 10)

PostgreSQL tables: `"user"` (quoted — reserved word), `preferences`, `dish`, `menu_snapshot`, `basket`, `ledger` (+ `schema_meta`) — spec columns plus documented extensions; money always as `*_cents INTEGER`. Full description: `database/README.md`.

## Priorities (spec ch. 14)

- **Must:** scraping + cache fallback, AI annotation, exact Decimal subsidy calc, basket + under-threshold warning, explain log, non-ideal cases A (band gap) and B (site down).
- **Should:** profile switcher, top-3 optimizer, monthly report with seed data, cross-outlet daily total.
- **Nice:** Docker, official nutrition DB, calendar export/notifications.

## Testing

Unit-test the subsidy function on band edges (4,19 / 4,20 / 8,39 / 8,40 / 15,59 / 15,60 / 16,79 / 16,80 / 20,99 / 21,00 / 33,60) and the optimizer against the demo scenario (ch. 12: 3,80 € main + 0,50 € item → 4,30 € → 1 subsidy, payment 1,90 €).

## Secrets

The AI API key comes from an environment variable / `.env` (gitignored) — never commit it.
