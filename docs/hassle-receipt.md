# Hassle Receipt — merané

Zmerané 28.11.2026 18:53 proti `http://localhost:8000` · lístok na 2026-11-30
(live) · 3 prechody tokom · demo profil zo spec kap. 12
(vegetarián, min. 35 g bielkovín, bez polievok, rozpočet 6 €, všetko v jednom jedle).

| Metrika | Pred (ručne) | Po (DoTácka) | Druh údaju |
|---|---|---|---|
| Kliknutia | ~12 | **2** v appke · **0** s kalendárom | Pred: odhad (spec) · Po: z kódu UI |
| Čakanie na výpočet (lístok → návrh → košík) | ~4 min ručného počítania | **0,08 s** (prvé otvorenie dňa 0,16 s) | Pred: odhad (spec) · Po: **merané** (čas servera, bez čítania a ťukania) |
| Kombinácie na prepočítanie | 8 454 (1–3 položky z 84 jedál v 5 jedálňach) | **0** — optimalizátor ich prejde všetky | **Merané** na dnešnom lístku |
| Ručné sčítania / porovnania s prahom | 5–8 | **0** — súčet, pásmo a doplatok vráti server | **Merané** (API vracia hotové čísla) |
| Riziko skončiť pod 4,20 € | vysoké | **0** — návrh je vždy nad prahom | **Merané**: návrh 4,40 € → 1× dotácia |

**Výsledok prechodu:** Zeleninové rizoto so syrom 400g (Bistro Urbánkova 2) · spolu 4,40 € · dotácia
2,40 € · **zaplatíš 2,00 €**.

Časy krokov (medián teplých prechodov): lístok 0,01 s · AI anotácie 0,02 s ·
odporúčanie 0,03 s · košík 0,01 s.

> Stĺpec „Pred“ je odhad zo špecifikácie (kap. 9). Stĺpec „Po“ je meraný skriptom
> `scripts/hassle_receipt.py` na živom lístku; peniaze počíta server v `Decimal`, nie AI.
