// Mobilné rozhranie (iba úzke obrazovky): spodná lišta košíka a košík ako panel vysúvaný zdola.
// Obsah košíka kreslí cart.js do #cartPanel; tu ho len sledujeme a zobrazujeme súhrn v lište.

import {$} from "../util.js";

const MOBILE = matchMedia("(max-width: 880px)");

export function initMobile() {
  const panel = $("#cartPanel");
  new MutationObserver(syncBar).observe(panel, {childList: true, subtree: true, characterData: true});
  $("#cartBar").addEventListener("click", () => setSheet(!document.body.classList.contains("sheet-open")));
  $("#sheetBackdrop").addEventListener("click", () => setSheet(false));
  document.addEventListener("keydown", e => { if (e.key === "Escape") setSheet(false); });
  MOBILE.addEventListener("change", () => setSheet(false));
  window.addEventListener("hashchange", () => setSheet(false));
  syncBar();
}

/** Lišta: počet položiek a doplatok; bez položiek v košíku sa skryje. */
function syncBar() {
  const items = $("#cartPanel").querySelectorAll("ul.cart:not(.day) li").length;
  const pay = $("#cartPanel").querySelector(".sum .pay")?.textContent.trim();
  $("#cartBar").hidden = !items;
  if (!items) setSheet(false);
  $("#cartBar .cb-count").textContent = `${items} ${items === 1 ? "položka" : items < 5 ? "položky" : "položiek"}`;
  $("#cartBar .cb-pay").textContent = pay ? `zaplatíš ${pay}` : "";
}

function setSheet(open) {
  if (open && !MOBILE.matches) return;
  document.body.classList.toggle("sheet-open", open);
  $("#sheetBackdrop").hidden = !open;
  $("#cartBar .cb-open").textContent = open ? "Zavrieť ▾" : "Košík ▴";
}
