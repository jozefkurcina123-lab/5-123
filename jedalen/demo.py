"""Demo dáta na vyskúšanie všetkých funkcií: 3 demo účty, história nákupov a objednávky, ktoré vyskladá appka.

Spustenie:  docker compose exec app python -m jedalen.demo      (alebo: uv run python -m jedalen.demo)

Idempotentné: demo účty (DEMO_EMAILS) sa zmažú aj so všetkými dátami (ON DELETE CASCADE) a vytvoria nanovo
s dátumami podľa dneška. Iné účty sa nemenia. Na nasledujúce dni s lístkom objednávky vyskladá
skutočný optimalizátor (RecommendService) a potvrdia sa ako tlačidlo „Pridať nákup“ (PurchaseService).
Prehľad objednávok aj s dôvodmi sa vypíše a uloží do data/demo_report.md.

História (sumy v ledgeri, source='seed') je vymyslená, ale deterministická a pokrýva non-ideal stavy:
mesačný limit (E), dni „ušlo o pár centov“ a dni v diere tabuľky pásiem (A). Peniaze iba ako text -> centy.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import timedelta
from decimal import Decimal

from .auth.passwords import hash_password
from .config import load_settings
from .container import Container, build_container
from .money import eur
from .profiles import Prefs
from .services.recommend import Request as RecommendInput
from .subsidy import subsidy_band, workdays

log = logging.getLogger(__name__)

DEMO_PASSWORD = "demo1234"
BASKET_DAYS = 5   # posledné pracovné dni pred dneškom: skutočné jedlá z lístka (výživa, 7-dňový graf)
ORDER_DAYS = 5    # nasledujúce dni s lístkom, na ktoré appka skladá objednávky
OUTLETS = ["Jedáleň Jedlíkova 7", "Bistro Urbánkova 2", "Bistro ZP, Němcovej 9", "Jedáleň Němcovej 1",
           "Bufet TUKE (Letná 9)"]


@dataclass(frozen=True)
class Persona:
    key: str
    email: str
    name: str
    prefs: Prefs
    preferred: tuple[str, ...]     # obľúbené jedálne (použijú sa len tie, ktoré sú v lístku)
    craving: str
    tier: str                      # stupeň dotácie pre objednávky ("1".."8" alebo "auto")
    order_days: tuple[int, ...]    # poradie nasledujúcich dní, na ktoré objedná (ostatné = iba návrh)


PERSONAS = [
    Persona("viktor", "demo1@tuke.sk", "Vegetarián Viktor",
            Prefs(diet="vegetarian", skip_types=["polievky"], min_protein_g=30, kcal_target=800,
                  dislikes="huby"),
            ("Jedáleň Němcovej 1", "Bistro Urbánkova 2"), "", "auto", (0, 1, 2)),
    Persona("hana", "demo2@tuke.sk", "Hladná Hana",
            Prefs(min_protein_g=50, kcal_target=1200),
            ("Jedáleň Jedlíkova 7",), "poriadne sa najesť", "2", (0, 1, 2, 3, 4)),
    Persona("simon", "demo3@tuke.sk", "Šetrný Šimon",
            Prefs(max_budget=5.0, allergens=[7], one_meal_only=True, dislikes="pikantné"),
            (), "", "1", (0, 3)),
]
DEMO_EMAILS = [p.email for p in PERSONAS]

# denné dotovateľné útraty (€ ako text) podľa mesiaca: -2 = predminulý, -1 = minulý, 0 = tento; cyklicky
SPENDING = {
    "hana": {-2: ["4.60", "8.80", "0", "9.10", "5.20"],
             -1: ["8.60", "9.20", "8.40", "10.10", "8.90"],          # každý deň 2 dotácie -> mesačný limit
             0: ["8.70", "4.90", "9.30", "0", "8.45", "5.10"]},
    "viktor": {-2: ["4.40", "0", "4.75", "0", "4.30"],
               -1: ["4.40", "0", "4.10", "4.75", "0", "4.15", "4.30", "0", "4.05", "5.20"],  # 4,05-4,15 = ušlo
               0: ["4.30", "4.12", "0", "4.60", "0"]},
    "simon": {-2: ["4.25", "0", "4.30", "4.20"],
              -1: ["4.25", "4.30", "0", "4.20", "4.45", "0"],
              0: ["4.20", "0", "4.35", "4.25"]},
}
# konkrétne dni (poradie pracovného dňa v minulom mesiaci) s dierou v tabuľke pásiem (non-ideal A)
GAP_DAYS = {"simon": {3: "15.80", 8: "20.80"}}


@dataclass(frozen=True)
class Entry:
    date: str
    amount: str        # € ako text (Decimal), nikdy float
    canteen: str
    eligible: bool = True
    note: str = "demo"


def _month_shift(day: Date, months: int) -> tuple[int, int]:
    index = day.year * 12 + day.month - 1 + months
    return index // 12, index % 12 + 1


def history_amounts(persona: str, today: str, skip: frozenset[str] = frozenset()) -> list[Entry]:
    """Nákupy persony v pracovné dni predminulého, minulého a tohto mesiaca pred dneškom (bez dní v `skip`)."""
    now = Date.fromisoformat(today)
    out = []
    for shift in (-2, -1, 0):
        days = [d for d in workdays(*_month_shift(now, shift)) if d < today]
        pattern = SPENDING[persona][shift]
        for i, day in enumerate(days):
            if day in skip:
                continue
            amount = (GAP_DAYS.get(persona, {}).get(i) if shift == -1 else None) or pattern[i % len(pattern)]
            if Decimal(amount) > 0:
                out.append(Entry(day, amount, OUTLETS[i % 4]))
            if persona == "hana" and i % 3 == 0:  # káva v bufete: nedotovateľná, ide do celkovej útraty
                out.append(Entry(day, "1.20", OUTLETS[4], eligible=False, note="demo: káva"))
    return out


@dataclass
class Order:
    persona: str
    day: str
    option: dict | None = None
    explanation: str = ""
    notices: list[str] = field(default_factory=list)
    prior: float = 0.0
    error: str = ""


def upcoming_days(c: Container, limit: int = ORDER_DAYS) -> list[str]:
    """Dni s lístkom od dneška (TUKE zverejňuje lístok dopredu), najviac `limit`."""
    menu = c.menus.get(None)
    today = Date.today().isoformat()
    return sorted(d for d in {d["date"] for d in menu.get("days", [])} | {menu["date"]} if d >= today)[:limit]


# --- zápis do databázy
def reset_accounts(c: Container) -> dict[str, int]:
    """Zmaže demo účty (kaskádovo aj ich dáta) a vytvorí ich nanovo. Vracia {persona: user_id}."""
    with c.db.connect() as con:
        con.execute('DELETE FROM "user" WHERE lower(email) = ANY(%s)', (DEMO_EMAILS,))
    menu_canteens = {canteen["name"] for canteen in c.menus.get(None)["canteens"]}
    ids = {}
    for p in PERSONAS:
        user = c.auth.users.create(p.email, p.name, hash_password(DEMO_PASSWORD))
        preferred = [name for name in p.preferred if name in menu_canteens]
        c.preferences.save_prefs(user.id, p.prefs.model_copy(update={"preferred_canteens": preferred}))
        ids[p.key] = user.id
    return ids


def write_history(c: Container, uid: int, entries: list[Entry]) -> None:
    with c.db.connect() as con:
        for e in entries:
            con.execute("INSERT INTO ledger(user_id,date,amount_cents,canteen,is_eligible,note,source) "
                        "VALUES (%s,%s,%s,%s,%s,%s,'seed')",
                        (uid, e.date, int(Decimal(e.amount) * 100), e.canteen, e.eligible, e.note))


def write_baskets(c: Container, uid: int, persona: Persona, past_days: list[str], options: list[tuple[str, dict]]) -> None:
    """Minulé dni so skutočnými jedlami (z návrhov appky na lístok) - výživa číta jedlá z basketov."""
    for i, day in enumerate(past_days):
        if not options:
            return
        menu_day, option = options[i % len(options)]
        items = [(it["id"], it["qty"]) for it in option["items"]]
        lines = c.cart.simulate(None, menu_day, items, persona.prefs.allergens)["lines"]
        if not lines:
            continue
        total = sum((Decimal(str(line["line_total"])) for line in lines), Decimal(0))
        band = subsidy_band(sum((Decimal(str(line["line_total"])) for line in lines if line["eligible"]), Decimal(0)))
        c.ledger.add_purchase(uid, day, lines, total, band.count, band.value_or_zero)


# --- objednávky na nasledujúce dni (rozhoduje appka)
def recommend(c: Container, uid: int, persona: Persona, day: str) -> Order:
    order = Order(persona.key, day)
    try:
        user = c.auth.users.by_email(persona.email)[0]
        result = c.recommender.recommend(user, RecommendInput(day, [], persona.craving, persona.tier))
    except Exception as e:  # noqa: BLE001 - výpadok webu/AI pre jeden deň nezastaví celé demo
        order.error = str(e)
        return order
    order.notices = result["notices"]
    order.explanation = result["explanation"]
    options = result["options"]
    if options:
        index = result.get("explained_index")
        order.option = options[index if index is not None else 0]
    return order


def confirm(c: Container, uid: int, persona: Persona, order: Order) -> None:
    order.prior = float(c.ledger.day(uid, order.day)["eligible"])
    items = [(it["id"], it["qty"]) for it in order.option["items"]]
    try:
        c.purchases.confirm(uid, order.day, items, persona.prefs.allergens)
    except Exception as e:  # noqa: BLE001
        order.error = f"nákup sa nepodaril: {e}"


def run(c: Container, today: str | None = None) -> str:
    today = today or Date.today().isoformat()
    ids = reset_accounts(c)
    days = upcoming_days(c)
    by_key = {p.key: p for p in PERSONAS}

    # Hana si v pondelok ráno kúpi kávu a croissant v bufete -> súčet dňa naprieč prevádzkami
    if days:
        c.ledger.add_manual(ids["hana"], days[0], "1.50", OUTLETS[4], True, "demo: káva + croissant ráno")
    orders = {p.key: [recommend(c, ids[p.key], p, day) for day in days] for p in PERSONAS}

    # história: sumy po dňoch + posledné pracovné dni so skutočnými jedlami
    past = sorted(d for shift in (-1, 0) for d in workdays(*_month_shift(Date.fromisoformat(today), shift))
                  if d < today)[-BASKET_DAYS:]
    for p in PERSONAS:
        write_history(c, ids[p.key], history_amounts(p.key, today, frozenset(past)))
        write_baskets(c, ids[p.key], p, past, [(o.day, o.option) for o in orders[p.key] if o.option])
    c.ledger.add_manual(ids["viktor"], past[-1], "0.90", OUTLETS[4], False, "demo: čaj (uprav ma alebo zmaž)")
    c.ledger.add_manual(ids["simon"], past[-2], "1.40", OUTLETS[4], True, "demo: rožok v bufete")

    for p in PERSONAS:
        for i, order in enumerate(orders[p.key]):
            if i in p.order_days and order.option and not order.error:
                confirm(c, ids[p.key], p, order)
    return report(orders, by_key, days)


# --- prehľad
def report(orders: dict[str, list[Order]], personas: dict[str, Persona], days: list[str]) -> str:
    lines = ["# Demo objednávky DoTácky", "",
             f"Účty: {', '.join(p.email for p in personas.values())} · heslo `{DEMO_PASSWORD}`", ""]
    for key, persona_orders in orders.items():
        p = personas[key]
        lines += [f"## {p.name} ({p.email})", "", _profile_line(p), ""]
        for i, o in enumerate(persona_orders):
            ordered = i in p.order_days
            lines += _order_lines(o, ordered)
        lines.append("")
    return "\n".join(lines)


def _profile_line(p: Persona) -> str:
    bits = [{"maso": "všetko", "vegetarian": "vegetarián", "vegan": "vegán"}[p.prefs.diet]]
    if p.prefs.skip_types:
        bits.append("bez: " + ", ".join(p.prefs.skip_types))
    if p.prefs.min_protein_g:
        bits.append(f"min. {p.prefs.min_protein_g} g bielkovín")
    if p.prefs.kcal_target:
        bits.append(f"cieľ {p.prefs.kcal_target} kcal")
    if p.prefs.max_budget:
        bits.append(f"rozpočet max. {eur(p.prefs.max_budget)}")
    if p.prefs.allergens:
        bits.append("bez alergénov " + ", ".join(map(str, p.prefs.allergens)))
    if p.prefs.one_meal_only:
        bits.append("všetko v jednom jedle")
    if p.prefs.dislikes:
        bits.append(f"nemá rád: {p.prefs.dislikes}")
    if p.craving:
        bits.append(f"chuť: „{p.craving}“")
    bits.append(f"stupeň dotácie: {p.tier}")
    return "Profil: " + " · ".join(bits)


def _order_lines(o: Order, ordered: bool) -> list[str]:
    head = f"### {o.day} - " + ("**objednané**" if ordered and o.option and not o.error else "iba návrh (neobjednané)")
    if o.error:
        return [head, f"- preskočené: {o.error}", ""]
    if not o.option:
        return [head, "- appka nenašla žiadnu vyhovujúcu kombináciu." + (f" ({'; '.join(o.notices)})" if o.notices else ""), ""]
    opt, why = o.option, o.option["why"]
    items = ", ".join(f"{it['name']}{f' ×{it['qty']}' if it['qty'] > 1 else ''} ({eur(it['price'])})" for it in opt["items"])
    out = [head, f"- **{opt['canteen']}**: {items}",
           f"- spolu {eur(opt['total'])} · dotácie {opt['subsidies']} · zaplatí {eur(opt['pay'])}"
           + (f" · ráno už minul {eur(opt['base'])} inde (ráta sa do dňa)" if opt.get("base") else "")]
    calc = why["calc"]
    out.append(f"- prečo: denný súčet {eur(calc['total'])} padne do pásma {calc['range'] or '-'} → {calc['formula']}")
    if why.get("next"):
        nxt = why["next"]
        tip = f", stačilo by pridať {nxt['tip']['name']} ({eur(nxt['tip']['price'])})" if nxt.get("tip") else ""
        out.append(f"- do ďalšej dotácie chýba {eur(nxt['missing'])}{tip}")
    for side in why.get("sides", []):
        if side.get("side"):
            out.append(f"- príloha: {side['main']} + {side['side']} (párovanie {side.get('pair_score')})")
    for rej in why.get("rejected", [])[:2]:
        out.append(f"- nevybraté: {rej['name']} - {rej['reason']}")
    nut = opt.get("nutrition") or {}
    if nut.get("kcal"):
        out.append(f"- odhad AI: ~{round(nut['kcal'])} kcal, {round(nut.get('protein_g', 0))} g bielkovín")
    if o.explanation:
        out.append(f"- AI: {o.explanation}")
    out += [f"- upozornenie: {n}" for n in o.notices]
    return out + [""]


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    container = build_container(settings)
    try:
        text = run(container)
    finally:
        container.db.close()
    path = settings.data_dir / "demo_report.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    print(text)
    print(f"\nUložené do {path}")


if __name__ == "__main__":
    main()
