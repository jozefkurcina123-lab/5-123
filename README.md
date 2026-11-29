# DoTacka — TUKE Meal & Subsidy Optimizer

Hackathon Challenge 5: **Make It Disappear**

DoTacka is an AI-powered meal planning assistant designed for students at the Technical University of Košice (TUKE).
It eliminates the daily frustration of manually calculating canteen prices and guessing nutritional
values, helping students build optimal meals in just two clicks while maximizing their daily meal subsidies.

---

AI asistent pre jedálne TUKE: z denného lístka poskladá jedlo tak, aby študent naplno využil dotáciu
(4,20 € → 2,40 €, 8,40 € → 4,80 €, ...). Špecifikácia: [`documentation.md`](documentation.md).
Zadanie (kap. 1–14) aj čo tím pridal, ako to vyskúšať a ďalší plán (kap. 15–23): [`documentation.md`](documentation.md).

## Rýchly štart (Docker — odporúčané)

Potrebuješ iba **Docker** (Docker Desktop na Macu/Windows, Docker Engine na Linuxe).

```bash
cp .env.example .env              # doplň LLM_API_KEY
docker compose up -d --build      # PostgreSQL + aplikácia
```

Aplikácia beží na **http://localhost:8000**. Databáza sa vytvorí a naplní demo dátami sama.

```bash
docker compose logs -f app        # logy
docker compose down               # zastaviť (dáta ostanú)
docker compose down -v            # zastaviť a ZMAZAŤ databázu
```

## Lokálny vývoj (bez Dockeru pre aplikáciu)

Potrebuješ **Docker** (pre databázu) a **[uv](https://docs.astral.sh/uv/)** (stiahne Python aj knižnice sám):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh   # inštalácia uv (raz)

docker compose up -d db           # iba PostgreSQL na localhost:5442
uv run app.py                     # aplikácia na http://localhost:8000 (zmeny kódu bez rebuildu)
```

## Porty a služby

| Služba | Port na tvojom počítači | Poznámka |
|---|---|---|
| Aplikácia (FastAPI backend + frontend) | **8000** | zmena: `APP_PORT` v `.env` (Docker) alebo `PORT=8080 uv run app.py` |
| API | 8000, prefix `/api` | napr. `http://localhost:8000/api/menu` |
| Dokumentácia API (Swagger) | 8000, `/docs` | `http://localhost:8000/docs` |
| **PostgreSQL** | **5442** (iba `127.0.0.1`) | v Docker sieti `db:5432`; zmena: `POSTGRES_PORT` v `.env` |

Frontend je statické HTML/JS v `static/` a servíruje ho ten istý server, takže samostatný port nemá.
Postgres je na 5442 (nie 5432), aby nekolidoval s lokálne nainštalovaným Postgresom.

## Databáza

- **PostgreSQL 17** v Docker kontajneri `db`, dáta v Docker volume `dotacka_pgdata`.
- Prihlásenie: databáza `dotacka`, používateľ `dotacka`, heslo `dotacka` (zmena v `.env`: `POSTGRES_*`).
- SQL konzola: `docker compose exec db psql -U dotacka`
- Kód databázy je v samostatnom priečinku [`database/`](database/) (schéma, repozitáre, seed).
  **Aktuálny stav schémy, všetky tabuľky, zálohy a zmeny schémy: [`database/README.md`](database/README.md).**

## Testy

```bash
docker compose up -d db                                 # testy databázy potrebujú bežiaci Postgres
uv run --with pytest pytest                             # všetky testy
uv run --with pytest pytest -v tests/test_database.py   # iba databáza
uv run --with ruff ruff check .                         # linter (voliteľné)
```

Databázové testy používajú samostatnú databázu `dotacka_test` a pred každým testom ju vyčistia.
Ak Postgres nebeží, preskočia sa (ostatné testy bežia vždy, nepotrebujú internet ani API kľúč).

## Nasadenie na server

Na ľubovoľnom Linux serveri (VPS) s Dockerom:

```bash
git clone <repo> dotacka && cd dotacka
cp .env.example .env
nano .env                         # LLM_API_KEY + SILNÉ POSTGRES_PASSWORD
docker compose up -d --build
```

- Aplikácia beží na porte 8000 (`http://<ip-servera>:8000`). Otvor ho vo firewalle alebo daj pred ňu
  reverse proxy (nginx / Caddy) s HTTPS.
- PostgreSQL je publikovaný iba na `127.0.0.1` servera, z internetu nie je dostupný.
- Kontajnery sa po reštarte servera spustia samé (`restart: unless-stopped`).
- Aktualizácia: `git pull && docker compose up -d --build` (dáta v databáze ostanú).
- Záloha: `docker compose exec db pg_dump -U dotacka dotacka > backup.sql`

## Konfigurácia (`.env`)

| Premenná | Povinná | Predvolená hodnota |
|---|---|---|
| `LLM_API_KEY` | áno (pre AI anotácie) | — |
| `LLM_BASE_URL` | nie | `https://api.telit-hackathon2026.com/v1` |
| `LLM_MODEL` | nie | `glm-5.3-flash` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | nie (na serveri zmeň heslo!) | `dotacka` / `dotacka` / `dotacka` |
| `POSTGRES_PORT` | nie | `5442` |
| `APP_PORT` | nie | `8000` |
| `DATABASE_URL` | iba pri `uv run app.py` s inými údajmi | `postgresql://dotacka:dotacka@localhost:5442/dotacka` |
| `TZ` | nie | `Europe/Bratislava` (v Dockeri) |
| `PREFETCH_TIMES` | nie | `06:30,10:00` — kedy (pracovné dni) server sám pripraví lístok + AI anotácie; `off` = iba pri štarte |


Server pri štarte a v časy `PREFETCH_TIMES` sám načíta lístok a predpočíta AI anotácie a párovanie príloh,
takže študent po otvorení aplikácie na AI nečaká. Stav poslednej prípravy: `http://localhost:8000/healthz`.

Bez API kľúča aplikácia beží, ale jedlá bez uloženej anotácie budú mať „neznáme makrá“ (non-ideal C).

## Demo

### Demo účty a dáta (`jedalen/demo.py`)

Naplní databázu tak, aby sa dali vyskúšať všetky funkcie: 3 demo účty, história nákupov za 3 mesiace
a objednávky na nasledujúce dni s lístkom, ktoré vyskladá samotná appka (optimalizátor + AI, ako tlačidlo „Pridať nákup“).

```bash
docker compose exec app uv run --no-dev python -m jedalen.demo   # appka beží v Dockeri
# alebo lokálne (stačí `docker compose up -d db` a LLM_API_KEY v .env):
uv run python -m jedalen.demo
```

- Trvá asi 40 – 60 s. Na konci vypíše prehľad objednávok aj s dôvodmi, prečo ich appka vybrala, a uloží ho do
  `data/demo_report.md` (v Dockeri `/app/data/demo_report.md`).
- Dá sa spúšťať opakovane: demo účty sa zmažú (aj so všetkými dátami) a vytvoria nanovo s dátumami podľa dneška.
  Iné účty sa nemenia.
- Ak docker hlási `docker-credential-desktop: executable file not found`, pred príkazom spusti
  `export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"`.

| E-mail | Heslo | Profil | Čo sa na ňom dá vyskúšať |
|---|---|---|---|
| demo1@tuke.sk | demo1234 | Vegetarián Viktor: vegetarián, bez polievok, min. 30 g bielkovín, 800 kcal, nemá rád huby, 2 obľúbené jedálne | dni „ušlo o pár centov“ v reporte, obľúbené jedálne v odporúčaní, objednávky na 3 dni |
| demo2@tuke.sk | demo1234 | Hladná Hana: všetko, min. 50 g bielkovín, 1200 kcal, obľúbená Jedlíkova 7, stupeň 2 | dosiahnutý mesačný limit (non-ideal E), nákupy naprieč prevádzkami, nedotovateľná káva, objednávky na 5 dní |
| demo3@tuke.sk | demo1234 | Šetrný Šimon: rozpočet max. 5 €, bez alergénu 7 (mlieko), všetko v jednom jedle, nemá rád pikantné | dni v diere tabuľky pásiem 15,80 € a 20,80 € (non-ideal A), rozpočet, alergény, objednávky na 2 dni |

Každý účet má aj skutočné jedlá za posledných 5 pracovných dní (výživa, 7-dňový graf) a jeden ručný záznam
v evidencii nákupov na vyskúšanie úpravy a mazania.

### Výpadky

- Výpadok webu jedálne (non-ideal B): `curl -X POST "localhost:8000/api/demo/offline?on=true"`
  (vypnutie: `on=false`). Aplikácia prepne na `data/menu_cache.json` a do `menu_snapshot` zapíše `cache`.
- Výpadok databázy: `docker compose stop db`. Profily, košík a report vrátia 503, lístok funguje ďalej.
  Po `docker compose start db` sa aplikácia pripojí sama.

## Posledné zmeny

- **Limit dopytu pri „Vyskladaj mi jedlo“** — pole „Na čo máš dnes chuť?“ ukazuje `max. 500 znakov`
  a počítadlo `0/500`. Pri prekročení sa nič neodošle (žiadny fetch), text ostane v poli a zobrazí sa
  „Dopyt môže mať najviac 500 znakov. Skráť ho a skús to znova.“ Overenie: prilepiť 501 znakov a stlačiť
  tlačidlo; API má rovnaký limit, takže `POST /api/recommend` s dlhším textom vráti 422.
- **Chyby API s `detail` ako zoznamom** ([api.js](static/js/api.js)) — FastAPI vracia pri validačných
  chybách pole objektov; spoločný klient ich preloží na text (`Text je príliš dlhý (max. 500 znakov).`),
  takže sa už nezobrazuje `Chyba: [object Object]`.
- **Validácia e-mailu** — registrácia aj zmena e-mailu v profile odmietnu adresu bez úplnej domény
  (`matus@t`, `matus@tuke..sk`) s hláškou pri poli, kým `matus@tuke.sk` a `matus+obed@tuke.sk` prejdú.
  Rovnaké pravidlo drží backend v `normalize_email`, takže platí aj pri priamom volaní API.

## Stack

| Vrstva | Technológia |
|---|---|
| Jazyk | Python ≥ 3.11 (Docker image: 3.12) |
| Balíčky | uv (`pyproject.toml`, `uv.lock`) |
| Backend / API | FastAPI 0.165 + Uvicorn 0.55, Pydantic 2 |
| Scraping lístka | httpx 0.29 + BeautifulSoup4 4.15 (jedalen.tuke.sk) |
| AI | LLM cez OpenAI-kompatibilné API so Structured Outputs (JSON schéma), model `glm-5.3-flash` |
| Databáza | **PostgreSQL 17** + psycopg 3 (pool), JSON súbory ako cache v `data/` |
| Frontend | čisté HTML + CSS + JavaScript (ES moduly), bez build kroku |
| Nasadenie | Docker + Docker Compose (`Dockerfile`, `docker-compose.yml`) |
| Testy | pytest 9; linter ruff |

## Princíp

**AI nikdy nepočíta peniaze.** Ceny a dotácie počíta deterministický kód (Decimal / celé centy, aj v databáze).
AI robí iba to, čo pravidlá nevedia: odhad makier a diéty, kontrolu príloh, párovanie jedla s prílohou,
zhodu s voľným textom preferencií a krátke vysvetlenie. Každý údaj je v UI označený ako
*Merané* (web TUKE), *Odhad AI* (s istotou) alebo *Simulácia* (výpočet dotácie).

## Štruktúra

```
app.py                    vstupný bod
Dockerfile, docker-compose.yml, .env.example
documentation.md          špecifikácia (zdroj pravdy)
database/                 PostgreSQL: schema.sql, pripojenie, repozitáre, seed (popis: database/README.md)
jedalen/
  config.py               nastavenia z .env
  container.py            zostavenie závislostí (jediné miesto, kde vznikajú konkrétne triedy)
  money.py                eur(), cents(), dec() - peniaze bez float chýb
  profiles.py             model preferencií študenta (Prefs)
  subsidy.py              tabuľka pásiem TUKE, diery v pásmach, pracovné dni, mesačný limit
  menu/                   parser jedalen.tuke.sk, roly položiek, cache + fallback pri výpadku
  ai/                     LLM klient, JSON cache, anotácia lístka, prílohy (pravidlo + AI kontrola),
                          párovanie príloh, preferencie
  planner/                filtre a skóre, prehľadávanie kombinácií, rozdelenie na jedlá,
                          top 3 podľa kritérií, explain log
  services/               use-case: košík, potvrdenie nákupu, odporúčanie, mesačný report
  api/                    FastAPI routery, request modely, mapovanie chýb na HTTP
static/
  index.html
  css/                    štýly po obrazovkách (base, layout, menu, basket, recommend,
                          report, profile, mobile, pages) - poradie viď documentation.md kap. 18
  js/main.js              štart, záložky a prepojenie udalostí medzi pohľadmi
  js/{api,state,util}.js  volania backendu, zdieľaný stav + zbernica udalostí, pomôcky
  js/views/               menu, cart, recommend, profile, report
tests/                    pásma dotácie, pravidlo príloh, optimalizátor, parser, databáza
```

Kto na čom pracuje: **frontend** → `static/`, **backend** → `jedalen/`, **databáza** → `database/`.

Priečinok `data/` (gitignored) sa vytvorí sám: lístok, AI anotácie, kontrola a párovanie príloh.
