import pytest

from jedalen.menu.parser import StructureChanged, parse_menu, parse_price

HTML = """<html><body>
<a href="/jedalny-listok/2026-11-30">Pondelok 30.11.2026</a>
<h1>Jedálny lístok (30.11.2026)</h1>
<div class="jedalen-small jedalen-zelena"><h2>Bistro ZP</h2>
 <div class="group"><div class="row"><div class="header">Mäsité jedlá</div></div>
  <div class="row has_popup"><div class="data">Kur.steak 110g <span class="alergens"><abbr title="Mlieko">7</abbr></span></div>
   <div class="data">4,15 €</div></div></div>
 <ul><li class="start" data-time="10:00:00"></li><li class="end" data-time="14:00:00"></li></ul>
</div></body></html>"""


def test_parse_menu():
    menu = parse_menu(HTML, None)
    assert menu["date"] == "2026-11-30"
    canteen = menu["canteens"][0]
    assert (canteen["name"], canteen["color"], canteen["open"], canteen["close"]) == ("Bistro ZP", "#00934b", "10:00", "14:00")
    assert canteen["items"] == [{"id": "i1", "name": "Kur.steak 110g", "category": "Mäsité jedlá", "price": 4.15,
                                 "allergens": [{"code": 7, "name": "Mlieko"}], "role": "main"}]


def test_changed_structure_is_detected():
    with pytest.raises(StructureChanged):
        parse_menu("<html><body>Údržba</body></html>", None)


def test_parse_price():
    assert parse_price("4,15 €") == 4.15
    assert parse_price("—") is None


def test_menu_hash_ignores_volatile_popup_tokens():
    """Web TUKE dáva do data-popup nový token pri každom načítaní; lístok sa tým nemení."""
    from jedalen.menu.service import content_hash
    page = lambda token, price="4,15": HTML.replace('class="row has_popup"', f'class="row has_popup" data-popup="{token}"') \
        .replace("4,15", price)
    assert content_hash(parse_menu(page("aaa"), None)) == content_hash(parse_menu(page("bbb"), None))
    assert content_hash(parse_menu(page("aaa"), None)) != content_hash(parse_menu(page("aaa", "4,25"), None))
