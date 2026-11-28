// Plán na týždeň: automatické plánovanie obedov (Vypnuté / Ja schválim / Automaticky) a plán po dňoch.
// Plán nie je nákup - v jedálni študent len pípne kartu a nákup potvrdí v appke („Pridať nákup“).

import {api} from "../api.js";
import {EVENTS, emit, prefs, state} from "../state.js";
import {$, esc, eur, selectSegment} from "../util.js";
import {renderCalendar} from "./calendar.js";

const MODES = [["off", "Vypnuté"], ["review", "Ja schválim"], ["auto", "Automaticky"]];
const DAY_NAMES = ["Ne", "Po", "Ut", "St", "Št", "Pi", "So"];
const STATUS = {proposed: ["Čaká na schválenie", "wait"], approved: ["V kalendári", "ok"], skipped: ["Vynechaný", "off"]};
let week = null;
let reloadTimer;

export function initPlan() {
  $("#planPanel").addEventListener("click", onClick);
}

/** Načíta plán (po prihlásení, zmene režimu alebo preferencií). */
export async function loadPlan() {
  if (!state.profile) {
    week = null;
    return renderPlan();
  }
  try {
    week = await api.plan();
  } catch {
    week = null;  // napr. výpadok DB: panel ukáže iba prepínač
  }
  renderPlan();
}

/** Po zmene preferencií server zahodí neschválené návrhy; počkáme na uloženie formulára (debounce). */
export function reloadPlanSoon() {
  clearTimeout(reloadTimer);
  reloadTimer = setTimeout(loadPlan, 900);
}

function renderPlan() {
  const box = $("#planPanel");
  box.hidden = !state.profile;
  if (box.hidden) return;
  const body = $("#planBody");
  const mode = prefs().auto_plan || "off";
  const days = week?.mode === mode ? week.days : [];
  const waiting = days.filter(d => d.plan?.status === "proposed" && !d.bought).length;
  body.innerHTML = `
    <h2>Plán na týždeň</h2>
    <div class="seg plan-mode" role="group" aria-label="Automatické plánovanie">
      ${MODES.map(([v, label]) => `<button type="button" data-mode="${v}" class="${v === mode ? "on" : ""}">${label}</button>`).join("")}
    </div>
    <p class="hint">${hint(mode)}</p>
    ${days.length ? `<ul class="plan-days">${days.map(dayRow).join("")}</ul>` : ""}
    ${mode === "review" && waiting ? `<button type="button" class="go plan-all" data-all>Schváliť všetko (${waiting})</button>` : ""}
    ${mode !== "off" ? `<p class="hint">Plán nie je nákup: v jedálni pípneš kartu a nákup potvrdíš v appke.</p>` : ""}`;
}

function hint(mode) {
  if (mode === "review") return "Appka ti na každý deň navrhne obed podľa preferencií a obľúbených jedální. Schválené dni idú do kalendára.";
  if (mode === "auto") return "Appka ti na každý deň sama vyberie obed a dá ho rovno do kalendára. Hocikedy ho môžeš vymeniť.";
  return "Zapni a appka ti sama naplánuje obedy na celý týždeň podľa preferencií a obľúbených jedální.";
}

function dayRow(d) {
  const day = new Date(d.date + "T12:00:00");
  const label = `${DAY_NAMES[day.getDay()]} ${day.getDate()}. ${day.getMonth() + 1}.`;
  if (!d.plan) return `<li><b class="plan-day">${label}</b><span class="hint">Nevarí sa alebo nič nesedí s profilom.</span></li>`;
  const o = d.plan.option;
  const names = o.items.map(i => (i.qty > 1 ? `${i.qty}× ` : "") + i.name).join(", ");
  const [statusText, cls] = d.bought ? ["Kúpené", "ok"] : STATUS[d.plan.status];
  const actions = d.bought ? "" : `<span class="plan-acts">
      ${d.plan.status !== "approved" ? `<button type="button" data-act="approve" data-day="${d.date}" title="Schváliť">✓</button>` : ""}
      <button type="button" data-act="swap" data-day="${d.date}" title="Iný návrh">⟳</button>
      ${d.plan.status !== "skipped" ? `<button type="button" data-act="skip" data-day="${d.date}" title="V tento deň nie">✕</button>` : ""}
    </span>`;
  return `<li class="${d.plan.status === "skipped" ? "skipped" : ""}">
    <b class="plan-day">${label}</b>
    <span class="plan-meal">${esc(names)}<small>${esc(o.canteen || "")} · zaplatíš ${eur(o.pay)} · <i class="plan-st ${cls}">${statusText}</i></small></span>
    ${actions}</li>`;
}

async function onClick(e) {
  const modeBtn = e.target.closest("[data-mode]");
  const act = e.target.closest("[data-act]");
  const all = e.target.closest("[data-all]");
  if (!modeBtn && !act && !all) return;
  const box = $("#planPanel");
  box.classList.add("busy");
  try {
    if (modeBtn) {
      selectSegment(box.querySelector(".plan-mode"), modeBtn);
      state.profile.prefs = await api.savePrefs({...prefs(), auto_plan: modeBtn.dataset.mode});
      emit(EVENTS.PREFS_CHANGED);
      await loadPlan();
      renderCalendar();  // zapnutý plán = tlačidlá do kalendára, vypnutý = preč
    } else {
      week = act ? await api.planAction(act.dataset.day, act.dataset.act) : await api.planApproveAll();
      renderPlan();
    }
  } catch (err) {
    $("#planBody").insertAdjacentHTML("beforeend", `<p class="hint err">${esc(err.message)}</p>`);
  } finally {
    box.classList.remove("busy");
  }
}
