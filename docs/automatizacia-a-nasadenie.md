# Automatizácia a nasadenie — čo pribudlo a čo ďalej

Cieľ výzvy je **„Make It Disappear“**: študent nemá na obed myslieť, počítať ani čakať.
Tento dokument zhŕňa zmeny, ktoré tomu idú naproti, ako ich vyskúšať a čo ešte zostáva.

---

## 1. Ranná príprava lístka na pozadí (prefetch)

**Problém:** AI anotácie (diéta, bielkoviny, kcal) a párovanie príloh sa počítali, až keď niekto otvoril appku.
Prvý študent dňa čakal na AI.

**Riešenie:** server si všetko pripraví sám:

- hneď po štarte a každý pracovný deň v časy `PREFETCH_TIMES` (predvolene **06:30 a 10:00**),
- pre dnešný lístok **a ďalšie 4 zverejnené dni** (kvôli kalendáru),
- výsledky sa ukladajú do cache v `data/` (podľa názvu jedla), takže študent dostane odpoveď okamžite
  a AI beží raz denne pre všetkých, nie pri každej návšteve.

**Zlyhania nezhodia server:** pri výpadku webu jedálne sa použije uložená kópia (non-ideal B), chyba AI
sa zapíše do stavu a skúsi sa znova pri ďalšom plánovanom čase.

| | |
|---|---|
| Kód | `jedalen/services/prefetch.py`, spúšťa sa v `jedalen/api/app.py` (lifespan) |
| Testy | `tests/test_prefetch.py` |
| Stav | `GET /healthz` → `prefetch`: kedy bežal, `ok`, počet položiek, `ahead` (dni dopredu), `next_run` |
| Nastavenie | `PREFETCH_TIMES=06:30,10:00` (`off` = iba pri štarte) |

---

## 2. Kalendár obedov

**Pre študenta:** raz si pridá osobný odkaz do Google / Apple / Outlook kalendára. Odvtedy mu tam každý
pracovný deň pribudne návrh obeda podľa jeho preferencií, s pripomienkou 15 min vopred:

> **11:30 Obed: Zeleninové rizoto so syrom · zaplatíš 2,00 €** — Bistro Urbánkova 2
> Spolu 4,40 € → 1× dotácia, vrátia 2,40 € · Odhad AI: ~14 g bielkovín · Návrh (Draft) · ceny z webu TUKE (Merané)

- Udalosti sú na všetky dni dopredu, na ktoré TUKE zverejnila lístok (max. 5).
- Zmena preferencií alebo lístka → pri ďalšom obnovení kalendára sa udalosť **prepíše** (nevznikne duplikát).
- Ak už študent v daný deň nákup potvrdil, namiesto návrhu uvidí „Obed kúpený · 4,30 € → 1× dotácia“.
- Je to **iba návrh**: do evidencie (ledger) sa nič nezapíše bez potvrdenia v appke (spec kap. 7).
- Peniaze počíta existujúci optimalizátor (`Decimal`), nie AI. Diera v pásmach sa nehádá (non-ideal A).

### Technicky

| Časť | Detail |
|---|---|
| Odkaz pre prihláseného | `GET /api/me/calendar` → `url`, `webcal` (pridanie jedným klikom), `download` (.ics súbor) |
| Kalendár | `GET /api/calendar/<token>.ics` — verejný (kalendár sa nevie prihlásiť), chránený podpísaným tokenom |
| Token | HMAC-SHA256 z ID používateľa; **bez zmeny databázy**. Zlý / podvrhnutý token → 404 |
| Kľúč | `CALENDAR_SECRET` v `.env`, inak sa vygeneruje do `data/calendar_secret` (gitignored) |
| Výkon | návrh na deň sa prepočíta najviac raz za hodinu (cache v pamäti); prvé stiahnutie ~0,3 s |
| Formát | iCalendar (RFC 5545) písaný ručne, bez novej knižnice; overené parserom `icalendar` |
| Kód | `jedalen/services/calendar.py`, endpointy v `jedalen/api/routes.py` |
| Testy | `tests/test_calendar.py` (14 testov: token, formát, demo scenár 4,30 € → 1,90 €, diera v pásmach, …) |
| Frontend | panel „Obedy v kalendári“ v ľavom stĺpci — `static/js/views/calendar.js` (`profile.js` nezmenený) |

### Nastavenia

| Premenná | Predvolené | Význam |
|---|---|---|
| `PUBLIC_URL` | adresa z požiadavky | verejná adresa appky, ktorá sa dáva do odkazov na kalendár |
| `CALENDAR_SECRET` | vygeneruje sa | kľúč na podpis odkazov (zmena = všetky staré odkazy prestanú platiť) |
| `CALENDAR_LUNCH` | `11:30` | čas obeda v kalendári |

---

## 3. Verejná adresa cez Cloudflare tunel (nasadenie A)

Google kalendár si odkaz sťahuje zo svojich serverov, takže appka musí byť dostupná z internetu.
Rýchle riešenie bez servera: **Cloudflare Quick Tunnel** beží ako Docker kontajner vedľa appky a dá jej
verejnú HTTPS adresu `https://<náhodné-slová>.trycloudflare.com`. Nič sa neinštaluje, netreba účet.

### Spustenie (už beží)

```powershell
docker run -d --name dotacka-tunnel --network dotacka_default --restart unless-stopped `
  cloudflare/cloudflared:latest tunnel --no-autoupdate --url http://app:8000
docker logs dotacka-tunnel 2>&1 | Select-String trycloudflare.com   # zistí verejnú adresu
```

Adresu daj do `.env` ako `PUBLIC_URL=https://….trycloudflare.com` a aplikuj:
`docker compose up -d app`.

### Ovládanie

```powershell
docker stop dotacka-tunnel     # vypnúť verejný prístup
docker start dotacka-tunnel    # zapnúť (POZOR: nová adresa -> uprav PUBLIC_URL a `docker compose up -d app`)
docker rm -f dotacka-tunnel    # zmazať tunel úplne
```

### Obmedzenia

- Funguje, iba keď je PC zapnutý a beží Docker.
- **Pri každom reštarte tunela je nová adresa** → staré odkazy na kalendár prestanú fungovať a treba si
  kalendár pridať znova. Na demo to stačí, na trvalú prevádzku nie (pozri bod 5).
- Adresu zdieľaj iba s tímom a porotou: ktokoľvek s ňou môže spúšťať AI odporúčania na náš API kľúč
  a prepínať demo výpadok webu (`/api/demo/offline`).

---

## 4. Ako to vyskúšať

1. Otvor verejnú adresu (alebo `http://localhost:8000`), prihlás sa / zaregistruj.
2. V ľavom stĺpci pod preferenciami je panel **„Obedy v kalendári“**.
3. **Google kalendár:** klikni „Kopírovať odkaz“ → calendar.google.com → Ďalšie kalendáre → **+** →
   **Z webovej adresy** → vlož odkaz. Google obnovuje odoberané kalendáre raz za niekoľko hodín.
4. **iPhone / Mac / Outlook:** „Pridať do kalendára“.
5. **Bez kalendára:** „Stiahnuť .ics“ a otvor súbor (aj v Poznámkovom bloku vidno `SUMMARY:Obed: …`).
6. Zmeň preferencie (napr. Vegetarián) a stiahni znova → iné obedy.
7. Stav rannej prípravy: `/healthz`.

Testy (bežia aj bez lokálneho `uv`, v kontajneri):

```powershell
docker compose run --rm --no-deps -v "${PWD}/jedalen:/app/jedalen" -v "${PWD}/tests:/app/tests" `
  -v "${PWD}/database:/app/database" -e TEST_DATABASE_URL=postgresql://dotacka:dotacka@db:5432/dotacka_test `
  app uv run --with pytest pytest -q
```

---

## 5. Čo ďalej

Zoradené podľa prínosu pre demo; pri každom je, koho oblasť sa to týka.

| # | Čo | Prečo | Oblasť |
|---|---|---|---|
| 1 | **Karta „Dnes pre teba“** hore na lístku: najlepší návrh podľa profilu + tlačidlo „Beriem to“ (naplní košík ako Draft) | z 2 klikov na 1 — merateľné zlepšenie Hassle Receipt (spec kap. 9); backend už existuje (`/api/recommend`) | frontend (Peter) |
| 2 | **Testy demo scenára a non-ideal A, D, F, G cez košík** | CLAUDE.md test demo scenára (3,80 + 0,50 → 4,30 → 1,90 €) vyžaduje; kvalita kódu je 25 % hodnotenia | iba `tests/`, nikomu nezasahuje |
| 3 | **Trvalé nasadenie na VPS** (nasadenie B): `git clone`, `.env`, `docker compose up -d --build` + Caddy pre HTTPS, `COOKIE_SECURE=true`, silné `POSTGRES_PASSWORD`, `DEMO_MODE=false`, pevný `PUBLIC_URL` | stála adresa → odkazy na kalendár prestanú „expirovať“; postup je v `README.md` | tím (rozhodnutie o serveri) |
| 4 | **Meraný Hassle Receipt**: skript, ktorý prejde demo scenár proti bežiacej appke a zmeria kroky a čas | hodnotenie „Evidence“ (20 %) chce čísla, nie odhady | nový `scripts/`, nikomu nezasahuje |
| 5 | **„Kúpil si včerajší návrh?“** pri ďalšom otvorení appky — jedno ťuknutie Áno / Nie | evidencia ostane presná bez toho, aby si študent musel pamätať potvrdiť nákup | frontend + `/api/purchase` |
| 6 | **Push notifikácia ~10:45** (PWA + service worker) | appku netreba ani otvárať, ani mať kalendár | väčšia práca, až nakoniec |

### Známe drobnosti

- `uv` nie je na každom PC — testy a linter sa dajú spustiť v Docker kontajneri (príkaz vyššie).
- `ruff check` hlási staršie upozornenia v pôvodnom kóde (poradie importov, `Depends` v defaultoch,
  `re.I`); nové moduly sú čisté.
