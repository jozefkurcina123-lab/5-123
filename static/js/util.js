// Drobné pomôcky: DOM, formátovanie, localStorage.

export const $ = sel => document.querySelector(sel);
export const $$ = sel => [...document.querySelectorAll(sel)];

/** Escapovanie textu do HTML (všetko z API a od používateľa ide cez esc). */
export const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

/** 4.2 -> "4,20 €" */
export const eur = n => n.toFixed(2).replace(".", ",") + " €";

/** 0.85 -> "0,85" */
export const decimalComma = n => String(n).replace(".", ",");

/** "2026-11-30" -> "30. 11." */
export const dayMonth = iso => { const [, m, d] = iso.split("-"); return `${+d}. ${+m}.`; };

export const spinner = text => `<span class="spinner"></span>${text}`;

/** Prepínač typu segmented control: označí kliknuté tlačidlo a vráti jeho data-v. */
export function selectSegment(container, button) {
  container.querySelectorAll("button").forEach(b => b.classList.toggle("on", b === button));
  return button.dataset.v;
}

/** Text rozbaľovacieho výberu s checkboxmi (<details class="multi">): „Všetky otvorené“ / „Názov“ / „Názov + 2 ďalšie“. */
export function syncMulti(details) {
  const names = [...details.querySelectorAll("input:checked")].map(i => i.value);
  details.querySelector("summary").textContent = !names.length ? details.dataset.empty
    : names.length === 1 ? names[0] : `${names[0]} + ${names.length - 1} ${names.length === 2 ? "ďalšia" : names.length < 6 ? "ďalšie" : "ďalších"}`;
}

/**
 * Formát e-mailu - rovnaké pravidlo ako `normalize_email` na backende: lokálna časť, `@`,
 * doména s aspoň jednou bodkou a neprázdnymi časťami (`matus@t` neprejde, `matus@tuke.sk` áno).
 */
const EMAIL_RE = /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$/;
export const isEmail = value => EMAIL_RE.test(String(value ?? "").trim());
export const EMAIL_INVALID = "Zadaj platný e-mail (napr. matus@tuke.sk).";

/** Trvalé nastavenia prehliadača (profil, košík pre deň, jedáleň). */
export const store = {
  get: (key, fallback) => {
    try { return JSON.parse(localStorage.getItem("dotacka:" + key)) ?? fallback; } catch { return fallback; }
  },
  set: (key, value) => localStorage.setItem("dotacka:" + key, JSON.stringify(value)),
};

/** Makrá skrátene ako na obaloch v SK: „B 14 · S 90 · T 22 g“ (bielkoviny · sacharidy · tuky). */
export const macros = a => a.carbs_g == null
  ? `${Math.round(a.protein_g)} g bielkovín`  // staršia cache bez sacharidov a tukov
  : `B ${Math.round(a.protein_g)} · S ${Math.round(a.carbs_g)} · T ${Math.round(a.fat_g)} g`;
export const MACROS_TITLE = "B = bielkoviny, S = sacharidy, T = tuky (odhad AI na celú porciu)";

// --- tooltip stĺpcov grafov (graf týždňa vo výžive, dotácie v mesačnom reporte)
// Pláva nad stránkou (position: fixed), takže ho úzky graf nezúži: šírka podľa obsahu, vždy celý v okne.
const DAY_NAMES = ["Ne", "Po", "Ut", "St", "Št", "Pi", "So"];
let chartTip = null;

function hideChartTip() { if (chartTip) chartTip.hidden = true; }

/** Na stálom kontajneri (obsah sa môže prekresľovať) ukáže `data-tip` stĺpca `selector` pri myši. */
export function bindChartTooltip(container, selector) {
  if (container.dataset.tipBound) return;
  container.dataset.tipBound = "1";
  container.addEventListener("mousemove", e => {
    const col = e.target.closest(selector);
    if (!col?.dataset.tip) return hideChartTip();
    chartTip ||= document.body.appendChild(Object.assign(document.createElement("div"), {className: "chart-tip"}));
    chartTip.textContent = col.dataset.tip;
    chartTip.hidden = false;
    const gap = 14, edge = 8, w = chartTip.offsetWidth, h = chartTip.offsetHeight;
    let x = e.clientX + gap;
    if (x + w > innerWidth - edge) x = e.clientX - w - gap;  // pri pravom okraji naľavo od myši
    let y = e.clientY - h - gap;
    if (y < edge) y = e.clientY + gap + 6;                   // hore nie je miesto: pod myš
    chartTip.style.left = Math.max(edge, Math.min(x, innerWidth - w - edge)) + "px";
    chartTip.style.top = Math.max(edge, y) + "px";
  });
  container.addEventListener("mouseleave", hideChartTip);
  addEventListener("scroll", hideChartTip, {passive: true});
}

/** Text tooltipu dňa: dátum, koľko zaplatil, dotácia, objednávka a nákupy mimo košíka (riadky cez \n). */
export function dayTooltip(iso, money, items = [], more = []) {
  const day = new Date(iso + "T12:00:00");
  const lines = [`${DAY_NAMES[day.getDay()]} ${day.getDate()}. ${day.getMonth() + 1}. ${day.getFullYear()}`];
  if (money?.total) {
    if (money.gap) {
      lines.push(`Útrata ${eur(money.total)} · pásmo dotácie nie je v pravidlách TUKE definované`);
    } else {
      const n = money.subsidies;
      const subsidy = n ? `${n} ${n === 1 ? "dotácia" : n < 5 ? "dotácie" : "dotácií"} (${eur(money.subsidy_value)})` : "bez dotácie";
      lines.push(`Zaplatil ${eur(money.paid)} z ${eur(money.total)} · ${subsidy}`);
    }
  } else {
    lines.push("Bez nákupu");
  }
  if (items.length) lines.push("Objednávka: " + items.map(i => `${i.qty > 1 ? `${i.qty}× ` : ""}${i.name}`).join(", "));
  for (const e of money?.extra || []) lines.push(`+ ${e.note || "nákup"}${e.canteen ? ` (${e.canteen})` : ""}: ${eur(e.amount)}`);
  return [...lines, ...more].join("\n");
}
