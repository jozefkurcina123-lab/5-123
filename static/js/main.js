// Vstupný bod: inicializácia pohľadov, smerovanie medzi záložkami a prepojenie udalostí.

import {EVENTS, on, state} from "./state.js";
import {$, $$} from "./util.js";
import {initCalendar, renderCalendar} from "./views/calendar.js";
import {initCart, loadCartForDay, updateCart} from "./views/cart.js";
import {initMenu, loadMenu, renderMenu} from "./views/menu.js";
import {initAuth} from "./views/profile.js";
import {loadReport} from "./views/report.js";
import {clearResult, fillCanteenSelect, initRecommend} from "./views/recommend.js";

// --- záložky: #/ = jedálny lístok, #/odporucanie = AI odporúčanie, #/report = mesačný report
const PAGES = {"#/odporucanie": "ai", "#/report": "report"};
const currentPage = () => PAGES[location.hash] || "menu";

function route() {
  const page = currentPage();
  $("#view-menu").hidden = page !== "menu";
  $("#view-ai").hidden = page !== "ai";
  $("#view-report").hidden = page !== "report";
  $$(".tabs a").forEach(a => a.classList.toggle("on", a.dataset.page === page));
  if (page === "report") loadReport();
}

/** Klik na nadpis = domovská obrazovka: jedálny lístok, predvolený deň, bez výsledkov. */
function goHome(e) {
  e.preventDefault();
  if (location.hash !== "#/") history.pushState(null, "", "#/");
  route();
  window.scrollTo(0, 0);
  if (state.date !== state.homeDate) return loadMenu();
  clearResult();
  renderMenu();
}

// --- kto na čo reaguje
on(EVENTS.MENU_LOADED, () => {
  loadCartForDay();
  fillCanteenSelect();
  clearResult();  // odporúčanie patrí k inému dňu
  renderMenu();
  updateCart();
});
on(EVENTS.CART_CHANGED, () => { renderMenu(); updateCart(); });
on(EVENTS.PREFS_CHANGED, () => { renderMenu(); updateCart(); });
on(EVENTS.PROFILE_SELECTED, () => {
  loadCartForDay();
  clearResult();
  if (!state.menu) {
    loadMenu();
  } else {
    renderMenu();
    updateCart();
  }
  if (currentPage() === "report") loadReport();
  renderCalendar();
});
on(EVENTS.PURCHASES_CHANGED, () => { updateCart(); clearResult(); });  // odporúčanie treba prepočítať
on(EVENTS.RECOMMENDED, renderMenu);  // prečiarknuté vylúčené a zvýraznený najlepší návrh

// --- štart
initMenu();
initCart();
initRecommend();
initCalendar();
window.addEventListener("hashchange", route);
$("#home").addEventListener("click", goHome);
route();
loadMenu();
initAuth();
