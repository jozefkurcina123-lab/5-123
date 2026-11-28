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
| Frontend | panel „Obedy v kalendári“ **navrchu Profilu** (pred preferenciami) — `static/js/views/calendar.js` |
| Tlačidlá podľa zariadenia | Android / počítač: **„Pridať do Google Kalendára“** (`calendar.google.com/calendar/render?cid=webcal://…` — odber, Google ho sám obnovuje); iPhone / Mac: `webcal://` (Apple Kalendár, Outlook). Druhá možnosť je pod hlavným tlačidlom, stiahnutie `.ics` a kopírovanie odkazu pod „Iné možnosti“. Predtým bolo jediné tlačidlo `webcal://`, ktoré **Android Chrome ignoruje** — ťuknutie nerobilo nič. |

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

## 5. Mobilné rozhranie

Na telefóne (šírka do 880 px) vyzerá appka ako natívna aplikácia; **desktop je nezmenený**.

- **Dolná navigácia** s ikonami: Lístok · AI návrh · Report · Profil. Každá záložka ukáže iba svoje panely
  (predtým bolo treba prescrollovať ~1 700 px košíka a preferencií, kým začal lístok).
- **Lístok sa scrolluje ako celá stránka** — žiadne okienka jedální so scrollom vo vnútri.
- **Košík**: plávajúca lišta nad navigáciou („2 položky · zaplatíš 1,90 €“), ťuknutie vysunie košík zdola.
- Profil na mobile = Petrova stránka profilu + preferencie + kalendár obedov.
- Väčšie dotykové plochy, 16px písmo vo formulároch (iOS nezoomuje), „Pridať na plochu“ (`static/manifest.webmanifest`).

| | |
|---|---|
| Kód | `static/js/views/mobile.js` (lišta a vysúvací košík), mobilný blok na konci `static/css/app.css` |
| Smerovanie | `static/js/main.js` nastavuje `body[data-page]`, CSS podľa toho ukazuje panely |

### Jednoduchý vzhľad (desktop aj mobil)

Cieľ: appka robí veľa, ale na očiach je len to, čo študent potrebuje každý deň. **Žiadna funkcia nezmizla.**

| Pred | Po |
|---|---|
| Preferencie (14 alergénov, diéta, …) a kalendár stále v ľavom stĺpci | iba v **Profile**; na hlavnej obrazovke jeden riadok „Tvoj profil: Vegetarián · max 6 € · bez polievok · Upraviť“ |
| 7 čipov, výber jedálne a stupeň dotácie naraz | 4 čipy + veľké tlačidlo; jedáleň a stupeň pod „+ Viac možností“ |
| „Pondelok 30.11.2026“ | „Dnes“ / „Zajtra“ / „St 2. 12.“ (celý názov v tooltipe) |
| stav dát na dvoch riadkoch | jeden tichý riadok „● Aktuálne ceny · 18:59 · kcal a bielkoviny: odhad AI“ |
| všetky jedlá rovnako výrazné | jedlá mimo profilu (mäso pre vegetariána, vynechané polievky) **stlmené** — stále sa dajú pridať |
| prázdny deň: „Nákupy 30. 11. (zatiaľ nič)“ | len odkaz „+ Pridať nákup mimo lístka“ |

Kód: `static/js/views/summary.js` (súhrn profilu), `static/js/views/menu.js` (dni, stav, stlmenie),
`static/index.html` (AI formulár), blok „jednoduchý vzhľad“ na konci `static/css/app.css`.

---

## 5b. Automatické plánovanie obedov (Plán na týždeň)

> **Kalendár ide ruka v ruke s plánom.** Tlačidlá „Pridať do kalendára“ sú v paneli plánu (pod dňami) a ukážu
> sa iba so zapnutým plánom. Vypnutý plán = prázdny kalendár; zapnutý = schválené obedy (a kúpené dni ako
> „Obed kúpený“). Samostatný panel kalendára v Profile aj „živé návrhy“, ktoré sa prepočítavali každú hodinu,
> sú preč. Kto mal kalendár pridaný predtým, nemusí nič meniť — odkaz ostáva rovnaký.

**Pre študenta:** v paneli **„Plán na týždeň“** (desktop: ľavý stĺpec pod AI formulárom; mobil: záložka
**AI návrh**) si vyberie režim:

| Režim | Čo sa deje |
|---|---|
| **Vypnuté** | ako doteraz — kalendár ukazuje živé návrhy, ktoré sa prepočítavajú |
| **Ja schválim** | appka na každý deň s lístkom (až 5 dní) vyskladá obed podľa preferencií a **obľúbených jedální**; pri dni ✓ schváliť · ⟳ iný návrh · ✕ v ten deň nie; „Schváliť všetko“. **Do kalendára idú iba schválené dni.** |
| **Automaticky** | návrhy sa schvália samé a idú rovno do kalendára; študent nemusí robiť nič (vymeniť / vynechať deň môže stále, vynechaný deň ostane vynechaný) |

- **Uložený plán je stály** — po schválení sa sám nemení (živý návrh sa prepočítava každú hodinu).
- Zmena preferencií zahodí iba **neschválené** návrhy (vyskladajú sa nanovo); schválené dni ostanú.
- **Plán nie je nákup.** TUKE nemá objednávanie vopred pre študentov (podľa dokumentu TUKE o dotáciách je
  výber vopred cez `jedalen.tuke.sk/objednavky` len pre doktorandov vo výdajniach) — študent v jedálni pípne
  kartu a nákup potvrdí v appke. Evidencia a mesačný report teda ostávajú pravdivé.

| | |
|---|---|
| API | `GET /api/plan`, `POST /api/plan/{deň}/approve|swap|skip`, `POST /api/plan/approve-all`; režim = `auto_plan` v `PUT /api/me/preferences` |
| Backend | `jedalen/services/planning.py` (`PlanService`, rovnaký optimalizátor ako AI návrh), kalendár `CalendarService._planned_events` |
| Databáza | schéma **v7**: `preferences.auto_plan` + tabuľka `meal_plan` — **migruje sa sama** (Martinove `MIGRATIONS`), netreba `down -v` |
| Frontend | `static/js/views/plan.js`, panel `#planPanel`; `profile.js` len zachová `auto_plan` pri uložení formulára |
| Testy | `tests/test_planning.py` (režimy, stály plán, schválenie/výmena/vynechanie, kalendár), `tests/test_database.py` (migrácia v6→v7, plán v centoch) |

---

## 6. Doplnené medzery zo zadania

### Non-ideal D: položka bez ceny (spec kap. 8)

Parser predtým položku bez ceny ticho zahodil. Teraz ju uloží do `canteen.unpriced`, do výpočtov sa nedostane
(nedá sa pridať do košíka ani do návrhu) a appka upozorní:

- v okienku jedálne: „1 položka bez ceny (…) - nezapočítané, over v pokladni.“
- v AI návrhu (a teda aj v kalendári) ako oznam pri návrhoch.

Kód: `jedalen/menu/parser.py` (`unpriced_warning`), `jedalen/services/recommend.py`, `static/js/views/menu.js`.

### Oprava: optimalizátor mohol „dorovnať“ prah PET fľašou (non-ideal F)

Optimalizátor vynechával iba obaly; **zálohovanú PET fľašu rátal do súčtu ako jedlo**. Pri PET za 0,40 € bol jeho
*najlepší* návrh „rizoto 3,80 € + Kofola PET = 4,20 € → 1 dotácia“ — v skutočnosti bez dotácie
(CLAUDE.md pravidlo 3). Teraz optimalizátor nepoužije nič, čo sa do dotácie nepočíta
(`jedalen/planner/optimizer.py`, test `test_optimizer_never_reaches_threshold_with_pet_bottle`).

### Testy demo scenára a non-ideal prípadov — `tests/test_nonideal.py`

Cez skutočný košík a optimalizátor (bez DB a AI, dotovateľnosť podľa skutočného pravidla TUKE):

| Test | Čo overuje |
|---|---|
| demo scenár (spec kap. 12) | 3,80 € → „Si 0,40 € pod hranicou“ → tip „Puding“ → 4,30 € → 1 dotácia, **zaplatí 1,90 €**; optimalizátor sám nájde rovnakú kombináciu |
| A — diera v pásmach | 16,00 € → nehádá (`pay = None`), 2 varianty: 3 dotácie / 4 dotácie (+0,80 €) |
| D — bez ceny | parser položku vynechá, upozornenie s názvom a jedálňou |
| E — mesačný limit | varovanie „Mesačný limit dotácií (40) je vyčerpaný“ |
| F — obal / PET | PET nezdvihne súčet nad 4,20 €, nie je v tipoch ani v optimalizátore |
| G — rozpočet < 4,20 € | plán bez dotácie + presné varovanie |
| naprieč prevádzkami | 0,50 € z bufetu + 3,80 € obed = 1 dotácia |

### Meraný Hassle Receipt (spec kap. 9) — `scripts/hassle_receipt.py`

Skript prejde tok „otvor appku → Vyskladaj mi jedlo → do košíka“ proti bežiacej appke s demo profilom
z kap. 12 a výsledok zapíše do [`docs/hassle-receipt.md`](hassle-receipt.md):

```powershell
python scripts/hassle_receipt.py --out docs/hassle-receipt.md          # lokálne
python scripts/hassle_receipt.py https://….trycloudflare.com            # verejná adresa
```

Posledné meranie: **8 454** kombinácií, ktoré by študent musel prepočítať, → **0**; čakanie na výpočet
**0,08 s**; **2** kliky v appke, **0** s kalendárom. Stĺpec „Pred“ ostáva odhad zo špecifikácie a je tak označený.

---

## 7. Sledovanie kalórií a makier

**Pre študenta:** appka sama sčítava, čo zjedol — bez ručného zapisovania. Zjedené = jedlá z nákupov
potvrdených tlačidlom **„Pridať nákup“**, makrá sú **Odhad AI** (rovnaké ako pri jedlách v lístku).

- **Dnes zjedené:** kcal a bielkoviny voči cieľu z profilu (pásik), k tomu **sacharidy (z toho cukry), tuky,
  vláknina a soľ** (soľ nad 5 g/deň je zvýraznená podľa odporúčania WHO; pri cukroch varovanie nie je, lebo odhad
  zahŕňa aj prirodzené cukry z ovocia a mlieka)
  a pásik **zloženia energie** (koľko % kcal je z bielkovín / sacharidov / tukov); čo je v košíku, je vidno ako
  „+640 v košíku“ ešte **pred** nákupom → študent vie, či ním dorovná cieľ bielkovín.
- **Posledných 7 dní:** stĺpce kcal po dňoch + priemer (iba dni, keď niečo kúpil cez appku).
- **„Čo som dnes zjedol“:** rozbaľovací zoznam jedál s kcal a bielkovinami.
- Bez cieľa v profile ukáže odkaz „Nastav si cieľ kalórií a bielkovín“.
- Kde: desktop — ľavý stĺpec pod AI formulárom; mobil — záložka **Report** nad mesačným reportom.

**Makrá v celej appke:** AI odhaduje na porciu kcal, bielkoviny (B), sacharidy (S), tuky (T), vlákninu, cukry a soľ.
V lístku a v návrhoch skrátene „~650 kcal · B 15 · S 90 · T 25 g“ (legenda v tooltipe), v kalendári celé.
**Kontrola energie:** kcal musia sedieť s 4·B + 4·S + 9·T + 2·vláknina (tolerancia 30 % + 40 kcal); keď AI vráti
čísla, ktoré si odporujú (alebo viac cukrov ako sacharidov), odhad sa označí „nízka istota“ (`energy_consistent` v `jedalen/ai/annotator.py`).
Cache anotácií je preto `data/annotations_cache_v4.json` — po nasadení sa lístok raz nanovo oanotuje
(ranná príprava to spraví sama, ~5 s pre 5 dní; z prvých 173 jedál malo nízku istotu jediné).

**Čo sa nepočíta (a appka to povie):** jedlo bez odhadu AI (non-ideal C — nehádame), ručne zadané nákupy
mimo lístka (nemajú názov jedla) a nákupy, ktoré si používateľ z evidencie zmazal.

| | |
|---|---|
| API | `GET /api/nutrition?date=YYYY-MM-DD` (prihlásený) → `today`, `week` (7 dní), `average`, `targets`; zlý dátum → 422 |
| Backend | `jedalen/services/nutrition.py` (`summarize` je čistá funkcia), čítanie `LedgerRepository.eaten()` v `database/repositories/ledger.py` |
| Databáza | **bez zmeny schémy** — číta `basket.items_json` existujúcich nákupov |
| Frontend | `static/js/views/nutrition.js`, panel `#nutritionPanel`, udalosť `ANNOTATED` (odhad z košíka po dobehnutí AI) |
| Testy | `tests/test_nutrition.py` (súčty, neznáme makrá, týždeň, priemer), `test_eaten_lists_confirmed_basket_items_only` v `tests/test_database.py` |

---

## 8. Čo ďalej

Zoradené podľa prínosu pre demo; pri každom je, koho oblasť sa to týka.

| # | Čo | Prečo | Oblasť |
|---|---|---|---|
| 1 | **Karta „Dnes pre teba“** hore na lístku: najlepší návrh podľa profilu + tlačidlo „Beriem to“ (naplní košík ako Draft) | z 2 klikov na 1 — merateľné zlepšenie Hassle Receipt (spec kap. 9); backend už existuje (`/api/recommend`) | frontend (Peter) |
| 2 | **Trvalé nasadenie na VPS** (nasadenie B): `git clone`, `.env`, `docker compose up -d --build` + Caddy pre HTTPS, `COOKIE_SECURE=true`, silné `POSTGRES_PASSWORD`, `DEMO_MODE=false`, pevný `PUBLIC_URL` | stála adresa → odkazy na kalendár prestanú „expirovať“; postup je v `README.md` | tím (rozhodnutie o serveri) |
| 3 | **„Kúpil si včerajší návrh?“** pri ďalšom otvorení appky — jedno ťuknutie Áno / Nie | evidencia ostane presná bez toho, aby si študent musel pamätať potvrdiť nákup | frontend + `/api/purchase` |
| 4 | **Push notifikácia ~10:45** (PWA + service worker) | appku netreba ani otvárať, ani mať kalendár | väčšia práca, až nakoniec |

### Polish (bez nových funkcií)

- Prejsť demo scenár z kap. 12 krok po kroku na mobile aj desktope a opraviť, čo drhne — presne to uvidí porota.
- Prvé otvorenie dňa: ukázať ceny hneď a makrá doplniť, keď dobehne AI (dnes len spinner).
- Zjednotiť prázdne stavy a chybové hlášky.
- Desktop: okienka jedální sú teraz nižšie (ľavý stĺpec je kratší) — zvážiť vyšší lístok alebo 2 stĺpce.

### Známe drobnosti

- Po zmene schémy databázy (napr. v5 z profilu) treba lokálne `docker compose down -v` a `docker compose up -d --build`
  — zmaže lokálnu databázu, demo dáta sa vrátia samé; potom `docker start dotacka-tunnel`.
- `uv` nie je na každom PC — testy a linter sa dajú spustiť v Docker kontajneri (príkaz vyššie).
- `ruff check` hlási staršie upozornenia v pôvodnom kóde (poradie importov, `Depends` v defaultoch,
  `re.I`); nové moduly sú čisté.
