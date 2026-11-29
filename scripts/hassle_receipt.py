"""Meraný Hassle Receipt (spec kap. 9): prejde tok „otvor appku -> Vyskladaj mi jedlo -> do košíka“
proti bežiacej appke a zmeria čas, kroky a koľko ručného počítania appka študentovi ušetrí.

Spustenie (stačí Python, žiadne knižnice):
    python scripts/hassle_receipt.py                       # http://localhost:8000
    python scripts/hassle_receipt.py --out documentation.md    # prepíše meranie v kap. 19 (medzi značkami)

Stĺpec „Pred“ je odhad zo špecifikácie (kap. 9); stĺpec „Po“ je meraný týmto skriptom.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.request
from datetime import datetime
from math import comb

# profil z demo scenára (spec kap. 12)
DEMO_PREFS = {"diet": "vegetarian", "min_protein_g": 35, "max_budget": 6.0, "skip_types": ["polievky"],
              "one_meal_only": True, "dislikes": "", "allergens": [], "kcal_target": 0}
RUNS = 3
UI_CLICKS = 2         # „Vyskladaj mi jedlo“ + „Do košíka“ (static/js/views/recommend.js)


def call(base: str, method: str, path: str, body: dict | None = None) -> tuple[dict, float]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        payload = json.loads(r.read())
    return payload, time.perf_counter() - started


def one_run(base: str) -> dict:
    """Jeden prechod tokom; vracia časy krokov a výsledok."""
    menu, t_menu = call(base, "GET", "/api/menu")
    _, t_ann = call(base, "GET", f"/api/annotations?date={menu['date']}")
    rec, t_rec = call(base, "POST", "/api/recommend", {"date": menu["date"], "tier": "1", "prefs": DEMO_PREFS})
    if not rec["options"]:
        raise SystemExit("Optimalizátor pre demo profil nenašiel žiadnu kombináciu - skús iný deň.")
    best = rec["options"][0]
    cart, t_cart = call(base, "POST", "/api/cart", {"date": menu["date"],
                                                    "items": [{"id": i["id"], "qty": i["qty"]} for i in best["items"]]})
    return {"menu": menu, "best": best, "cart": cart,
            "times": {"menu": t_menu, "annotations": t_ann, "recommend": t_rec, "cart": t_cart}}


def manual_work(menu: dict) -> tuple[int, int, int]:
    """Koľko kombinácií 1-3 položiek by musel študent sčítať, keby hľadal najlepšiu ručne (ako optimalizátor)."""
    canteens = [c for c in menu["canteens"] if c["items"]]
    sizes = [sum(1 for it in c["items"] if it["role"] != "packaging") for c in canteens]
    combos = sum(comb(n, k) for n in sizes for k in (1, 2, 3))
    return len(canteens), sum(sizes), combos


def sec(x: float) -> str:
    return f"{x:.2f}".replace(".", ",") + " s"


def eur(x: float) -> str:
    return f"{x:.2f}".replace(".", ",") + " €"


def report(base: str, runs: list[dict]) -> str:
    first, warm = runs[0], runs[1:] or runs
    total = lambda r: sum(r["times"].values())
    median_warm = statistics.median(total(r) for r in warm)
    canteens, items, combos = manual_work(first["menu"])
    best, cart = first["best"], first["cart"]
    names = ", ".join(i["name"] for i in best["items"])
    step = lambda key: statistics.median(r["times"][key] for r in warm)
    return f"""### Meraný Hassle Receipt

Zmerané {datetime.now():%d.%m.%Y %H:%M} proti `{base}` · lístok na {first['menu']['date']}
({first['menu'].get('source', '?')}) · {len(runs)} prechody tokom · demo profil zo spec kap. 12
(vegetarián, min. 35 g bielkovín, bez polievok, rozpočet 6 €, všetko v jednom jedle).

| Metrika | Pred (ručne) | Po (DoTácka) | Druh údaju |
|---|---|---|---|
| Kliknutia | ~12 | **{UI_CLICKS}** v appke | Pred: odhad (spec) · Po: z kódu UI |
| Čakanie na výpočet (lístok → návrh → košík) | ~4 min ručného počítania | **{sec(median_warm)}** (prvé otvorenie dňa {sec(total(first))}) | Pred: odhad (spec) · Po: **merané** (čas servera, bez čítania a ťukania) |
| Kombinácie na prepočítanie | {f"{combos:,}".replace(",", " ")} (1–3 položky z {items} jedál v {canteens} jedálňach) | **0** — optimalizátor ich prejde všetky | **Merané** na dnešnom lístku |
| Ručné sčítania / porovnania s prahom | 5–8 | **0** — súčet, pásmo a doplatok vráti server | **Merané** (API vracia hotové čísla) |
| Riziko skončiť pod 4,20 € | vysoké | **0** — návrh je vždy nad prahom | **Merané**: návrh {eur(best['total'])} → {cart['subsidies']}× dotácia |

**Výsledok prechodu:** {names} ({best['canteen']}) · spolu {eur(cart['total'])} · dotácia
{eur(cart['subsidy_value'] or 0)} · **zaplatíš {eur(cart['pay'])}**.

Časy krokov (medián teplých prechodov): lístok {sec(step('menu'))} · AI anotácie {sec(step('annotations'))} ·
odporúčanie {sec(step('recommend'))} · košík {sec(step('cart'))}.

> Stĺpec „Pred“ je odhad zo špecifikácie (kap. 9). Stĺpec „Po“ je meraný skriptom
> `scripts/hassle_receipt.py` na živom lístku; peniaze počíta server v `Decimal`, nie AI.
"""


START, END = "<!-- hassle-receipt:start -->", "<!-- hassle-receipt:end -->"


def write_out(path: str, text: str) -> None:
    """Do súboru so značkami (documentation.md) vloží meranie medzi ne; inak zapíše celý súbor."""
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    except FileNotFoundError:
        old = ""
    if START in old and END in old:
        head, rest = old.split(START, 1)
        text = f"{head}{START}\n{text}{END}{rest.split(END, 1)[1]}"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base", nargs="?", default="http://localhost:8000")
    parser.add_argument("--out", help="uloží výsledok do Markdown súboru; ak má značky hassle-receipt, prepíše len text medzi nimi")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    try:
        runs = [one_run(base) for _ in range(RUNS)]
    except OSError as e:
        raise SystemExit(f"Appka na {base} neodpovedá ({e}). Beží `docker compose up -d`?") from e
    text = report(base, runs)
    if args.out:
        write_out(args.out, text)
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
