"""Voľný text preferencií ("nemám rád brokolicu", "chuť na kuracie") -> zhoda 0-10 a krátke vysvetlenie."""
from __future__ import annotations

from ..money import eur
from .client import LLMClient

NEUTRAL = 5.0

MATCH_SYSTEM = """Si asistent v študentskej jedálni TUKE. Dostaneš zoznam položiek z jedálneho lístka,
zoznam vecí, ktoré používateľ NEMÁ RÁD, a jeho dnešnú chuť. NEHODNOŤ, či je jedlo dobré alebo chutné.
Pre KAŽDÚ položku urči zhodu match (0-10):
- 0 = obsahuje alebo súvisí s tým, čo používateľ NEMÁ RÁD (musí byť vylúčené).
- 1-4 = čiastočne ide proti preferenciám.
- 5 = neutrálne (netýka sa ani toho, čo nemá rád, ani dnešnej chuti).
- 6-10 = zodpovedá dnešnej chuti (10 = presne to, čo chce).
Posudzuj, čím položka v skutočnosti JE a ako sa podáva, nie len podľa názvu alebo kategórie lístka. Keď chce
používateľ niečo sladké, dezert alebo sladký záver, zhoda 6-10 patrí iba samostatnej sladkej maškrte, ktorú si
človek dá po jedle (koláč, závin, zákusok, roláda, puding, palacinky). Príloha alebo doplnok k hlavnému jedlu
(kompót, šalát, nakladaná zelenina, ovocie ako obloha, chlieb, ryža, omáčka) NIE JE sladká maškrta, aj keď je
sladká alebo je v lístku pod "dezerty": dostane najviac 4.
Skratky: Brav.=bravčové, Kur.=kuracie, Hov.=hovädzie, Pol.=polievka, Var.=varené, polot.=polotovar.
Odpovedz IBA JSON: {"items":[{"id":"i1","match":5}]}"""

EXPLAIN_SYSTEM = """Si priateľský asistent v jedálni. Po slovensky, 2-3 vety, bez odrážok, bez emoji.
Vysvetli, ako VYBRANÝ návrh zodpovedá tomu, čo používateľ napísal, a ako využíva dotáciu.
Nehodnoť chuť ani kvalitu jedla (žiadne "chutné", "šťavnaté", "harmónia"). Čísla ber presne zo vstupu.
Tvrď iba to, čo je vo vstupe. Netvrď, že niečo v ponuke nie je - poznáš len návrhy zo vstupu, nie celý lístok.
Výnimka: vety v riadku "Overené z lístka" sú skontrolované proti celému lístku - povedz ich vlastnými slovami
(nepíš "overené z lístka" ani že ti to niekto povedal). Keď hovoríš, čo v ponuke nie je, nemenuj jedálne.
Netvrď, že je nejaká položka sladká, ak to nie je v riadku "Overené z lístka" (príloha ako zemiaky či ryža sladká nie je).
Tykaj. Dotáciu vracia univerzita, nie ty."""


class PreferenceMatcher:
    def __init__(self, llm: LLMClient):
        self.llm = llm
        self._memo: dict[tuple, dict[str, float]] = {}  # rovnaká otázka = rovnaká odpoveď (aj bez čakania na AI)

    def match(self, items: list[dict], dislikes: str, craving: str) -> dict[str, float]:
        """{id položky: zhoda 0-10}. Rovnaké názvy hodnotí AI raz. Bez preferencií všetko neutrálne."""
        if not (dislikes.strip() or craving.strip()) or not items:
            return {it["id"]: NEUTRAL for it in items}
        representative: dict[str, dict] = {}
        for it in items:
            representative.setdefault(it["name"], it)
        key = (tuple(sorted(representative)), dislikes.strip(), craving.strip())
        if key in self._memo:
            by_name = self._memo[key]
            return {it["id"]: by_name.get(it["name"], NEUTRAL) for it in items}
        lines = "\n".join(f'{it["id"]} | {it["category"]} | {it["name"]}' for it in representative.values())
        user = (f"Čo používateľ NEMÁ RÁD (dať match 0): {dislikes or '(nič)'}\n"
                f"Dnešná chuť (čo chce): {craving or '(nič špecifické)'}\n\nPoložky (id | kategória | názov):\n{lines}")
        try:
            parsed = {str(x["id"]): x for x in
                      self.llm.complete_json(MATCH_SYSTEM, user, temperature=0).get("items", [])}
        except (ValueError, KeyError, TypeError):  # nevalidný JSON -> neutrálne (a nezapamätá sa)
            return {it["id"]: NEUTRAL for it in items}
        by_name = {name: _clamp(parsed.get(rep["id"], {}).get("match", NEUTRAL)) for name, rep in representative.items()}
        self._memo[key] = by_name
        return {it["id"]: by_name[it["name"]] for it in items}

    def explain(self, option: dict, others: list[dict], dislikes: str, craving: str, facts: list[str] = ()) -> str:
        """2-3 vety, ako vybraný návrh sedí s preferenciami a dotáciou. Ostatné návrhy sú kontext,
        aby AI netvrdila, že niečo v ponuke nie je; `facts` sú overené z celého lístka (napr. "sladké
        hlavné jedlo dnes nie je") a tie povedať smie. Prázdne pri chybe AI."""
        describe = lambda o: ", ".join(f'{i["qty"]}x {i["name"]}' for i in o["items"]) + f" ({o['canteen']})"
        alternatives = "\n".join(f"- {describe(o)}" for o in others if o is not option) or "-"
        user = (f"Čo nemá rád: {dislikes or '-'}; dnešná chuť: {craving or '-'}.\n"
                f"VYBRANÝ návrh: {describe(option)}. Spolu {eur(option['total'])}, "
                f"prah dotácie {eur(option['threshold'])}, vrátia {eur(option['refund'])}, "
                f"reálne zaplatí {eur(option['pay'])}.\nOstatné návrhy (iba kontext):\n{alternatives}")
        if facts:
            user += "\nOverené z lístka: " + " ".join(facts)
        try:
            return self.llm.complete(EXPLAIN_SYSTEM, user).strip()
        except Exception:
            return ""


def _clamp(value) -> float:
    try:
        return max(0.0, min(10.0, float(value)))
    except (TypeError, ValueError):
        return NEUTRAL
