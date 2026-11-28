// Sledovanie kcal a bielkovín: dnes zjedené (z potvrdených nákupov) + čo pribudne z košíka, a posledných 7 dní.
// Všetko je Odhad AI (spec kap. 7); jedlo bez odhadu sa nepočíta a panel to povie.

import {api} from "../api.js";
import {prefs, state} from "../state.js";
import {$, MACROS_TITLE, bindChartTooltip, dayTooltip, esc, macros} from "../util.js";

const DAY_NAMES = ["Ne", "Po", "Ut", "St", "Št", "Pi", "So"];
let data = null;   // posledná odpoveď /api/nutrition
let seq = 0;

/** Načíta zjedené za vybraný deň (po prihlásení, zmene dňa alebo nákupe). */
export async function loadNutrition() {
  if (!state.profile || !state.date) {
    data = null;
    return renderNutrition();
  }
  const mine = ++seq;
  try {
    const d = await api.nutrition(state.date);
    if (mine === seq) data = d;
  } catch {
    if (mine === seq) data = null;  // výpadok DB a pod.: panel sa skryje, appka ide ďalej
  }
  renderNutrition();
}

/** Prekreslí panel (aj bez načítania - napr. pri zmene košíka alebo cieľov v profile). */
export function renderNutrition() {
  const box = $("#nutritionPanel");
  bindChartTooltip(box, ".nut-col");
  box.hidden = !data || data.date !== state.date;
  if (box.hidden) return;
  const p = prefs();
  const cart = cartEstimate();
  const today = data.today;
  box.innerHTML = `
    <h2>${heading()} <span class="src a" title="Odhad AI${today.confidence != null ? ` · istota ${today.confidence}` : ""}">Odhad AI</span></h2>
    ${meter("kcal", today.kcal, cart.kcal, p.kcal_target, "kcal")}
    ${meter("bielkovín", today.protein_g, cart.protein_g, p.min_protein_g, "g")}
    ${otherMacros(today, cart)}
    ${!p.kcal_target && !p.min_protein_g ? `<a class="nut-goal" href="#/profil">Nastav si cieľ kalórií a bielkovín</a>` : ""}
    ${week()}
    ${today.items.length ? `<details class="nut-items"><summary>Čo som dnes zjedol (${today.items.length})</summary>
      <ul>${today.items.map(i => `<li><span>${i.qty > 1 ? `${i.qty}× ` : ""}${esc(i.name)}</span>
        <span title="${MACROS_TITLE}">${i.estimated ? `${i.kcal} kcal · ${macros(i)}` : `<i>bez odhadu</i>`}</span></li>`).join("")}</ul></details>` : ""}
    <div class="hint">Počíta sa jedlo potvrdené tlačidlom „Pridať nákup“.${today.unknown_items ? ` ${today.unknown_items} bez odhadu AI sa nepočíta.` : ""}</div>`;
}

/** „Dnes zjedené“, pre iný vybraný deň „Zjedené · Po 30. 11.“ */
function heading() {
  if (data.date === new Date().toLocaleDateString("sv-SE")) return "Dnes zjedené";
  const day = new Date(data.date + "T12:00:00");
  return `Zjedené · ${DAY_NAMES[day.getDay()]} ${day.getDate()}. ${day.getMonth() + 1}.`;
}

const NUTRIENTS = ["kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "salt_g"];
const SALT_LIMIT_G = 5;  // WHO: najviac 5 g soli denne

/** Odhad z aktuálneho košíka (ešte nekúpené) - z anotácií lístka vybraného dňa. */
function cartEstimate() {
  const sum = Object.fromEntries(NUTRIENTS.map(k => [k, 0]));
  for (const [id, qty] of state.cart) {
    const a = state.annotations[id];
    if (a && (a.status === "ok" || a.status === "low")) NUTRIENTS.forEach(k => { sum[k] += (a[k] || 0) * qty; });
  }
  return Object.fromEntries(NUTRIENTS.map(k => [k, k === "salt_g" ? Math.round(sum[k] * 10) / 10 : Math.round(sum[k])]));
}

/** Sacharidy (z toho cukry), tuky, vláknina, soľ (+ z košíka) a pásik: % energie z bielkovín / sacharidov / tukov. */
function otherMacros(t, cart) {
  const num = (key, v) => key === "salt_g" ? decimal(v) : fmt(v);
  const stat = (label, key, sub = "", cls = "", title = "") => `<div class="nut-stat ${cls}" title="${title}">
    <b>${num(key, t[key] ?? 0)}</b> g<span>${label}${cart[key] ? ` <em>+${num(key, cart[key])}</em>` : ""}</span>${sub}</div>`;
  const sugar = t.sugar_g != null ? `<small>z toho cukry ${fmt(t.sugar_g)} g</small>` : "";
  const salty = (t.salt_g || 0) + (cart.salt_g || 0) > SALT_LIMIT_G;
  const energy = {B: 4 * t.protein_g, S: 4 * t.carbs_g, T: 9 * t.fat_g};
  const total = energy.B + energy.S + energy.T;
  const pct = k => Math.round(energy[k] / total * 100);
  const split = total
    ? `<div class="nut-split" title="Podiel energie z bielkovín, sacharidov a tukov (odhad AI)">
        <i class="b" style="width:${pct("B")}%"></i><i class="s" style="width:${pct("S")}%"></i><i class="t" style="width:${pct("T")}%"></i></div>
       <div class="nut-legend"><span class="b">bielkoviny ${pct("B")} %</span><span class="s">sacharidy ${pct("S")} %</span><span class="t">tuky ${pct("T")} %</span></div>`
    : "";
  return `<div class="nut-stats">${stat("sacharidy", "carbs_g", sugar)}${stat("tuky", "fat_g")}${stat("vláknina", "fiber_g")}`
    + `${stat("soľ", "salt_g", salty ? `<small>nad ${SALT_LIMIT_G} g (WHO)</small>` : "", salty ? "warn-salt" : "",
              `WHO odporúča najviac ${SALT_LIMIT_G} g soli denne (odhad AI)`)}</div>${split}`;
}

const fmt = n => Math.round(n).toLocaleString("sk-SK");
const decimal = n => (Math.round(n * 10) / 10).toLocaleString("sk-SK");  // soľ: 2,4 g

/** Riadok s číslom a pásikom: zjedené (plné) + košík (svetlé) voči cieľu. Bez cieľa len čísla. */
function meter(label, eaten, inCart, target, unit) {
  const extra = inCart ? ` <span class="nut-cart">+${fmt(inCart)} v košíku</span>` : "";
  const goal = target ? `<span class="nut-target">cieľ ${fmt(target)} ${unit}</span>` : "";
  const scale = Math.max(target || 0, eaten + inCart, 1);
  const bar = target
    ? `<div class="nut-bar"><i style="width:${Math.min(100, eaten / scale * 100)}%"></i><b style="width:${Math.min(100 - eaten / scale * 100, inCart / scale * 100)}%"></b></div>`
    : "";
  return `<div class="nut-row"><div class="nut-line"><span><b>${fmt(eaten)}</b> ${unit === "kcal" ? "kcal" : `g ${label}`}${extra}</span>${goal}</div>${bar}</div>`;
}

/** Posledných 7 dní: stĺpce kcal (výška voči najvyššiemu dňu alebo cieľu) + priemer. */
function week() {
  const max = Math.max(prefs().kcal_target || 0, ...data.week.map(d => d.kcal), 1);
  const cols = data.week.map(d => {
    const day = new Date(d.date + "T12:00:00");
    return `<div class="nut-col ${d.date === data.date ? "on" : ""}" data-tip="${esc(weekTooltip(d))}">
      <i style="height:${Math.round(d.kcal / max * 100)}%"></i><span>${DAY_NAMES[day.getDay()]}</span></div>`;
  }).join("");
  const avg = data.average.days
    ? `Priemer ${fmt(data.average.kcal)} kcal · ${macros(data.average)} (${data.average.days} ${data.average.days === 1 ? "deň" : data.average.days < 5 ? "dni" : "dní"})`
    : "Za posledný týždeň zatiaľ nič z appky.";
  return `<div class="nut-week"><div class="nut-cols">${cols}</div><div class="hint">${avg}</div></div>`;
}

/** Tooltip stĺpca: dátum, peniaze, objednávka (spoločné s reportom) + kcal a makrá dňa. */
function weekTooltip(d) {
  return dayTooltip(d.date, d.money, d.items || [], d.has_data ? [`~${fmt(d.kcal)} kcal · ${macros(d)} (odhad AI)`] : []);
}
