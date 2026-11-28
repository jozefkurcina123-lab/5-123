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
