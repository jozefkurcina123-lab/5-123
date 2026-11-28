// Jedálny lístok: výber dňa, stav dát (live/cache), okienka jedální a AI anotácie pri jedlách.

import {api} from "../api.js";
import {EVENTS, emit, prefs, state} from "../state.js";
import {$, MACROS_TITLE, decimalComma, esc, eur, macros, spinner} from "../util.js";
import {remapCart, toggleInCart} from "./cart.js";

export function initMenu() {
  $("#days").addEventListener("click", e => { if (e.target.dataset.d) loadMenu(e.target.dataset.d); });
  $("#menu").addEventListener("click", e => {
    const head = e.target.closest("[data-toggle]");
    if (head) return toggleCanteen(head.closest(".canteen"), head.dataset.toggle);
    const row = e.target.closest("[data-add]");
    if (row) toggleInCart(row.dataset.add);
  });
  setInterval(() => { if (!document.hidden) refreshTimelines(); }, 30000);  // otvorí/zatvorí sa počas dňa
}

// --- cache dní: aktuálny deň sa načíta hneď, ostatné na pozadí; preklikávanie dní potom nič nesťahuje.
// Ukladáme Promise, takže klik na deň, ktorý sa práve prednačítava, počká na ten istý request.
// Čas dát ukazuje ďalej #dataStatus, staré záznamy (> 10 min) sa pri kliknutí stiahnu nanovo.
const CACHE_MS = 10 * 60 * 1000;
const cache = new Map();  // dátum -> {at, menu: Promise, menuDone, annotations: Promise|null, annotationsDone}
let prefetched = false;

function entry(date) {
  const hit = date && cache.get(date);
  return hit && Date.now() - hit.at < CACHE_MS ? hit : null;
}

/** Lístok dňa (undefined = predvolený deň webu). Uloží sa pod skutočným dátumom z odpovede. */
function fetchMenu(date) {
  const hit = entry(date || state.homeDate);  // bez dátumu (klik na nadpis) = predvolený deň
  if (hit) return hit.menu;
  const request = api.menu(date);
  const fresh = {at: Date.now(), menu: request, menuDone: false, annotations: null, annotationsDone: false};
  if (date) cache.set(date, fresh);
  request.then(menu => {
    fresh.menuDone = true;
    if (!date) cache.set(menu.date, fresh);
  }, () => { if (cache.get(date) === fresh) cache.delete(date); });  // chyby necachujeme
  return request;
}

function fetchAnnotations(date) {
  const hit = entry(date);
  if (hit?.annotations) return hit.annotations;
  const request = api.annotations(date);
  if (hit) {
    hit.annotations = request;
    request.then(() => { hit.annotationsDone = true; }, () => { if (hit.annotations === request) hit.annotations = null; });
  }
  return request;
}

/** Ostatné zverejnené dni jeden po druhom (nech nezaťažujeme web TUKE); zlyhanie dňa sa skúsi znova pri kliknutí. */
async function prefetchDays() {
  if (prefetched || !state.menu) return;
  prefetched = true;
  for (const day of state.menu.days.map(d => d.date)) {
    try {
      await fetchMenu(day);
      await fetchAnnotations(day);
    } catch { /* ticho preskočiť */ }
  }
}

export async function loadMenu(date) {
  if (!entry(date)?.menuDone) $("#menu").innerHTML = `<div class="hint">${spinner("Načítavam jedálny lístok…")}</div>`;
  try {
    state.menu = await fetchMenu(date);
  } catch (e) {
    $("#menu").innerHTML = `<div class="empty err">${esc(e.message)}</div>`;
    showBanner(`<b>Live načítanie zlyhalo</b> a pre tento deň nemám uloženú kópiu lístka.`);
    return;
  }
  state.date = state.menu.date;
  if (!date) state.homeDate = state.date;
  state.annotations = {};
  $("#days").innerHTML = state.menu.days.map(d =>
    `<button data-d="${d.date}" class="${d.date === state.date ? "on" : ""}" title="${esc(d.label)}">${shortDay(d.date)}</button>`).join("");
  renderDataStatus();
  emit(EVENTS.MENU_LOADED);
  loadAnnotations(state.date);
}

// --- obnova každú minútu: server sám sťahuje web TUKE (MENU_REFRESH_SECONDS), stránka si len vypýta novú verziu.
const REFRESH_MS = 60 * 1000;
let lastRefresh = 0;

export function startAutoRefresh() {
  setInterval(refreshMenu, REFRESH_MS);
  document.addEventListener("visibilitychange", () => { if (Date.now() - lastRefresh > REFRESH_MS) refreshMenu(); });
}

async function refreshMenu() {
  if (document.visibilityState !== "visible" || !state.menu) return;  // skrytá karta nič nesťahuje
  lastRefresh = Date.now();
  const date = state.date, old = state.menu;
  let menu;
  try {
    menu = await api.menu(date);
  } catch { return; }  // výpadok siete: skúsi sa o minútu
  if (date !== state.date || old !== state.menu || menu.date !== date) return;  // medzitým prepnutý deň
  // content_hash = samotná ponuka; raw_hash HTML sa na webe TUKE mení pri každom stiahnutí (token v jedlách)
  const changed = (menu.content_hash || menu.raw_hash) !== (old.content_hash || old.raw_hash);
  cache.set(date, {at: Date.now(), menu: Promise.resolve(menu), menuDone: true,
    annotations: changed ? null : entry(date)?.annotations || null, annotationsDone: !changed && !!entry(date)?.annotationsDone});
  state.menu = menu;
  renderDataStatus();  // posunie čas "Aktuálne ceny · HH:MM" (alebo ukáže banner uloženej kópie)
  if (!changed) return;
  const gone = remapCart(old, menu);
  state.annotations = remapIds(state.annotations, old, menu);  // AI riadky nepreskočia na iné jedlá, kým dobehnú nové
  const hadResult = state.picked.size > 0;
  emit(EVENTS.MENU_REFRESHED);  // zmaže aj odporúčanie: jeho položky a ceny patria k starej verzii lístka
  const notes = [gone.length && `${esc(gone.join(", "))} už nie je v ponuke, odobral som z košíka.`,
    hadResult && "Odporúčanie treba vyskladať znova."].filter(Boolean);
  if (notes.length) showBanner(`<b>Ponuka sa práve zmenila.</b> ${notes.join(" ")}`);
  loadAnnotations(date, true);
}

/** {staré id: hodnota} -> {nové id: hodnota} cez (jedáleň, názov); jedlá, ktoré zmizli, vypadnú. */
function remapIds(byId, oldMenu, newMenu) {
  const idOf = new Map();
  for (const c of newMenu.canteens) for (const it of c.items) idOf.set(`${c.name}\n${it.name}`, it.id);
  const out = {};
  for (const c of oldMenu.canteens) for (const it of c.items) {
    const next = idOf.get(`${c.name}\n${it.name}`);
    if (next && byId[it.id]) out[next] = byId[it.id];
  }
  return out;
}

/** "2026-12-02" -> "Dnes" / "Zajtra" / "St 2. 12." (celý názov dňa je v title). */
function shortDay(iso) {
  const day = new Date(iso + "T12:00:00");
  const today = new Date(); today.setHours(12, 0, 0, 0);
  const diff = Math.round((day - today) / 86400000);
  if (diff === 0) return "Dnes";
  if (diff === 1) return "Zajtra";
  return `${["Ne", "Po", "Ut", "St", "Št", "Pi", "So"][day.getDay()]} ${day.getDate()}. ${day.getMonth() + 1}.`;
}

function showBanner(html) {
  $("#banner").hidden = !html;
  $("#banner").innerHTML = html || "";
}

/** Stav dát: live vs. uložená kópia pri výpadku webu (non-ideal B). */
function renderDataStatus() {
  const scraped = new Date(state.menu.scraped_at);
  const isToday = scraped.toDateString() === new Date().toDateString();
  const when = scraped.toLocaleTimeString("sk-SK", {hour: "2-digit", minute: "2-digit"})
    + (isToday ? "" : " " + scraped.toLocaleDateString("sk-SK", {day: "numeric", month: "numeric"}));
  const live = state.menu.source === "live";
  $("#dataStatus").innerHTML = `<span class="live-dot ${live ? "" : "cache"}"></span>`
    + (live ? `<span title="Ceny priamo z jedalen.tuke.sk (merané)">Aktuálne ceny · ${when}</span>` : `Uložená kópia z ${when}`);
  showBanner(live ? "" : `<b>Live načítanie zlyhalo</b> - používam uložené dáta z ${when}. Ceny a ponuka nemusia byť aktuálne.`);
}

/** AI anotácia (diéta, bielkoviny, kcal) dobieha na pozadí; z cache je okamžitá. */
async function loadAnnotations(date, quiet = false) {
  if (!quiet && !entry(date)?.annotationsDone) $("#annStatus").innerHTML = spinner("AI odhaduje bielkoviny a kalórie…");
  try {
    const d = await fetchAnnotations(date);
    if (date !== state.date) return;  // medzitým prepnutý deň
    state.annotations = d.items;
    $("#annStatus").textContent = "";  // "Odhad AI" je pri každom jedle; jedlá bez odhadu majú "neznáme makrá"
    renderMenu();
    emit(EVENTS.ANNOTATED);
  } catch (e) {
    if (date === state.date) $("#annStatus").innerHTML = `<span class="err">AI anotácia zlyhala: ${esc(e.message)}</span>`;
  }
  prefetchDays();  // až po aktuálnom dni, nech ho pozadie nespomalí (beží raz za načítanie stránky)
}

// Na mobile (CSS ≤ 880px) sú obľúbené jedálne z profilu prvé a rozbalené, ostatné zbalené.
// Ručné rozbalenie/zbalenie si pamätáme, kým stránka beží (renderMenu sa volá po každej zmene košíka).
const toggled = new Map();  // názov jedálne -> zbalená?

function isCollapsed(name, preferred) {
  if (toggled.has(name)) return toggled.get(name);
  return preferred.length > 0 && !preferred.includes(name);  // bez obľúbených je všetko rozbalené
}

function toggleCanteen(box, name) {
  const collapsed = !box.classList.contains("collapsed");
  toggled.set(name, collapsed);
  box.classList.toggle("collapsed", collapsed);
  box.querySelector("[data-toggle]").setAttribute("aria-expanded", String(!collapsed));
}

export function renderMenu() {
  if (!state.menu) return;
  const preferred = prefs().preferred_canteens || [];
  const rank = c => preferred.includes(c.name) ? 0 : 1;
  const canteens = state.menu.canteens.filter(c => c.items.length).sort((a, b) => rank(a) - rank(b));  // stabilné
  $("#menu").innerHTML = canteens.map(c => canteenBox(c, preferred.includes(c.name), isCollapsed(c.name, preferred))).join("")
    || `<div class="empty">V tento deň nie je žiadna ponuka.</div>`;
}

function canteenBox(canteen, favourite = false, collapsed = false) {
  const groups = [];
  for (const item of canteen.items) {
    if (item.role === "packaging") continue;
    if (!groups.length || groups.at(-1).category !== item.category) groups.push({category: item.category, items: []});
    groups.at(-1).items.push(item);
  }
  const body = groups.map(g => `<div class="group"><div class="cat">${esc(g.category)}</div>${g.items.map(menuRow).join("")}</div>`).join("");
  const count = canteen.items.filter(it => it.role !== "packaging").length;
  return `<div class="canteen${collapsed ? " collapsed" : ""}" style="--c:${esc(canteen.color || "#a4a4a4")}">
    <div class="head" data-toggle="${esc(canteen.name)}" role="button" aria-expanded="${!collapsed}">
      <span>${favourite ? `<span class="fav" title="Obľúbená jedáleň">★</span> ` : ""}${esc(canteen.name)}</span>
      <span class="toggle-meta">${count} ${count === 1 ? "položka" : count < 5 ? "položky" : "položiek"} <span class="chev">▾</span></span>
    </div>
    <div class="scroll"><div class="cols">${body}</div></div>
    ${unpricedNote(canteen)}
    ${timeline(canteen)}
  </div>`;
}

/** Non-ideal D: položky bez ceny sa nedajú pridať do košíka ani započítať - aspoň o nich vieme. */
function unpricedNote(canteen) {
  const missing = canteen.unpriced || [];  // staršie uložené kópie lístka toto pole nemajú
  if (!missing.length) return "";
  const noun = missing.length === 1 ? "položka" : missing.length < 5 ? "položky" : "položiek";
  return `<div class="warn tip unpriced" title="${esc(missing.map(u => u.name).join(", "))}">
    ${missing.length} ${noun} bez ceny (${esc(missing.map(u => u.name).join(", "))}) - nezapočítané, over v pokladni.</div>`;
}

function menuRow(item) {
  const avoided = new Set(prefs().allergens);
  const excluded = item.allergens.some(a => avoided.has(a.code)) || state.scores[item.id]?.score === 0;
  const allergens = item.allergens.length
    ? `<span class="al" title="${esc(item.allergens.map(a => a.name).join(", "))}">${item.allergens.map(a => a.code).join(", ")}</span>` : "";
  const inCart = state.cart.has(item.id);
  const mismatch = !excluded && profileMismatch(item, state.annotations[item.id]);
  const classes = [excluded && "no", mismatch && "off", state.picked.has(item.id) && "pick", inCart && "incart"].filter(Boolean).join(" ");
  const title = mismatch ? `Nesedí s tvojím profilom (${mismatch}) - aj tak ho môžeš pridať` : inCart ? "Odobrať z košíka" : "Pridať do košíka";
  return `<div class="row ${classes}" data-add="${item.id}" title="${esc(title)}">
    <span><span class="check">${inCart ? "✓" : ""}</span>${esc(item.name)}${allergens}${aiLine(state.annotations[item.id])}</span>
    <span class="price">${eur(item.price)}</span></div>`;
}

/** Prečo jedlo nesedí s profilom (diéta, vynechané typy) - len stlmíme, nevylučujeme. "" = sedí. */
function profileMismatch(item, a) {
  const p = prefs();
  if (a && a.status !== "unknown") {
    if (p.diet === "vegan" && a.is_vegan === false) return "vegán";
    if (p.diet === "vegetarian" && a.is_vegetarian === false) return "vegetarián";
  }
  const skipped = {"polievky": "soup", "dezerty": "dessert", "šaláty": "salad", "nápoje": "drink"};
  const skip = (p.skip_types || []).find(t => skipped[t] === item.role);
  return skip ? `bez: ${skip}` : "";
}

/** Riadok s odhadom AI pod jedlom: diéta, bielkoviny, kcal a kto rozhodol o prílohe. */
function aiLine(a) {
  if (!a) return "";
  if (a.status === "unknown") return `<span class="ai unk" title="AI nevrátila platný odhad">neznáme makrá</span>`;
  const diet = a.is_vegan ? `<b class="veg">vegán</b>` : a.is_vegetarian ? `<b class="veg">vege</b>` : "";
  const eligibility = a.is_subsidy_eligible === false ? `<b class="noelig">bez dotácie</b>` : "";
  const side = a.role === "main" && a.side_src.startsWith("ai")
    ? ` · <span title="${esc(a.side_reason || "")}">${a.needs_side ? "s prílohou" : "bez prílohy"} (${a.side_src === "ai-fix" ? "AI opravila pravidlo" : "AI"})</span>` : "";
  const low = a.status === "low";
  return `<span class="ai ${low ? "low" : ""}" title="Odhad AI · istota ${decimalComma(a.confidence.toFixed(2))} · ${MACROS_TITLE}">${diet}${eligibility}`
    + `~${Math.round(a.kcal)} kcal · ${macros(a)}${side}${low ? " · nízka istota" : ""}</span>`;
}

const TZ = "Europe/Bratislava";

/** Terajšia minúta dňa v Europe/Bratislava, nezávisle od časového pásma prehliadača. */
function bratislavaNow() {
  const parts = new Intl.DateTimeFormat("sv-SE", {
    timeZone: TZ, hourCycle: "h23", hour: "2-digit", minute: "2-digit",
  }).formatToParts(new Date());
  const v = type => parts.find(p => p.type === type)?.value || "0";
  return Number(v("hour")) * 60 + Number(v("minute"));
}

const toMinutes = t => {
  const [h, m] = String(t || "").split(":");
  return (Number(h) || 0) * 60 + (Number(m) || 0);
};

/** Otvorené je v [open, close] ako na origináli; 00:00–00:00 = jedáleň v ten deň neotvára. */
function openingState(open, close) {
  const now = bratislavaNow();
  if (!open || !close) return {mode: "unknown", progress: 0};  // chýbajúce hodiny - nič netvrdíme
  const from = toMinutes(open), to = toMinutes(close);
  if (to <= from) return {mode: "closed", progress: 0};  // 00:00-00:00: v ten deň zatvorené
  if (now < from || now > to) return {mode: "closed", progress: 0};
  return {mode: "open", progress: (now - from) / (to - from) * 100};
}

/** Časová os otváracích hodín: čas otvorenia vľavo, súvislý pruh, čas zatvorenia vpravo. */
function timeline(canteen) {
  return `<div class="timeline" data-open="${esc(canteen.open || "")}" data-close="${esc(canteen.close || "")}">`
    + `${timelineInner(canteen.open, canteen.close)}</div>`;
}

/** Otvorené = farebná výplň pruhu podľa uplynutého času, zatvorené = celý pruh sivý s textom „Zatvorené“. */
function timelineInner(open, close) {
  const s = openingState(open, close);
  const bar = s.mode === "open"
    ? `<span class="rail"><i style="width:${s.progress.toFixed(1)}%"></i></span>`
    : s.mode === "closed"
      ? `<span class="rail off"><b class="closed">Zatvorené</b></span>`
      : `<span class="rail"></span>`;  // neznámy stav - prázdny pruh, bez tvrdenia o otvorení
  return `<span>${esc(open || "—")}</span>${bar}<span>${esc(close || "—")}</span>`;
}

const drawnTimelines = new WeakMap();  // element osi -> naposledy vykreslené vnútro

/** Stav otvorenia sa počas dňa mení - pruhy obnovujeme bez prekreslenia celého lístka. */
function refreshTimelines() {
  for (const el of document.querySelectorAll("#menu .timeline[data-open]")) {
    const html = timelineInner(el.dataset.open, el.dataset.close);
    if (drawnTimelines.get(el) !== html) {
      el.innerHTML = html;
      drawnTimelines.set(el, html);
    }
  }
}
