"""Košík = simulátor dotácie: denný súčet (vrátane už evidovaných nákupov), pásmo, doplatok,
tip na ďalší prah, diera v pásmach a živé upozornenia. Všetko v Decimal."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..ai.annotator import MenuAnnotator
from ..menu import MenuService
from ..menu.roles import Role
from ..money import CENT, ZERO, dec, eur
from database import LedgerRepository
from ..subsidy import SUBSIDY_VALUE, BandResult, subsidy_band

MAX_TIPS = 3
TIP_SHOW_MAX = Decimal("1.50")   # "pridaj čokoľvek za X €" iba keď do ďalšej dotácie chýba málo
JUST_ABOVE = Decimal("0.30")     # "tesne nad prahom"


@dataclass
class CartContext:
    """Spočítaný stav košíka, z ktorého sa skladá odpoveď."""
    menu: dict
    by_id: dict[str, tuple[dict, dict]]
    lines: list[dict] = field(default_factory=list)
    missing_ids: list[str] = field(default_factory=list)
    total: Decimal = ZERO           # košík
    eligible: Decimal = ZERO        # dotovateľný súčet dňa (košík + evidované nákupy)
    prior: Decimal = ZERO           # dotovateľné nákupy dňa z evidencie
    prior_value: Decimal = ZERO     # dotácia, ktorú by dnes dostal aj bez košíka
    banned: set[int] = field(default_factory=set)

    @property
    def canteens(self) -> set[str]:
        return {line["canteen"] for line in self.lines}

    def pay_after(self, total: Decimal, day_value: Decimal) -> float:
        """Doplatok za košík, ak dotácia dňa bude day_value."""
        return float(total - (day_value - self.prior_value))


class CartService:
    def __init__(self, menus: MenuService, annotator: MenuAnnotator, ledger: LedgerRepository):
        self.menus = menus
        self.annotator = annotator
        self.ledger = ledger

    def simulate(self, uid: int | None, date: str | None, items: list[tuple[str, int]], avoid_allergens: list[int]) -> dict:
        ctx = self._build(date, items, uid, avoid_allergens)
        already = (self.ledger.day(uid, ctx.menu["date"])
                   if uid is not None else {"date": ctx.menu["date"], "entries": [], "total": 0.0, "eligible": 0.0})
        band = subsidy_band(ctx.eligible)
        warnings, nxt, gap = [], None, None
        if band.status == "gap":
            gap = self._gap_variants(ctx, band)
            warnings.append({"level": "warn", "text":
                f"Súčet {eur(ctx.eligible)} padol do pásma, ktoré pravidlá TUKE nedefinujú ({gap['range']}). "
                f"Nehádame - uprav košík na {eur(band.below.lo)}-{eur(band.below.hi)} alebo {eur(band.above.lo)}+."})
        elif (ctx.lines or ctx.prior) and band.next_lo is not None:
            nxt = self._next_threshold(ctx, band)
            warnings += self._threshold_warnings(band, nxt)
        warnings += self._info_warnings(ctx, band, uid)
        return {
            "date": ctx.menu["date"], "lines": ctx.lines, "total": float(ctx.total),
            "eligible_total": float(ctx.eligible), "band_status": band.status, "subsidies": band.count,
            "subsidy_value": None if band.value is None else float(band.value - ctx.prior_value),
            "pay": None if band.value is None else float(ctx.total - (band.value - ctx.prior_value)),
            "already": {**already, "subsidies_before": subsidy_band(ctx.prior).count},
            "next": nxt, "gap": gap, "warnings": warnings, "missing_ids": ctx.missing_ids,
            "labels": ["Simulácia", "Dotácia očakávaná (pripíše sa po polnočnom reporte)"],
        }

    # --- výpočet
    def _build(self, date: str | None, items: list[tuple[str, int]], uid: int | None, banned: list[int]) -> CartContext:
        menu = self.menus.get(date)
        by_id = {it["id"]: (it, c) for c in menu["canteens"] for it in c["items"]}
        self.annotator.enrich([it for it, _ in by_id.values()])
        ctx = CartContext(menu=menu, by_id=by_id, banned=set(banned))
        cart_eligible = ZERO
        for item_id, qty in items:
            if item_id not in by_id:
                ctx.missing_ids.append(item_id)
                continue
            it, canteen = by_id[item_id]
            price = dec(it["price"]) * qty
            eligible = it["ai"].get("is_subsidy_eligible", True)
            ctx.total += price
            cart_eligible += price if eligible else ZERO
            ctx.lines.append({"id": it["id"], "name": it["name"], "canteen": canteen["name"], "qty": qty,
                              "price": float(it["price"]), "line_total": float(price), "eligible": eligible})
        # denný súčet naprieč prevádzkami: k košíku pripočítame dnešné už evidované nákupy
        ctx.prior = dec(self.ledger.day(uid, menu["date"])["eligible"]) if uid is not None else ZERO
        ctx.prior_value = subsidy_band(ctx.prior).value_or_zero
        ctx.eligible = cart_eligible + ctx.prior
        return ctx

    def _suggestions(self, ctx: CartContext, missing: Decimal, day_value_after: Decimal) -> list[dict]:
        """Najlacnejšie dotovateľné položky z jedální v košíku, ktoré dorovnajú chýbajúcu sumu."""
        candidates = sorted(
            (it for it, c in ctx.by_id.values()
             if c["name"] in ctx.canteens and it["role"] != Role.PACKAGING
             and it["ai"].get("is_subsidy_eligible", True) and dec(it["price"]) >= missing
             and not ctx.banned & {a["code"] for a in it["allergens"]}),
            key=lambda it: it["price"])
        out, seen = [], set()
        for it in candidates:
            if it["name"] in seen:
                continue
            seen.add(it["name"])
            price = dec(it["price"])
            out.append({"id": it["id"], "name": it["name"], "price": float(price),
                        "pay_after": ctx.pay_after(ctx.total + price, day_value_after),
                        "canteen": ctx.by_id[it["id"]][1]["name"]})
            if len(out) == MAX_TIPS:
                break
        return out

    def _next_threshold(self, ctx: CartContext, band: BandResult) -> dict:
        missing = band.next_lo - ctx.eligible
        value_after = SUBSIDY_VALUE * ((band.count or 0) + 1)
        return {"threshold": float(band.next_lo), "missing": float(missing), "gain": float(SUBSIDY_VALUE),
                "band_lo": float(band.lo or 0), "suggestions": self._suggestions(ctx, missing, value_after)}

    def _gap_variants(self, ctx: CartContext, band: BandResult) -> dict:
        """Non-ideal A: súčet v diere tabuľky -> nehádame, ponúkneme 2 bezpečné varianty."""
        below, above = band.below, band.above
        over = ctx.eligible - below.hi  # koľko treba ubrať do nižšieho pásma
        removable = sorted((line for line in ctx.lines if line["eligible"]
                            and over <= dec(line["price"]) <= ctx.eligible - below.lo), key=lambda line: line["price"])
        return {
            "range": f"{eur(below.hi + CENT)} - {eur(above.lo - CENT)}",
            "below": {"band": f"{eur(below.lo)} - {eur(below.hi)}", "subsidies": below.count,
                      "remove_at_least": float(over),
                      "remove": [{"id": line["id"], "name": line["name"], "price": line["price"],
                                  "pay_after": ctx.pay_after(ctx.total - dec(line["price"]), SUBSIDY_VALUE * below.count)}
                                 for line in removable[:2]]},
            "above": {"band": f"{eur(above.lo)}+", "subsidies": above.count,
                      "add_at_least": float(above.lo - ctx.eligible),
                      "add": self._suggestions(ctx, above.lo - ctx.eligible, SUBSIDY_VALUE * above.count)},
        }

    # --- upozornenia
    @staticmethod
    def _threshold_warnings(band: BandResult, nxt: dict) -> list[dict]:
        missing = dec(nxt["missing"])
        if band.count == 0:
            return [{"level": "warn", "text": f"Si {eur(missing)} pod hranicou {eur(nxt['threshold'])} - bez dotácie."}]
        if missing <= TIP_SHOW_MAX:
            return [{"level": "tip", "text": f"Pridaj čokoľvek za {eur(missing)} a získaš ďalších +{eur(SUBSIDY_VALUE)}."}]
        return []

    def _info_warnings(self, ctx: CartContext, band: BandResult, uid: int | None) -> list[dict]:
        out = []
        if band.status == "ok" and ctx.eligible - band.lo <= JUST_ABOVE:
            out.append({"level": "ok", "text": f"Tesne nad prahom {eur(band.lo)} - dotáciu využívaš naplno."})
        if (band.count or 0) > 2:
            out.append({"level": "info", "text": "Viac ako 2 dotácie za deň čerpáš z mesačného limitu (pracovné dni × 2)."})
        if any(not line["eligible"] for line in ctx.lines):
            out.append({"level": "info", "text": "Obaly a zálohované PET fľaše sa do dotácie nepočítajú."})
        if ctx.prior:
            out.append({"level": "info", "text": f"Započítané dnešné nákupy z evidencie: {eur(ctx.prior)}."})
        if uid is not None:
            month = self.ledger.month(uid, ctx.menu["date"][:7], exclude_date=ctx.menu["date"])
            if band.count is not None and month["earned"] + band.count > month["limit"]:  # non-ideal E
                out.append({"level": "warn", "text": f"Mesačný limit dotácií ({month['limit']}) je vyčerpaný - "
                                                     f"ďalšie dotácie tento mesiac už nedostaneš."})
        if ctx.missing_ids:
            out.append({"level": "warn",
                        "text": f"{len(ctx.missing_ids)} položiek už v lístku nie je, odstránil som ich."})
        return out


class EmptyCart(Exception):
    pass


class PurchaseService:
    """Potvrdenie košíka: simulovaná objednávka do evidencie (spec krok 7-8)."""

    def __init__(self, cart: CartService, ledger: LedgerRepository):
        self.cart = cart
        self.ledger = ledger

    def confirm(self, uid: int, date: str | None, items: list[tuple[str, int]], avoid_allergens: list[int]) -> dict:
        result = self.cart.simulate(uid, date, items, avoid_allergens)
        if not result["lines"]:
            raise EmptyCart("Košík je prázdny.")
        basket_id = self.ledger.add_purchase(uid, result["date"], result["lines"], result["total"],
                                             result["subsidies"], result["subsidy_value"])
        return {"basket_id": basket_id, "day": self.ledger.day(uid, result["date"])}
