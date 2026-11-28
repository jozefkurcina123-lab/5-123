// Mesačný report: získané vs. možné dotácie, nevyužitý potenciál a graf dotácií za pracovný deň.

import {api} from "../api.js";
import {state} from "../state.js";
import {$, dayMonth, esc, eur} from "../util.js";
import {openAuthModal} from "./profile.js";

const CHART_HEIGHT = 140;
const MIN_THRESHOLD = 4.2;

export async function loadReport() {
  if (!state.profile) {
    $("#report").innerHTML = `<div class="empty">Pre zobrazenie mesačného reportu sa <button type="button" class="link-btn" id="repLogin">prihlás</button>.</div>`;
    $("#repLogin").addEventListener("click", openAuthModal);
    return;
  }
  const r = await api.report();
  const [year, month] = r.month.split("-");
  $("#report").innerHTML = `
    <h2 class="rep-h">Mesačný report · ${esc(state.profile.name)} · ${+month}/${year} <span class="src s">Seed + simulované nákupy</span></h2>
    ${r.limit_reached ? `<div class="warn warn">Mesačný limit dotácií vyčerpaný (${r.limit}).</div>` : ""}
    ${tiles(r)}
    ${chart(r)}
    ${nearMissNote(r)}
    <details class="tbl"><summary>Tabuľka po dňoch</summary>${table(r)}</details>
    <div class="hint">Pracovné dni = pondelok až piatok, štátne sviatky nezohľadňujem. Limit = pracovné dni × 2 dotácie × 2,40 €.</div>`;
  bindTooltip();
}

const tiles = r => `<div class="tiles">
    <div class="tile"><span>Získané dotácie</span><b>${r.earned} <small>z ${r.limit}</small></b><em>${eur(r.earned_value)} z ${eur(r.max_value)}</em></div>
    <div class="tile"><span>Nevyužitý potenciál</span><b>${eur(r.unused_value)}</b><em>${r.unused} dotácií · ${r.workdays} prac. dní × 2</em></div>
    <div class="tile"><span>Doteraz nevyužité</span><b>${eur(r.unused_so_far_value)}</b><em>z ${r.possible_so_far} možných k dnešku</em></div>
    <div class="tile warnt"><span>Ušlo o pár centov</span><b>${eur(r.lost_by_near_miss)}</b><em>${r.near_miss.length} dni pod 4,20 €</em></div>
  </div>`;

/** Jedna séria (dotácie za deň) v jednej farbe, s vodiacimi čiarami po 1 dotácii a tooltipom. */
function chart(r) {
  const maxSubsidies = Math.max(2, ...r.days.map(d => d.subsidies));
  const unit = CHART_HEIGHT / maxSubsidies;
  const missed = new Set(r.near_miss.map(n => n.date));
  const gridlines = `repeating-linear-gradient(to top,transparent 0 ${unit - 1}px,var(--line) ${unit - 1}px ${unit}px)`;
  const bars = r.days.map(d => {
    const miss = missed.has(d.date);
    return `<div class="col ${d.future ? "future" : ""}" data-tip="${esc(barTooltip(d, miss))}">
      <div class="stack" style="height:${CHART_HEIGHT}px;background:${gridlines}">${d.subsidies ? `<i style="height:${d.subsidies * unit}px"></i>` : ""}${miss ? `<b class="miss">!</b>` : ""}</div>
      <span>${+d.date.split("-")[2]}</span></div>`;
  }).join("");
  const axis = Array.from({length: maxSubsidies}, (_, k) => `<span style="bottom:${(k + 1) * unit - 7}px">${k + 1}</span>`).join("");
  return `<div class="chart">
    <div class="chart-h">Dotácie za pracovný deň <span class="hint">! = dotácia ušla o pár centov</span></div>
    <div class="plotwrap"><div class="yaxis" style="height:${CHART_HEIGHT}px">${axis}<span style="bottom:-7px">0</span></div>
    <div class="plot">${bars}</div></div>
    <div class="tooltip" id="tip" hidden></div>
  </div>`;
}

function barTooltip(day, miss) {
  if (day.future) return `${dayMonth(day.date)} · ešte nebolo`;
  if (!day.eligible) return `${dayMonth(day.date)} · bez nákupu`;
  const subsidies = `${day.subsidies} ${day.subsidies === 1 ? "dotácia" : "dotácie"}`;
  return `${dayMonth(day.date)} · útrata ${eur(day.eligible)} · ${subsidies}${miss ? ` · ušla o ${eur(MIN_THRESHOLD - day.eligible)}` : ""}`;
}

function nearMissNote(r) {
  if (!r.near_miss.length) return "";
  const days = r.near_miss.map(n => `${dayMonth(n.date)} (chýbalo ${eur(n.missing)})`).join(", ");
  return `<div class="warn tip">Dotácia ti ušla: ${days}. S asistentom by si dorovnal a získal ${eur(r.lost_by_near_miss)}.</div>`;
}

function table(r) {
  const rows = r.days.filter(d => !d.future).map(d =>
    `<tr><td>${dayMonth(d.date)}</td><td class="num">${d.eligible ? eur(d.eligible) : "-"}</td><td class="num">${d.subsidies}</td></tr>`).join("");
  return `<table><tr><th>Deň</th><th class="num">Dotovateľná útrata</th><th class="num">Dotácie</th></tr>${rows}</table>`;
}

function bindTooltip() {
  const plot = $("#report .plot"), tip = $("#tip");
  plot.addEventListener("mousemove", e => {
    const col = e.target.closest(".col");
    if (!col) { tip.hidden = true; return; }
    tip.hidden = false;
    tip.textContent = col.dataset.tip;
    const box = plot.parentElement.getBoundingClientRect();
    tip.style.left = Math.min(e.clientX - box.left + 12, box.width - 220) + "px";
    tip.style.top = (e.clientY - box.top - 36) + "px";
  });
  plot.addEventListener("mouseleave", () => tip.hidden = true);
}
