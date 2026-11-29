# HACKATHON — CHALLENGE 5: MAKE IT DISAPPEAR

**AI asistent pre jedáleň TUKE — automatické skladanie jedál a maximalizácia študentskej dotácie**

> Verzia: 2.0 (Hackathon Scope) · Doména: osobný život / študentské stravovanie · Dátový zdroj: verejný jedálny lístok jedalen.tuke.sk + pravidlá dotácie TUKE

> **Jednou vetou (Value Proposition)**
> Študent dnes pri každom obede ručne sčítava ceny z jedálneho lístka a odhaduje, či sa dostane nad hranicu dotácie — asistent to spraví za neho v dvoch kliknutiach a ešte mu povie, čo si má pridať, aby dotáciu nezmeškal.

## 1. Problém: jedna osoba, jeden trigger, jedna úloha

| Položka | Definícia |
| --- | --- |
| **Osoba** | Študent TUKE s nárokom na dotáciu, ktorý sa stravuje v jedálni 3–5× týždenne. |
| **Trigger** | Otvorí jedalen.tuke.sk (alebo mobilnú aplikáciu) pár minút pred obedom a musí sa rýchlo rozhodnúť. |
| **Úloha (Hassle)** | Z dennej ponuky vybrať kombináciu jedál tak, aby denný súčet prekročil prah dotácie, sedel do rozpočtu a zodpovedal preferenciám (vegetarián, proteín, bez polievok). |
| **Dnešný stav** | Ceny sú v lístku roztrúsené, prahy dotácie (4,20 € / 8,40 € / 12,60 € ...) si študent pamätá len približne, sčítava spamäti, makrá a kalórie nemá nikde. |
| **Následok** | Buď zaplatí viac bez dotácie (skončí napr. na 4,10 €), alebo naopak preplatí jedlo, ktoré nechcel — len aby „trafil" hranicu. |

## 2. Pravidlá dotácie (vstup pre logiku)

Dotácia sa poskytuje na nákup v jeden deň v stravovacích prevádzkach TUKE, na varené jedlá a občerstvenie označené zelenou cenovkou. Nevzťahuje sa na obalový materiál a zálohované PET fľaše. Sumy za celý deň sa sčítajú naprieč všetkými prevádzkami (jedálne Němcovej 1, Jedlíkova 7, Prešov, bistrá Urbánkova 2 a ďalšie).

| # | Denná útrata | Počet dotácií | Hodnota dotácie |
| --- | --- | --- | --- |
| **1** | 4,20 – 8,39 € | 1 | 2,40 € |
| **2** | 8,40 – 12,59 € | 2 | 4,80 € |
| **3** | 12,60 – 15,59 € | 3 | 7,20 € |
| **4** | 16,80 – 20,59 € | 4 | 9,60 € |
| **5** | 21,00 – 25,19 € | 5 | 12,00 € |
| **6** | 25,20 – 29,39 € | 6 | 14,40 € |
| **7** | 29,40 – 33,59 € | 7 | 16,80 € |
| **8** | 33,60 € a viac | 8 | 19,20 € |

### Odvodené pravidlá, ktoré musí aplikácia poznať

- **Pod 4,20 € = žiadna dotácia:** Najdrahšia chyba študenta (napr. pri útrate 4,10 € príde o 2,40 € dotáciu).
- **Diery v pásmach:** Rozsahy 15,60 – 16,79 € a 20,60 – 20,99 € nie sú v tabuľke definované → aplikácia musí upozorniť a nehádať (viď kap. 8, Non-ideal case A).
- **Maximálny mesačný potenciál:** Počet pracovných dní × 2 dotácie × 2,40 € (napr. 20 pracovných dní → 40 dotácií → 96,00 €).
- **Stav pripísania dotácie:** Dotácia sa pripisuje po polnočnom reporte za celý deň (pri údržbe do 48 h) → aplikácia rozlišuje „očakávanú" vs. „pripísanú" dotáciu.
- **Rozdielna efektivita prírastku:** Z 8,39 € stačí +0,01 € (zisk +2,40 €), z 12,59 € treba +0,01 €, ale zo 15,59 € treba až +1,21 € (do 16,80 €).

## 3. Rozsah prototypu (čo musí byť funkčné na deme)

### 3.1 Profil používateľa (zjednodušený pre hackathon)

- **Prepínač predvolených profilov:** Namiesto zdĺhavej registrácie a správy hesiel aplikácia ponúka okamžité prepnutie profilov (napr. Študent A: Vegetarián / High-protein, Študent B: Bez obmedzení) uložených v SQLite / session_state.
- **Trvalé preferencie:** Nastavujú sa raz v profile a automaticky sa aplikujú pri každom odporúčaní.

### 3.2 Preferencie študenta

| Preferencia | Typ | Ako ju aplikácia použije |
| --- | --- | --- |
| **Vegetarián / vegán / mäso** | enum | Tvrdý filter položiek |
| **„Veľa bielkovín"** | min. g proteínu / deň | Optimalizácia + nutričné skóre |
| **„Nemám rád polievky"** | bool / zoznam typov | Vylúčenie typu položky |
| **Denný rozpočet** | € (min/max) | Tvrdé ohraničenie kombinácie |
| **„Chcem všetko v jednom jedle"** | bool | Penalizácia za viac položiek v košíku |
| **Alergény / neznášanlivosť** | zoznam | Tvrdý filter + varovanie |
| **Cieľ kalórií** | kcal / deň | Mäkký (soft) cieľ v optimalizácii |

### 3.3 Denný asistent a prehľady

- **Prehľad denného menu:** Načíta aktuálne menu, zobrazí cenu, typ jedla, vegetariánsky status, odhad bielkovín a kalórií (kcal).
- **Interaktívny košík:** Zobrazí vybrané položky, denný súčet, počet dotácií, ich hodnotu a reálny doplatok študenta.
- **Live upozornenia na prah:** Napr. „Si 0,40 € pod hranicou 4,20 € — bez dotácie." alebo „Pridaj čokoľvek za 0,01 € a získaš +2,40 €."
- **„Nájdi najlepšiu kombináciu":** Deterministický optimalizátor vráti top 3 kandidátov (najnižší doplatok / najviac bielkovín / najbližšie k rozpočtu).
- **Sledovanie denného súčtu naprieč prevádzkami:** Eviduje aj už uskutočnené nákupy z bistra či inej jedálne TUKE v daný deň.
- **Mesačný report (Seed + Live dáta):** Porovnanie maximálneho potenciálu (pracovné dni × 2 × 2,40 €) vs. získané dotácie a nevyužitý potenciál v €.

## 4. Technologický stack

- **Rýchla verzia (odporúčaná na hackathon):** Python + Streamlit (UI aj logika v jednom projekte, rýchle spustenie cez `streamlit run app.py`) + BeautifulSoup4 na scraping.
- **Alternatívna verzia (oddelený front/back):** FastAPI backend + Next.js / React + Tailwind CSS frontend.
- **AI vrstva:** API so Structured Outputs → striktný JSON, ktorý nerozbije aplikáciu.
- **Optimalizátor:** Čistý Python s modulom `decimal.Decimal` (žiadne AI v matematických výpočtoch!).
- **Úložisko dát:** `menu_cache.json` (posledná kópia menu s časovou pečiatkou) + SQLite (profily, preferencie, história nákupov, seed dáta pre report).

## 5. Architektúra a tok spracovania

- **Krok 1 — Live scraping + záloha:** Skript stiahne denné menu z verejnej časti jedalen.tuke.sk. Každé úspešné stiahnutie sa uloží do `menu_cache.json` s časovou pečiatkou.
- **Krok 2 — AI obohatenie lístka (Batch):** Všetky názvy jedál sa pošlú v jednom API volaní so structured output. AI vráti: `is_vegetarian`, `type` (polievka / hlavné / doplnok / občerstvenie), `protein_g`, `kcal`, `allergens[]`, `is_subsidy_eligible`, `confidence` (0–1).
- **Krok 3 — Cache výsledkov:** AI anotácie sa uložia, aby zmena filtrov v UI bola okamžitá bez čakania na API.
- **Krok 4 — Filtrovanie podľa profilu:** Aplikujú sa tvrdé filtre (alergény, vegetarián, typ jedla) a mäkké preferencie (kalórie, proteín).
- **Krok 5 — Deterministický optimalizátor dotácie:** Počíta ceny a prahy presne v Pythone pomocou typu `Decimal`, aby nevznikali chyby zaokrúhľovania v centoch.
- **Krok 6 — Výstup a ľudská kontrola:** Návrh košíka je označený ako Draft, nutričné hodnoty ako „odhad AI" s mierou istoty a výpočet dotácie ako Simulácia.
- **Krok 7 — Potvrdenie používateľom:** Tlačidlo vygeneruje finálny zoznam položiek na preklikanie + kompletný explain log (viď kap. 7).
- **Krok 8 — Report a denná história:** Zápis simulovanej objednávky do SQLite, aktualizácia denného súčtu a mesačného reportu.

## 6. Optimalizátor: ako počítať „najlepšiu" kombináciu

Keďže denné menu obsahuje typicky ≤ 15 položiek, prehľadávanie podmnožín (kombinácií 1 až 3 položiek) je výpočtovo okamžité a exaktné:

1. **Súčet a tvrdé obmedzenia:** Súčet cien dotovateľných položiek (`Decimal`), overenie rozpočtu, alergénov a zakázaných typov.
2. **Priradenie pásma dotácie:** Určenie počtu dotácií a ich hodnoty (násobky 2,40 €) podľa tabuľky v kap. 2.
3. **Efektívna cena pre študenta:** Výpočet reálneho doplatku: `Efektívna cena = Celková cena − Hodnota dotácie`.
4. **Viackriteriálne skóre:** `Skóre = w1·(efektívna cena, min.) + w2·(proteín, max.) + w3·|kcal − cieľ| + w4·(počet položiek, ak je zapnuté „všetko v jednom")`.
5. **Heuristika „tesne nad prahom":** Preferenčné zvýhodnenie kombinácií, ktoré prekročia prah o minimum (napr. 4,20 – 4,50 € alebo 8,40 – 8,70 €) — najvyšší pomer dotácia / doplatok.
6. **Výstup Top 3 varianty:** Zobrazenie troch najlepších kombinácií s jasným zdôvodnením (napr. „Pridaním šalátu za 0,60 € získaš 2. dotáciu 2,40 € a ušetríš 1,80 €").
7. **Detekcia diery v pásme:** Ak súčet padne do 15,60 – 16,79 € alebo 20,60 – 20,99 €, variant sa neoznačí ako štandardný, ale spustí varovanie (Non-ideal case A).

## 7. Vysvetliteľnosť (Explainability) a ľudská kontrola

Každé odporúčanie obsahuje rozbaľovací panel „Prečo tento výber?", ktorý transparentne uvádza:

- **Zdroj cien:** Ktoré položky a ceny boli načítané z webu (s presným časom scrapingu).
- **Výpočet pásma:** Denný súčet, priradené pásmo dotácie a vzorec: `Počet dotácií × 2,40 € = Hodnota dotácie`.
- **Tip na ďalší prah:** Koľko eur presne chýba do nasledujúceho pásma a aká položka z menu ho dokáže dorovnať.
- **Rozlíšenie pôvodu dát:** Merané (cena z webu TUKE) / Odhadnuté (AI makrá + miera istoty 0–1) / Simulované (očakávaný dopad na dotáciu).
- **Zamietnuté alternatívy:** Prečo niektoré jedlá neboli navrhnuté (napr. „vylúčené: obsahuje alergén mlieko" alebo „nespĺňa limit bielkovín").
- **Povinné označenia v UI:** Návrh (Draft) · Simulácia · Odhad AI (istota 0,85) · Dotácia očakávaná (pripíše sa po polnočnom reporte).

## 8. Non-ideal prípady (povinná požiadavka challenge)

| # | Scenár | Reakcia prototypu |
| --- | --- | --- |
| **A** | Denný súčet padne do diery v pásmach (15,60 – 16,79 €; 20,60 – 20,99 €) | Neháda. Zobrazí „Pásmo nie je v pravidlách definované — navrhujeme upraviť na 12,60 – 15,59 € alebo 16,80 €+" a ponúkne 2 bezpečné varianty. |
| **B** | Web jedálne nedostupný / zmenená HTML štruktúra | Načíta `menu_cache.json`, v UI zobrazí žltý banner „Live načítanie zlyhalo — používam uložené dáta z [čas]". |
| **C** | AI vráti nevalidný JSON / nízku istotu | Fallback parser + položka označená „neznáme makrá"; optimalizátor ju použije len cez cenu, nie cez nutričné skóre. |
| **D** | Chýba cena niektorej položky | Položka sa nezapočíta do optimalizácie, aplikácia upozorní „1 položka bez ceny — over v pokladni". |
| **E** | Študent vyčerpal mesačný limit (pracovné dni × 2) | V mesačnom reporte zobrazí upozornenie „Mesačný limit dotácií vyčerpaný". |
| **F** | Výber nedotovateľnej položky (obal, zálohovaná PET) | Vylúči ju z dotovateľného základu a v explain logu vysvetlí prečo. |
| **G** | Rozpočet nižší než minimum pre dotáciu (< 4,20 €) | Vráti návrh bez dotácie + varovanie „S týmto rozpočtom nedosiahneš hranicu 4,20 € pre dotáciu". |

## 9. Hassle Receipt (Pred vs. Po)

| Metrika | Pred (manuálne) | Po (s asistentom) | Druh údaju |
| --- | --- | --- | --- |
| **Počet kliknutí** | ~12 (listovanie, sčítavanie, kontrola prahu) | 2 (uložené preferencie → „nájdi kombináciu") | Odhadnuté z testovania |
| **Aktívny čas** | ~4 min | ~15 s | Simulované (stopky na 3 testoch) |
| **Ručné prepočty** | 5–8 sčítaní z hlavy | 0 (deterministický výpočet `Decimal`) | Merané na prototype |
| **Handovery** | Žiadne, ale vysoká chybovosť | 0, s kompletným explain logom | Merané na prototype |
| **Korekcie / chyby** | Preplatenie alebo strata dotácie o pár centov | 0 (heuristika „tesne nad prahom") | Simulované |
| **Riziko nedosiahnutia 4,20 €** | Vysoké (chyba v pamäťovom súčte) | 0 (live varovanie pred potvrdením) | Simulované |

## 10. Dátový model (SQLite, minimálny)

- **`user`:** (`id`, `name`, `created_at`) — predvolené demo profily študentov.
- **`preferences`:** (`user_id`, `diet`, `dislikes`, `min_protein_g`, `max_budget`, `one_meal_only`, `allergens`, `kcal_target`)
- **`dish`:** (`id`, `date`, `canteen`, `name`, `price`, `type`, `is_vegetarian`, `protein_g`, `kcal`, `allergens`, `is_eligible`, `confidence`)
- **`menu_snapshot`:** (`id`, `date`, `scraped_at`, `raw_hash`, `status`) — pre cache fallback a detekciu zmeny štruktúry.
- **`basket`:** (`id`, `user_id`, `date`, `items_json`, `total_price`, `subsidy_count`, `subsidy_value`, `status`)
- **`ledger`:** (`id`, `user_id`, `date`, `amount`, `canteen`, `is_eligible`) — evidencia denného súčtu naprieč prevádzkami.

## 11. Obrazovky UI

1. **Výber profilu a preferencií:** Prepínač demo profilu + nastavenie diéty, min. proteínu, „bez polievok", rozpočtu, „všetko v jednom" a alergénov.
2. **Denné menu:** Karty jedál s cenou, typom, odhadom bielkovín a kalórií, indikátorom dotovateľnosti a checkboxom výberu.
3. **Košík + simulátor dotácie:** Denný súčet (vrátane iných prevádzok), pásmo, počet dotácií, hodnota dotácie, doplatok a tip na ďalší prah.
4. **Optimalizátor (Top 3):** Tri najlepšie kombinácie s rozbaľovacím panelom „Prečo tento výber?".
5. **Mesačný report:** Prehľad využitých vs. maximálnych dotácií (pracovné dni × 2 × 2,40 €), graf a nevyužitý potenciál v €.
6. **Stav dát (Status bar):** Banner s časom posledného scrapu a indikátorom live / cache režimu.

## 12. Demo scenár (3 minúty)

| Čas | Krok prezentácie | Čo porota uvidí na obrazovke |
| --- | --- | --- |
| **0:00** | Nastavenie profilu | Zvolený profil: Vegetarián, min. 35 g proteínu, bez polievok, rozpočet max 6 €, „všetko v jednom". |
| **0:40** | Live dáta + AI anotácie | Načítané dnešné menu TUKE; pri makrách svieti viditeľné označenie „Odhad AI" s mierou istoty. |
| **1:20** | Manuálny výber pod limitom | Študent klikne 1 hlavné jedlo za 3,80 € → košík zobrazí varovanie: „0,40 € pod hranicou 4,20 €, dotácia 0 €". |
| **1:50** | Optimalizácia v 1 kliknutí | Klik na „Nájdi najlepšiu kombináciu" → návrh doplniť dezert/šalát za 0,50 € → súčet 4,30 € → zisk 2,40 € dotácie (doplatok klesne z 3,80 € na 1,90 €). |
| **2:20** | Explainability panel | Otvorenie „Prečo?": ceny označené ako Merané, makrá ako Odhadnuté, dotácia ako Simulovaná. |
| **2:40** | Non-ideal case (Offline / Diera) | Vypnutie siete (alebo simulácia výpadku) → aplikácia prepne na `menu_cache.json` so žltým bannerom a pokračuje bez pádu. |
| **2:55** | Mesačný report | Zobrazenie potenciálu: 8 dotácií získaných vs. 40 možných → 76,80 € nevyužitý mesačný potenciál. |

## 13. Mapovanie na hodnotiace kritériá

| Kritérium (Váha) | Ako ho riešenie napĺňa |
| --- | --- |
| **Completeness & Meaningful hassle (35 %)** | Ručné sčítavanie cien a trafenie prahu dotácie je reálny každodenný problém; prototyp pokrýva celý tok vrátane 7 non-ideal scenárov. |
| **Code quality (25 %)** | Použitie `Decimal` pre presné centové výpočty, oddelenie deterministickej logiky od AI, cachovanie, štruktúrovaný JSON a čistá dokumentácia. |
| **Innovativeness (20 %)** | Nie je to len pasívny prehliadač menu alebo chatbot, ale matematický optimalizátor študentskej dotácie naprieč prevádzkami TUKE. |
| **Evidence & clarity of demo (20 %)** | Jasne oddelené merané, odhadnuté a simulované údaje, kvantifikovaný Hassle Receipt a živý test výpadku zdroja dát. |

## 14. Riziká a priority (čo stihnúť, čo nie)

- **Must-Have (Jadro):** Live scraping + cache fallback · AI anotácia (vegetarián, typ, proteín, kcal) · presný výpočet dotácie podľa tabuľky (`Decimal`) · košík + upozornenie pod prahom · explain log · min. 2 non-ideal prípady (výpadok webu + diera v pásme).
- **Should-Have (Vysoká pridaná hodnota):** Prepínač profilov + preferencie · optimalizátor s top 3 kombináciami · mesačný report so seed dátami · sledovanie denného súčtu naprieč prevádzkami.
- **Nice-to-Have (Ak ostane čas):** Docker kontajner · oficiálna nutričná databáza namiesto AI odhadu · export do kalendára / notifikácie.
- **Legálne a etické hľadisko:** Využívame len verejne dostupný jedálny lístok; osobné údaje sú minimalizované na lokálny demo profil; dotácie v prototype sú výhradne simulované a nie sú automaticky nárokované voči systému TUKE.

---

# Implementácia — čo pribudlo a čo ďalej

> Kapitoly 1–14 vyššie sú **zadanie** (zdroj pravdy, nemeníme ich). Odtiaľto nižšie píše tím: čo je hotové,
> ako to vyskúšať a čo ešte zostáva. Pri každej zmene doplň príslušnú kapitolu a kap. 23 „Čo ďalej“.
> Ako appku spustiť (Docker, porty, `.env`): `README.md`. Schéma databázy: `database/README.md`.

## 15. Ranná príprava lístka na pozadí (prefetch)

**Problém:** AI anotácie (diéta, bielkoviny, kcal) a párovanie príloh sa počítali, až keď niekto otvoril appku.
Prvý študent dňa čakal na AI.

**Riešenie:** server si všetko pripraví sám:

- hneď po štarte a každý pracovný deň v časy `PREFETCH_TIMES` (predvolene **06:30 a 10:00**),
- pre dnešný lístok **a ďalšie 4 zverejnené dni** (prepínanie dní je potom okamžité),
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

## 16. Verejná adresa cez Cloudflare tunel (nasadenie A)

Aby appku videla porota, tím a dala sa skúsiť na mobile, musí byť dostupná z internetu.
Rýchle riešenie bez servera: **Cloudflare Quick Tunnel** beží ako Docker kontajner vedľa appky a dá jej
verejnú HTTPS adresu `https://<náhodné-slová>.trycloudflare.com`. Nič sa neinštaluje, netreba účet.

```powershell
docker run -d --name dotacka-tunnel --network dotacka_default --restart unless-stopped `
  cloudflare/cloudflared:latest tunnel --no-autoupdate --url http://app:8000
docker logs dotacka-tunnel 2>&1 | Select-String trycloudflare.com   # zistí verejnú adresu

docker stop dotacka-tunnel     # vypnúť verejný prístup
docker start dotacka-tunnel    # zapnúť (POZOR: nová adresa -> zisti ju v logu a pošli ďalej)
docker rm -f dotacka-tunnel    # zmazať tunel úplne
```

**Obmedzenia:**

- Funguje, iba keď je PC zapnutý a beží Docker.
- **Pri každom reštarte tunela je nová adresa** → starú treba nahradiť novou (poslať tímu / porote).
  Na demo to stačí, na trvalú prevádzku nie (kap. 23).
- Adresu zdieľaj iba s tímom a porotou: ktokoľvek s ňou môže spúšťať AI odporúčania na náš API kľúč
  a prepínať demo výpadok webu (`/api/demo/offline`).

## 17. Ako to vyskúšať

1. Otvor verejnú adresu (alebo `http://localhost:8000`), prihlás sa / zaregistruj.
2. Pridaj jedlo do košíka a „Pridať nákup“ → počítadlo kalórií (kap. 20) a mesačný report.
3. Zmeň preferencie (napr. Vegetarián) → AI odporúčanie a stlmené jedlá v lístku sa prispôsobia.
4. Stav rannej prípravy: `/healthz`.

Testy (bežia aj bez lokálneho `uv`, v kontajneri):

```powershell
docker compose run --rm --no-deps -v "${PWD}/jedalen:/app/jedalen" -v "${PWD}/tests:/app/tests" `
  -v "${PWD}/database:/app/database" -e TEST_DATABASE_URL=postgresql://dotacka:dotacka@db:5432/dotacka_test `
  app uv run --with pytest pytest -q
```

## 18. Rozhranie: mobil, jednoduchý vzhľad, Profil

### Mobil (šírka do 880 px)

Na telefóne vyzerá appka ako natívna aplikácia; desktop tým nie je ovplyvnený.

- **Dolná navigácia** s ikonami: Lístok · AI návrh · Report · Profil. Každá záložka ukáže iba svoje panely
  (predtým bolo treba prescrollovať ~1 700 px košíka a preferencií, kým začal lístok).
- **Lístok sa scrolluje ako celá stránka** — žiadne okienka jedální so scrollom vo vnútri; jedálne mimo
  obľúbených sú zbalené.
- **Košík**: plávajúca lišta nad navigáciou („2 položky · zaplatíš 1,90 €“), ťuknutie vysunie košík zdola.
- Väčšie dotykové plochy, 16px písmo vo formulároch (iOS nezoomuje), „Pridať na plochu“ (`static/manifest.webmanifest`).

Kód: `static/js/views/mobile.js` (lišta a vysúvací košík), `static/css/mobile.css`;
`static/js/main.js` nastavuje `body[data-page]` a `static/css/pages.css` podľa toho ukazuje panely.

### Jednoduchý vzhľad (desktop aj mobil)

Cieľ: appka robí veľa, ale na očiach je len to, čo študent potrebuje každý deň. **Žiadna funkcia nezmizla.**

| Pred | Po |
|---|---|
| Preferencie (14 alergénov, diéta, …) stále v ľavom stĺpci | iba v **Profile**; na hlavnej obrazovke jeden riadok „Tvoj profil: Vegetarián · max 6 € · bez polievok · Upraviť“ |
| 7 čipov, výber jedálne a stupeň dotácie naraz | 4 čipy + veľké tlačidlo; jedáleň a stupeň pod „+ Viac možností“ |
| „Pondelok 30.11.2026“ | „Dnes“ / „Zajtra“ / „St 2. 12.“ (celý názov v tooltipe) |
| stav dát na dvoch riadkoch | jeden tichý riadok „● Aktuálne ceny · 18:59 · kcal a bielkoviny: odhad AI“ |
| všetky jedlá rovnako výrazné | jedlá mimo profilu (mäso pre vegetariána, vynechané polievky) **stlmené** — stále sa dajú pridať |
| prázdny deň: „Nákupy 30. 11. (zatiaľ nič)“ | len odkaz „+ Pridať nákup mimo lístka“ |

Kód: `static/js/views/summary.js` (súhrn profilu), `static/js/views/menu.js` (dni, stav, stlmenie),
`static/index.html` (AI formulár), `static/css/pages.css` (čo kde vidno).

### Profil na počítači

**Preferencie profilu sú hore na celú šírku** a ich skupiny idú **zľava doprava** (diéta + čísla |
vynechať, „čo nemám rád“, obľúbené jedálne | alergény). Pod nimi **vedľa seba** karta s menom/fotkou a karta
so zmenou e-mailu a hesla. Na mobile ostáva všetko pod sebou.
Iba CSS (`body[data-page="profile"]` v `static/css/profile.css`) + obalenie skupín formulára do `.pref-col` v `index.html`.
PR #21 toto rozloženie omylom vrátil (prekrýval sa s PR #20); je obnovené.

### Štýly (CSS) po obrazovkách

Pôvodný jeden `static/css/app.css` (530 riadkov, opravy prilepované na koniec, ktoré prepisovali pravidlá zo
začiatku) je rozdelený podľa obrazoviek. **Na poradí záleží** — `index.html` ich načíta presne takto:

| Súbor | Čo obsahuje |
|---|---|
| `base.css` | farby a tmavý režim, písmo, tlačidlá, formuláre, chybové stavy |
| `layout.css` | hlavička a logo, účet, záložky, pás dní a stav dát, mriežka panelov |
| `menu.css` | okienka jedální, riadky jedál, AI údaje, otváracie hodiny |
| `basket.css` | košík, upozornenia k dotácii, návrhy na dorovnanie, dnešné nákupy |
| `recommend.css` | AI dopyt, top 3 kartičky, „Prečo tento výber?“, štítky pôvodu údajov |
| `report.css` | mesačný report, grafy, výživa |
| `profile.css` | prihlásenie, účet, preferencie, rozloženie Profilu na počítači |
| `mobile.css` | všetko pre ≤ 880 px (musí byť po obrazovkách, aby vyhral) |
| `pages.css` | ktorá záložka ukazuje ktoré panely (posledný: skrytie vyhrá aj nad vysúvacím košíkom) |

Každé pravidlo je na jednom mieste (zlúčené duplicity, zmazané nepoužívané `.logo`, `.brand h1`, `.brand p`, `.sr-only`).
Overené: vypočítané štýly všetkých prvkov sú **identické** so starým `app.css` (verzia `?v=12` vrátane PR #21; potom vrátené rozloženie Profilu z PR #20)
na 1440 / 1100 / 390 px, vo svetlom aj tmavom režime, prihlásený s košíkom aj s vysunutým košíkom na mobile;
hover stĺpcov výživy overený zvlášť.
Pri novom štýle ho daj do súboru obrazovky, nie na koniec; pri zmene CSS zvýš `?v=` v `index.html` (cache prehliadača).

## 19. Doplnené medzery zo zadania

### Non-ideal D: položka bez ceny (kap. 8)

Parser predtým položku bez ceny ticho zahodil. Teraz ju uloží do `canteen.unpriced`, do výpočtov sa nedostane
(nedá sa pridať do košíka ani do návrhu) a appka upozorní:

- v okienku jedálne: „1 položka bez ceny (…) - nezapočítané, over v pokladni.“
- v AI návrhu ako oznam pri návrhoch.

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
| demo scenár (kap. 12) | 3,80 € → „Si 0,40 € pod hranicou“ → tip „Puding“ → 4,30 € → 1 dotácia, **zaplatí 1,90 €**; optimalizátor sám nájde rovnakú kombináciu |
| A — diera v pásmach | 16,00 € → nehádá (`pay = None`), 2 varianty: 3 dotácie / 4 dotácie (+0,80 €) |
| D — bez ceny | parser položku vynechá, upozornenie s názvom a jedálňou |
| E — mesačný limit | varovanie „Mesačný limit dotácií (40) je vyčerpaný“ |
| F — obal / PET | PET nezdvihne súčet nad 4,20 €, nie je v tipoch ani v optimalizátore |
| G — rozpočet < 4,20 € | plán bez dotácie + presné varovanie |
| naprieč prevádzkami | 0,50 € z bufetu + 3,80 € obed = 1 dotácia |

### Meraný Hassle Receipt (kap. 9) — `scripts/hassle_receipt.py`

Skript prejde tok „otvor appku → Vyskladaj mi jedlo → do košíka“ proti bežiacej appke s demo profilom
z kap. 12 a výsledok zapíše sem, medzi značky nižšie (zvyšok súboru nechá tak):

```powershell
python scripts/hassle_receipt.py --out documentation.md                 # lokálne
python scripts/hassle_receipt.py https://….trycloudflare.com            # verejná adresa, iba výpis
```

<!-- hassle-receipt:start -->
### Meraný Hassle Receipt

Zmerané 28.11.2026 23:17 proti `http://localhost:8000` · lístok na 2026-11-30
(live) · 3 prechody tokom · demo profil zo spec kap. 12
(vegetarián, min. 35 g bielkovín, bez polievok, rozpočet 6 €, všetko v jednom jedle).

| Metrika | Pred (ručne) | Po (DoTácka) | Druh údaju |
|---|---|---|---|
| Kliknutia | ~12 | **2** v appke | Pred: odhad (spec) · Po: z kódu UI |
| Čakanie na výpočet (lístok → návrh → košík) | ~4 min ručného počítania | **0,08 s** (prvé otvorenie dňa 0,18 s) | Pred: odhad (spec) · Po: **merané** (čas servera, bez čítania a ťukania) |
| Kombinácie na prepočítanie | 8 454 (1–3 položky z 84 jedál v 5 jedálňach) | **0** — optimalizátor ich prejde všetky | **Merané** na dnešnom lístku |
| Ručné sčítania / porovnania s prahom | 5–8 | **0** — súčet, pásmo a doplatok vráti server | **Merané** (API vracia hotové čísla) |
| Riziko skončiť pod 4,20 € | vysoké | **0** — návrh je vždy nad prahom | **Merané**: návrh 4,40 € → 1× dotácia |

**Výsledok prechodu:** Zeleninové rizoto so syrom 400g (Bistro Urbánkova 2) · spolu 4,40 € · dotácia
2,40 € · **zaplatíš 2,00 €**.

Časy krokov (medián teplých prechodov): lístok 0,01 s · AI anotácie 0,02 s ·
odporúčanie 0,03 s · košík 0,02 s.

> Stĺpec „Pred“ je odhad zo špecifikácie (kap. 9). Stĺpec „Po“ je meraný skriptom
> `scripts/hassle_receipt.py` na živom lístku; peniaze počíta server v `Decimal`, nie AI.
<!-- hassle-receipt:end -->

## 20. Sledovanie kalórií a makier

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
- Kde: iba v záložke **Report** (desktop aj mobil); hlavná obrazovka s lístkom ostáva čistá.

**Makrá v celej appke:** AI odhaduje na porciu kcal, bielkoviny (B), sacharidy (S), tuky (T), vlákninu, cukry a soľ.
V lístku a v návrhoch skrátene „~650 kcal · B 15 · S 90 · T 25 g“ (legenda v tooltipe).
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

## 21. Odstránené funkcie

- **Kalendár obedov** (odber v Google / Apple / Outlook kalendári) a **automatické plánovanie obedov**
  (Plán na týždeň: Vypnuté / Ja schválim / Automaticky) sme z appky odstránili celé — UI, API, služby, testy.
  Databáza: migrácia **v7 → v8** zmaže stĺpec `preferences.auto_plan` a tabuľku `meal_plan` sama, bez `down -v`.
  Súbor `data/calendar_secret` (ak ho máš) už nie je potrebný a dá sa zmazať; `PUBLIC_URL` v `.env` sa už nepoužíva.
- **„všetko v jednom jedle“** zmizlo z preferencií profilu. Frontend pri uložení posiela `one_meal_only: false`;
  backend a optimalizátor voľbu stále poznajú (stĺpec v DB ostáva). Profily, ktoré ju mali zapnutú, ju stratia až pri
  ďalšom uložení preferencií — týka sa aj `scripts/demo_account.py` (nastavuje `one_meal_only=True`).
  PR #21 checkbox omylom vrátil; je znova odstránený.

## 22. Známe drobnosti

- Po zmene schémy databázy (napr. v5 z profilu) treba lokálne `docker compose down -v` a `docker compose up -d --build`
  — zmaže lokálnu databázu, demo dáta sa vrátia samé; potom `docker start dotacka-tunnel`.
- `uv` nie je na každom PC — testy a linter sa dajú spustiť v Docker kontajneri (kap. 17).
- `ruff check` hlási staršie upozornenia v pôvodnom kóde (poradie importov, `Depends` v defaultoch,
  `re.I`); nové moduly sú čisté.
- Tlačidlo témy (slnko/mesiac v hlavičke) malo byť kruh s 18px ikonou, ale `.btn-ghost` mu odjakživa prepisoval
  tvar aj padding → je to zaoblený štvorec so stlačenou ikonou. Pri rozdelení CSS sme vzhľad zámerne nechali
  rovnaký; oprava = v `layout.css` k `.theme-btn` vrátiť `padding: 0; border-radius: 50%`.

## 23. Čo ďalej

Zoradené podľa prínosu pre demo; pri každom je, koho oblasť sa to týka.

| # | Čo | Prečo | Oblasť |
|---|---|---|---|
| 1 | **Karta „Dnes pre teba“** hore na lístku: najlepší návrh podľa profilu + tlačidlo „Beriem to“ (naplní košík ako Draft) | z 2 klikov na 1 — merateľné zlepšenie Hassle Receipt (kap. 9); backend už existuje (`/api/recommend`) | frontend (Peter) |
| 2 | **Trvalé nasadenie na VPS** (nasadenie B): `git clone`, `.env`, `docker compose up -d --build` + Caddy pre HTTPS, `COOKIE_SECURE=true`, silné `POSTGRES_PASSWORD`, `DEMO_MODE=false` | stála adresa, ktorá nevyprší (tunel áno); postup je v `README.md` | tím (rozhodnutie o serveri) |
| 3 | **„Kúpil si včerajší návrh?“** pri ďalšom otvorení appky — jedno ťuknutie Áno / Nie | evidencia ostane presná bez toho, aby si študent musel pamätať potvrdiť nákup | frontend + `/api/purchase` |
| 4 | **Push notifikácia ~10:45** (PWA + service worker) | appku netreba ani otvárať | väčšia práca, až nakoniec |

**Polish (bez nových funkcií):**

- Prejsť demo scenár z kap. 12 krok po kroku na mobile aj desktope a opraviť, čo drhne — presne to uvidí porota.
- Prvé otvorenie dňa: ukázať ceny hneď a makrá doplniť, keď dobehne AI (dnes len spinner).
- Zjednotiť prázdne stavy a chybové hlášky.
- Desktop: okienka jedální sú teraz nižšie (ľavý stĺpec je kratší) — zvážiť vyšší lístok alebo 2 stĺpce.
- Tlačidlo témy ako kruh (kap. 22).
