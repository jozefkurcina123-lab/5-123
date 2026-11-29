// AI odporúčanie: formulár (chuť, jedáleň, stupeň dotácie) a kartičky top 3 návrhov s panelom "Prečo?".

import {api} from "../api.js";
import {EVENTS, emit, prefs, state} from "../state.js";
import {$, decimalComma, esc, eur, macros, spinner, store, syncMulti} from "../util.js";
import {fillCart} from "./cart.js";

const CHIPS = ["niečo ľahké", "poriadne sa najesť", "kuracie", "sladké na koniec"];  // diéta je v profile
const MAX_CRAVING = 500;  // rovnaký limit, aký vynucuje API (schemas.RecommendRequest.craving)
const CRAVING_TOO_LONG = `Dopyt môže mať najviac ${MAX_CRAVING} znakov. Skráť ho a skús to znova.`;
// prahy pásiem z tabuľky TUKE (documentation.md kap. 2): n dotácií od daného dňového súčtu, 1 dotácia = 2,40 €
const TIER_THRESHOLDS = [4.20, 8.40, 12.60, 16.80];  // ponúkame 1. až 4. stupeň dotácie
const SUBSIDY = 2.40;
const plural = (n, one, few, many) => n === 1 ? one : n < 5 ? few : many;
const TIER_TITLES = ["Bez dotácie (rozpočet pod 4,20 €)", ...TIER_THRESHOLDS.map((_, i) => {
  const n = i + 1;
  return `${n} ${plural(n, "dotácia", "dotácie", "dotácií")} · ${eur(n * SUBSIDY)}`;
})];
const SIDE_DECIDED_BY = {rule: "pravidlo (AI súhlasí)", ai: "rozhodla AI", "ai-fix": "AI opravila pravidlo",
  default: "nikto nevedel, radšej s prílohou"};

export function initRecommend() {
  $("#chips").innerHTML = CHIPS.map(c => `<button class="chip">${c}</button>`).join("");
  $("#chips").addEventListener("click", e => {
    if (!e.target.matches(".chip")) return;
    const craving = $("#craving");
    craving.value = (craving.value.trim() ? craving.value.trim() + ", " : "") + e.target.textContent;
    updateCravingCount();
  });
  $("#tier").insertAdjacentHTML("beforeend", TIER_THRESHOLDS.map((t, i) =>
    `<option value="${i + 1}">${eur(t)} → −${eur((i + 1) * SUBSIDY)} (${i + 1}× dotácia)</option>`).join(""));
  $("#tier").value = state.tier;
  $("#tier").addEventListener("change", e => { state.tier = e.target.value; });
  $("#craving").addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) recommend(); });
  $("#craving").addEventListener("input", updateCravingCount);
  updateCravingCount();
  $("#go").addEventListener("click", recommend);
  $("#canteen").addEventListener("change", () => {
    // výber si pamätáme aj pre jedálne, ktoré dnes nevaria (zajtra sa zase ukážu zaškrtnuté)
    const shown = [...$("#canteen").querySelectorAll("input")];
    const hidden = store.get("canteens", []).filter(name => !shown.some(i => i.value === name));
    store.set("canteens", [...hidden, ...selectedCanteens()]);
  });
  $("#result").addEventListener("click", e => {
    const button = e.target.closest(".tocart");
    if (!button) return;
    fillCart(state.lastOptions[+button.dataset.opt]);
    location.hash = "#/";
  });
  clearResult();
}

/** Zaškrtávacia ponuka jedální pre nový deň (zachová výber, ak jedáleň v ten deň varí). */
export function fillCanteenSelect() {
  const saved = new Set(store.get("canteens", []));
  $("#canteen").innerHTML = state.menu.canteens.filter(c => c.items.length).map(c =>
    `<label><input type="checkbox" value="${esc(c.name)}"${saved.has(c.name) ? " checked" : ""}> ${esc(c.name)}</label>`).join("");
  syncMulti($("#canteen").closest("details"));
}

/** Zaškrtnuté jedálne; prázdne pole = všetky otvorené. */
const selectedCanteens = () => [...$("#canteen").querySelectorAll("input:checked")].map(i => i.value);

export function clearResult() {
  state.scores = {};
  state.picked = new Set();
  $("#result").innerHTML = `<div class="empty">Zatiaľ žiadne odporúčanie. Napíš, na čo máš chuť, a stlač <b>Vyskladaj mi jedlo</b>.</div>`;
}

/** Počítadlo znakov dopytu a hláška pri prekročení limitu API. */
function updateCravingCount() {
  const len = $("#craving").value.length;
  const over = len > MAX_CRAVING;
  const counter = $("#cravingCount");
  counter.textContent = `${len}/${MAX_CRAVING}`;
  counter.classList.toggle("over", over);
  showCravingErr(over ? CRAVING_TOO_LONG : "");
  return over;
}

function showCravingErr(msg) {
  const box = $("#cravingErr");
  box.hidden = !msg;
  box.textContent = msg || "";
  $("#craving").classList.toggle("invalid", Boolean(msg));
  $("#craving").setAttribute("aria-invalid", String(Boolean(msg)));
}

async function recommend() {
  // limit drží aj API; kontrolujeme vopred, aby sa nič neodosielalo a text ostal v poli
  if (updateCravingCount()) {
    $("#craving").focus();
    $("#result").innerHTML = `<div class="empty err">${esc(CRAVING_TOO_LONG)}</div>`;
    return;
  }
  const button = $("#go");
  button.disabled = true;
  button.innerHTML = spinner("AI vyberá…");
  $("#result").innerHTML = `<div class="empty">${spinner("Hodnotím jedlá podľa tvojej chuti a skladám kombinácie…")}</div>`;
  try {
    const d = await api.recommend({date: state.date, canteens: selectedCanteens(), craving: $("#craving").value,
                                   tier: state.tier, prefs: state.profile ? undefined : prefs()});
    state.scores = d.scores;
    state.picked = new Set((d.options[0]?.items || []).map(i => i.id));
    renderResult(d);
    emit(EVENTS.RECOMMENDED);
  } catch (e) {
    $("#result").innerHTML = `<div class="empty err">Chyba: ${esc(e.message)}</div>`;
  } finally {
    if (location.hash !== "#/odporucanie") location.hash = "#/odporucanie";
    button.disabled = false;
    button.textContent = "Vyskladaj mi jedlo";
  }
}

function renderResult(d) {
  state.lastOptions = d.options;
  if (!d.options.length) {
    $("#result").innerHTML = `<div class="empty">Nenašiel som kombináciu, ktorá by dosiahla dotáciu a sedela s tvojimi preferenciami.</div>`;
    return;
  }
  // sekcie podľa stupňa dotácie; v každej 3 víťazi rôznych kritérií
  // pri obľúbených jedálňach z profilu: najprv návrhy z nich, potom najlepšie zo všetkých
  const grouped = d.options.some(o => o.group === "preferred");
  const cardsHtml = cards => `<div class="opts">${cards.map(([o, i]) => optionCard(o, i)).join("")}</div>`;
  const sections = TIER_TITLES.map((_, tier) => {
    const cards = d.options.map((o, i) => [o, i]).filter(([o]) => o.tier === tier);
    if (!cards.length) return "";
    if (!grouped) return `<h3 class="tier-h">${TIER_TITLES[tier]}</h3>${cardsHtml(cards)}`;
    const groups = [["preferred", "Z tvojich obľúbených jedální"], ["all", "Najlepšie zo všetkých jedální"]]
      .map(([key, title]) => [key, title, cards.filter(([o]) => o.group === key)])
      .filter(([, , list]) => list.length)
      .map(([key, title, list]) => `<h4 class="group-h ${key}">${title}</h4>${cardsHtml(list)}`).join("");
    return `<h3 class="tier-h">${TIER_TITLES[tier]}</h3>${groups}`;
  }).join("");
  $("#result").innerHTML = `
    ${(d.notices || []).map(n => `<div class="warn warn">${esc(n)}</div>`).join("")}
    ${d.explanation ? `<div class="explain"><b>K návrhu „${esc(d.options[d.explained_index]?.criterion?.label || "")}“</b>${esc(d.explanation)}</div>` : ""}
    ${sections}
    <div class="hint" style="margin-top:8px">${d.seconds} s · ceny, prílohy a dotáciu počíta optimalizátor, AI len zohľadňuje tvoje preferencie.</div>`;
}

function optionCard(o, index) {
  const scale = o.threshold + 3;
  const criterion = o.criterion || {key: "", label: "", detail: ""};
  const meals = o.meals.map((meal, k) => mealBlock(o.meals.length > 1 ? `${k + 1}. jedlo` : "Jedlo", meal, sideNote(meal))).join("")
    + mealBlock(o.meals.length ? "Navyše" : "Sladký obed", o.extras, "", o.supplement);
  const n = o.nutrition;
  const sup = o.supplement;
  return `<article class="opt crit-${criterion.key}">
    <div class="crit"><b>${esc(criterion.label)}</b><span>${esc(criterion.detail)}</span></div>
    <div class="top">
      <div><div class="where">${esc(o.canteen)}${sup ? ` + ${esc(sup.canteen)}` : ""}</div><div class="hours">otvorené ${o.open}-${o.close}${sup ? ` · ${esc(sup.canteen)} ${sup.open}-${sup.close}` : ""}</div></div>
      <span class="badge t${o.tier}">${o.tier === 0 ? "bez dotácie" : `prah ${eur(o.threshold)}`}</span>
    </div>
    <div class="meals">${meals}</div>
    ${sup ? `<div class="side-note">${esc(sup.text)} Platíš v každej jedálni zvlášť, dotácia sa počíta zo súčtu za deň.</div>` : ""}
    ${o.craving_note ? `<div class="side-note">${esc(o.craving_note)}</div>` : ""}
    <div class="nutri" title="Odhad AI · najnižšia istota v kombinácii ${decimalComma(n.confidence)}">Odhad AI: ~${n.kcal} kcal · ${macros(n)}${n.unknown_items ? ` · ${n.unknown_items} položiek bez odhadu` : ""}</div>
    <div class="bar" title="Nákup vs. prah dotácie"><i style="width:${Math.min(100, o.total / scale * 100)}%"></i><s style="left:${o.threshold / scale * 100}%"></s></div>
    <div class="sum">
      <span class="muted">Spolu</span><span class="price">${eur(o.total)}</span>
      <span class="muted">Dotácia</span><span class="price">-${eur(o.refund)}</span>
      <span class="muted">Nad prahom</span><span class="price">${eur(o.overshoot)}</span>
      <span><b>Zaplatíš</b></span><span class="price pay">${eur(o.pay)}</span>
    </div>
    ${whyPanel(o)}
    <button class="tocart" data-opt="${index}">Vložiť do košíka</button>
  </article>`;
}

function mealBlock(title, items, note = "", supplement = null) {
  if (!items.length) return "";
  const from = it => supplement && it.id === supplement.item.id ? ` <span class="tag treat" title="Táto položka je z inej jedálne">${esc(supplement.canteen)}</span>` : "";
  const rows = items.map(it => `<li><span>${esc(it.name)}${from(it)}</span><span class="price">${eur(it.price)}</span></li>`).join("");
  return `<div class="meal"><div class="meal-h">${title}</div><ul>${rows}</ul>${note}</div>`;
}

/** Ak o prílohe nerozhodlo samotné pravidlo, povieme kto a prečo. */
function sideNote(meal) {
  const main = meal[0];
  if (!main || main.role !== "main" || main.side_src === "rule") return "";
  const what = main.needs_side ? "s prílohou" : "bez prílohy";
  const why = main.side_reason ? `: ${esc(main.side_reason)}` : "";
  if (main.side_src === "ai-fix") return `<div class="side-note">AI opravila pravidlo, ${what}${why}</div>`;
  if (main.side_src === "ai") return `<div class="side-note">Pravidlo nevedelo, AI rozhodla ${what}${why}</div>`;
  return `<div class="side-note">Nevedelo pravidlo ani AI, preto radšej s prílohou.</div>`;
}

// --- panel "Prečo tento výber?": každý údaj s pôvodom Merané / Odhad AI / Simulácia (spec kap. 7)

const SOURCE = {
  measured: `<span class="src m" title="Cena z webu jedalen.tuke.sk">Merané</span>`,
  ai: confidence => `<span class="src a" title="Odhad AI">Odhad AI${confidence != null ? ` · istota ${decimalComma(confidence)}` : ""}</span>`,
  simulated: `<span class="src s" title="Vypočítané podľa tabuľky dotácií TUKE">Simulácia</span>`,
};

function whyPanel(o) {
  const w = o.why;
  const when = new Date(w.prices.scraped_at).toLocaleString("sk-SK", {day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit"});
  const prices = w.prices.items.map(p => `<li>${p.qty > 1 ? p.qty + "× " : ""}${esc(p.name)} <span class="price">${eur(p.price * p.qty)}</span></li>`).join("");
  const next = w.next ? `<p>Do ďalšej dotácie (${eur(w.next.threshold)}) chýba <b>${eur(w.next.missing)}</b>${w.next.tip
    ? ` - dorovná to napr. ${esc(w.next.tip.name)} za ${eur(w.next.tip.price)} (+2,40 € dotácia).` : "."}</p>` : "";
  const rejected = w.rejected.length ? `<h4>Zamietnuté alternatívy</h4><ul>${w.rejected.map(r =>
    `<li>${esc(r.name)} <span class="price">${eur(r.price)}</span><br><small>${esc(r.reason)}</small></li>`).join("")}</ul>` : "";
  return `<details class="why"><summary>Prečo tento výber?</summary>
    <div class="labels"><span class="src d">Návrh</span>${SOURCE.simulated}${SOURCE.ai(w.estimate_confidence)}<span class="src s">Dotácia očakávaná</span></div>
    <h4>Ceny ${SOURCE.measured}</h4>
    <p class="muted">${w.prices.source === "live" ? "Načítané live" : "Z uloženej kópie"} z jedalen.tuke.sk, ${when}.</p>
    <ul>${prices}</ul>
    <h4>Výpočet dotácie ${SOURCE.simulated}</h4>
    <p>Denný súčet <b>${eur(w.calc.total)}</b> patrí do pásma <b>${w.calc.range}</b> → ${w.calc.count} ${w.calc.count === 1 ? "dotácia" : "dotácie"}.<br>
    Vzorec: počet dotácií × 2,40 € = <b>${w.calc.formula}</b>. Pripíše sa po polnočnom reporte.</p>
    ${next}
    <h4>Prílohy</h4><ul>${w.sides.map(sideExplanation).join("")}</ul>
    <h4>Makrá ${SOURCE.ai(w.estimate_confidence)}</h4>
    <p>~${o.nutrition.kcal} kcal · bielkoviny ${o.nutrition.protein_g} g · sacharidy ${o.nutrition.carbs_g ?? "?"} g · tuky ${o.nutrition.fat_g ?? "?"} g · vláknina ${o.nutrition.fiber_g ?? "?"} g · cukry ${o.nutrition.sugar_g ?? "?"} g · soľ ${o.nutrition.salt_g ?? "?"} g. AI odhad z názvu a gramáže, nie meranie.</p>
    ${rejected}
  </details>`;
}

function sideExplanation(s) {
  const who = SIDE_DECIDED_BY[s.src] || s.src;
  const reason = s.reason ? ` - ${esc(s.reason)}` : "";
  return s.side
    ? `<li><b>${esc(s.main)}</b> + ${esc(s.side)} · párovanie ${s.pair_score}/10 ${SOURCE.ai()}<br><small>príloha nutná: ${who}${reason}</small></li>`
    : `<li><b>${esc(s.main)}</b> bez prílohy<br><small>${who}${reason}</small></li>`;
}
