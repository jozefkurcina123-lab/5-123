// Košík = simulátor dotácie (výpočet je na backende v Decimal) + dnešné nákupy naprieč prevádzkami.

import {api} from "../api.js";
import {EVENTS, emit, prefs, state} from "../state.js";
import {$, dayMonth, esc, eur, store} from "../util.js";
import {openAuthModal} from "./profile.js";

const MAX_QTY = 10;
const TIP_SHOW_MAX = 1.5;  // tipy "stačí pridať" iba keď do ďalšej dotácie chýba málo
const OUTLETS = ["Bufet TUKE (Letná 9)", "Coffee TUKE (Technicom)", "Libresso, Němcovej 7", "Jedáleň Němcovej 1",
  "Jedáleň Jedlíkova 7", "Bistro Urbánkova 2", "Bistro ZP, Němcovej 9", "Pizzéria Forte Jedlíkova 7"];

// --- stav košíka (uložený v prehliadači pre každého používateľa a deň zvlášť)

const cartKey = (uid = state.profile?.id) => `cart:${uid || "guest"}:${state.date}`;

export function loadCartForDay() {
  if (!state.date) { state.cart = new Map(); return; }
  state.cart = new Map(store.get(cartKey(), []));
}

/** Prenesie hosťovský košík po prihlásení/registrácii do košíka prihláseného používateľa. */
export function migrateGuestCart(uid) {
  if (!uid) return;
  for (const key of Object.keys(localStorage)) {
    if (!key.startsWith("dotacka:cart:guest:")) continue;
    const date = key.slice("dotacka:cart:guest:".length);
    const guestItems = store.get(`cart:guest:${date}`, []);
    if (guestItems.length) {
      const merged = new Map(store.get(`cart:${uid}:${date}`, []));
      for (const [id, qty] of guestItems) merged.set(id, Math.min(MAX_QTY, (merged.get(id) || 0) + qty));
      store.set(`cart:${uid}:${date}`, [...merged]);
    }
    localStorage.removeItem(key);
  }
}

function changed() {
  if (state.date) store.set(cartKey(), [...state.cart]);
  emit(EVENTS.CART_CHANGED);
}

export function toggleInCart(id) {
  state.cart.has(id) ? state.cart.delete(id) : state.cart.set(id, 1);
  changed();
}

function changeQty(id, delta) {
  const qty = (state.cart.get(id) || 0) + delta;
  qty > 0 ? state.cart.set(id, Math.min(qty, MAX_QTY)) : state.cart.delete(id);
  changed();
}

/** Naplní košík kombináciou z AI odporúčania. */
export function fillCart(option) {
  state.cart = new Map();
  for (const it of [...option.meals.flat(), ...option.extras]) state.cart.set(it.id, (state.cart.get(it.id) || 0) + 1);
  changed();
}

function clearCart() {
  state.cart = new Map();
  changed();
}

const cartRequest = () => ({
  date: state.date, avoid_allergens: prefs().allergens,
  items: [...state.cart].map(([id, qty]) => ({id, qty})),
});

// --- akcie v paneli

export function initCart() {
  $("#cartPanel").addEventListener("click", async e => {
    const target = e.target.closest("[data-q], [data-clear], [data-buy], [data-del], [data-addbuy], [data-open-auth]");
    if (!target) return;
    if ("openAuth" in target.dataset) return openAuthModal();
    const {q, id, del} = target.dataset;
    if (q) return changeQty(id, Number(q));
    if ("clear" in target.dataset) return clearCart();
    if (!state.profile) return openAuthModal();
    try {
      if ("buy" in target.dataset) {
        await api.purchase(cartRequest());
        state.cart = new Map();
        changed();
      } else if (del) {
        await api.deletePurchase(del);
      } else if (!(await addOutsidePurchase())) {
        return;
      }
    } catch (err) {
      return alert(err.message);
    }
    emit(EVENTS.PURCHASES_CHANGED);
  });
}

/** Nákup mimo lístka (napr. káva v bufete) - ráta sa do denného súčtu. */
async function addOutsidePurchase() {
  const amount = parseFloat($("#buyAmt").value.replace(",", "."));
  if (!(amount > 0)) {
    $("#buyAmt").focus();
    return false;
  }
  await api.addPurchase({date: state.date, amount, canteen: $("#buyOutlet").value,
                         note: $("#buyNote").value, is_eligible: $("#buyElig").checked});
  return true;
}

// --- vykreslenie

let requestSeq = 0;

export async function updateCart() {
  if (!state.date) return;
  const seq = ++requestSeq;
  let cart;
  try {
    cart = await api.cart(cartRequest());
  } catch (e) {
    if (seq === requestSeq) $("#cartPanel").innerHTML = `<h2>Košík</h2><div class="err">${esc(e.message)}</div>`;
    return;
  }
  if (seq !== requestSeq) return;  // medzitým prišla novšia zmena
  if (cart.missing_ids.length) {
    cart.missing_ids.forEach(id => state.cart.delete(id));
    store.set(cartKey(), [...state.cart]);
  }
  const today = todayPurchases(cart.already);
  $("#cartPanel").innerHTML = state.cart.size
    ? cartHtml(cart) + today
    : `<h2>Košík</h2><div class="hint">Klikni na jedlo v lístku a uvidíš, koľko ti vrátia.</div>${today}`;
}

function cartHtml(c) {
  const lines = c.lines.map(l => `<li>
      <span class="qty"><button data-id="${l.id}" data-q="-1" title="Menej">−</button>${l.qty}<button data-id="${l.id}" data-q="1" title="Viac">+</button></span>
      <span class="nm">${esc(l.name)}${l.eligible ? "" : ` <b class="noelig">bez dotácie</b>`}<small>${esc(l.canteen)}</small></span>
      <span class="price">${eur(l.line_total)}</span></li>`).join("");
  const warnings = c.warnings.map(w => `<div class="warn ${w.level}">${esc(w.text)}</div>`).join("");
  return `<h2>Košík <span class="tag">Simulácia</span></h2>
    <ul class="cart">${lines}</ul>
    ${warnings}
    ${c.gap ? "" : progressHtml(c)}
    <div class="sum" style="margin-top:10px">
      <span class="muted">Spolu</span><span class="price">${eur(c.total)}</span>
      ${subsidyRows(c)}
    </div>
    ${c.gap ? gapVariants(c.gap) : tipsHtml(c)}
    <div class="hint">Dotácia očakávaná - pripíše sa po polnočnom reporte.</div>
    <button class="buy" data-buy>Potvrdiť nákup (simulácia)</button>
    <button class="clearcart" data-clear>Vyprázdniť košík</button>`;
}

function progressHtml(c) {
  const next = c.next;
  const lo = next ? next.band_lo : 0, hi = next ? next.threshold : 1;
  const pct = next ? Math.max(0, Math.min(100, (c.eligible_total - lo) / (hi - lo) * 100)) : 100;
  const label = next ? `${c.subsidies}. → ${c.subsidies + 1}. dotácia: chýba ${eur(next.missing)} do ${eur(next.threshold)}`
                     : "Maximum 8 dotácií za deň";
  return `<div class="bar" title="Do ďalšej dotácie"><i style="width:${pct}%"></i></div>
    <div class="hint" style="margin-top:-6px">${label}</div>`;
}

function subsidyRows(c) {
  if (c.gap) {
    return `<span class="muted">Dotácia</span><span class="price">? (nedefinované)</span>
      <span><b>Zaplatíš</b></span><span class="price pay">?</span>`;
  }
  const label = c.already.eligible ? `Dotácia navyše (deň: ${c.subsidies} × 2,40 €)` : `Dotácia (${c.subsidies} × 2,40 €)`;
  return `<span class="muted">${label}</span><span class="price">${c.subsidy_value ? "-" : ""}${eur(c.subsidy_value)}</span>
    <span><b>Zaplatíš</b></span><span class="price pay">${eur(c.pay)}</span>`;
}

const suggestionButton = (s, sign = "+", delta = 1) =>
  `<button data-id="${s.id}" data-q="${delta}">${sign} ${esc(s.name)} <span>${eur(s.price)} → zaplatíš ${eur(s.pay_after)}</span></button>`;

function tipsHtml(c) {
  const next = c.next;
  if (!next || !next.suggestions.length || !(c.subsidies === 0 || next.missing <= TIP_SHOW_MAX)) return "";
  return `<div class="sugg"><div class="hint">Na ďalšiu dotáciu stačí pridať:</div>${next.suggestions.map(s => suggestionButton(s)).join("")}</div>`;
}

/** Non-ideal A: súčet v diere tabuľky pásiem -> dva bezpečné varianty, nič nehádame. */
function gapVariants(gap) {
  const remove = gap.below.remove.map(s => suggestionButton(s, "−", -1)).join("")
    || `<div class="hint">Uber položky aspoň za ${eur(gap.below.remove_at_least)}.</div>`;
  const add = gap.above.add.map(s => suggestionButton(s)).join("")
    || `<div class="hint">Pridaj aspoň za ${eur(gap.above.add_at_least)}.</div>`;
  return `<div class="sugg"><div class="hint"><b>Variant 1:</b> uber a spadni do ${gap.below.band} (${gap.below.subsidies} dotácie)</div>${remove}
    <div class="hint" style="margin-top:6px"><b>Variant 2:</b> pridaj a dostaň sa na ${gap.above.band} (${gap.above.subsidies} dotácie)</div>${add}</div>`;
}

/** Dnešné evidované nákupy (všetky prevádzky) + formulár na nákup mimo lístka. */
function todayPurchases(day) {
  if (!state.profile) {
    return `<div class="today"><div class="hint">Pre ukladanie nákupov a mesačný report sa <button type="button" class="link-btn" data-open-auth>prihlás</button>.</div></div>`;
  }
  const rows = day.entries.map(e => `<li><span class="nm">${esc(e.canteen)}${e.is_eligible ? "" : ` <b class="noelig">bez dotácie</b>`}
      <small>${esc(e.note || "")}${e.source === "seed" ? " · seed" : ""}</small></span><span class="price">${eur(e.amount)}</span>
      ${e.source !== "seed" ? `<button class="del" data-del="${e.id}" title="Zmazať">×</button>` : "<span></span>"}</li>`).join("");
  return `<div class="today"><h3>Nákupy ${dayMonth(state.date)} <span class="hint">(${day.entries.length ? eur(day.total) : "zatiaľ nič"})</span></h3>
    ${rows ? `<ul class="cart day">${rows}</ul>` : ""}
    <details class="addbuy"><summary>+ Pridať nákup mimo lístka</summary>
      <div class="grid2" style="margin-top:6px">
        <div class="unit"><input type="number" id="buyAmt" min="0.01" step="0.01" placeholder="1,60"><span>€</span></div>
        <select id="buyOutlet">${OUTLETS.map(o => `<option>${esc(o)}</option>`).join("")}</select>
      </div>
      <input type="text" id="buyNote" placeholder="čo (napr. káva)" style="margin-top:6px">
      <label class="chk"><input type="checkbox" id="buyElig" checked> so zelenou cenovkou (dotovateľné)</label>
      <button class="buy" data-addbuy>Pridať do dnešných nákupov</button>
    </details></div>`;
}
