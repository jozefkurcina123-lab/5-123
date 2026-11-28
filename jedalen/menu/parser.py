"""Parsovanie HTML stránky jedálneho lístka TUKE na čisté dáta."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .roles import role_for

# farby jedální rovnaké ako na jedalen.tuke.sk (trieda jedalen-<farba>)
CANTEEN_COLORS = {"hneda": "#b77c3a", "zelena": "#00934b", "cervena": "#d02634",
                  "zlta": "#fdb927", "modra": "#068bd2", "fialova": "#8b2e83"}
DEFAULT_COLOR = "#a4a4a4"


class StructureChanged(Exception):
    """Stránka sa načítala, ale nevyzerá ako jedálny lístok (zmenená HTML štruktúra)."""


def parse_price(text: str) -> float | None:
    m = re.search(r"(\d+),(\d{2})\s*€", text)
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def parse_menu(html: str, requested_date: str | None) -> dict:
    """{date, days, canteens[{name, color, open, close, items[...], unpriced[...]}]}"""
    soup = BeautifulSoup(html, "html.parser")
    boxes = soup.select("div.jedalen-small")
    if not boxes:
        raise StructureChanged("na stránke chýbajú bloky jedální, HTML štruktúra sa asi zmenila")
    return {"date": _shown_date(soup) or requested_date, "days": _days(soup), "canteens": _canteens(boxes)}


def _days(soup: BeautifulSoup) -> list[dict]:
    days: list[dict] = []
    for a in soup.select('a[href^="/jedalny-listok/20"]'):
        date = a["href"].rsplit("/", 1)[-1]
        if all(d["date"] != date for d in days):
            days.append({"date": date, "label": " ".join(a.get_text(" ", strip=True).split())})
    return days


def _shown_date(soup: BeautifulSoup) -> str | None:
    title = soup.find(string=re.compile(r"Jedálny lístok \(\d"))
    m = re.search(r"\((\d{2})\.(\d{2})\.(\d{4})\)", title or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def _color(box) -> str:
    for cls in box.get("class", []):
        if cls.startswith("jedalen-") and cls.split("-", 1)[1] in CANTEEN_COLORS:
            return CANTEEN_COLORS[cls.split("-", 1)[1]]
    return DEFAULT_COLOR


def _canteens(boxes) -> list[dict]:
    canteens, next_id = [], 0
    for box in boxes:
        h2 = box.find("h2")
        if not h2:
            continue
        items, unpriced = [], []
        for group in box.select("div.group"):
            header = group.select_one(".header")
            category = header.get_text(strip=True) if header else ""
            for row in group.select("div.row.has_popup"):
                item = _item(row, category)
                if item is None:
                    continue
                if item["price"] is None:  # non-ideal D: bez ceny sa nedá započítať, len upozorníme
                    unpriced.append({"name": item["name"], "category": category})
                    continue
                next_id += 1
                items.append({"id": f"i{next_id}", **item})
        start, end = box.select_one("li.start"), box.select_one("li.end")
        canteens.append({
            "name": h2.get_text(strip=True),
            "color": _color(box),
            "open": start.get("data-time", "")[:5] if start else "",
            "close": end.get("data-time", "")[:5] if end else "",
            "items": items,
            "unpriced": unpriced,
        })
    return canteens


def _item(row, category: str) -> dict | None:
    cols = row.select("div.data")
    if len(cols) < 2:
        return None
    allergens = [{"code": int(ab.get_text(strip=True)), "name": ab.get("title", "")}
                 for ab in cols[0].select("abbr") if ab.get_text(strip=True).isdigit()]
    span = cols[0].select_one(".alergens")
    if span:
        span.extract()
    name = " ".join(cols[0].get_text(" ", strip=True).split())
    if not name:
        return None
    price = parse_price(cols[1].get_text())  # None = chýba cena (rieši _canteens)
    return {"name": name, "category": category, "price": price, "allergens": allergens,
            "role": str(role_for(category, name))}


def unpriced_warning(canteens: list[dict]) -> str | None:
    """Non-ideal D: upozornenie na položky bez ceny (do výpočtov sa nedostanú). None = všetko má cenu."""
    missing = [(u["name"], c["name"]) for c in canteens for u in c.get("unpriced", [])]
    if not missing:
        return None
    count = len(missing)
    noun = "položka" if count == 1 else "položky" if count < 5 else "položiek"
    names = ", ".join(f"{name} ({canteen})" for name, canteen in missing[:3]) + (" …" if count > 3 else "")
    return f"{count} {noun} bez ceny: {names}. Do výpočtov sa nezapočítava - over cenu v pokladni."
