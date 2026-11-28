// Vstupný bod: inicializácia pohľadov, smerovanie medzi záložkami a prepojenie udalostí.

import {EVENTS, on, state} from "./state.js";
import {$, $$, syncMulti} from "./util.js";
import {initCalendar, renderCalendar} from "./views/calendar.js";
import {initCart, loadCartForDay, updateCart} from "./views/cart.js";
import {initMenu, loadMenu, renderMenu, startAutoRefresh} from "./views/menu.js";
import {initMobile} from "./views/mobile.js";
import {loadNutrition, renderNutrition} from "./views/nutrition.js";
import {initPlan, loadPlan, reloadPlanSoon} from "./views/plan.js";
import {initAuth, renderPreferredCanteens, renderProfilePage} from "./views/profile.js";
import {loadReport} from "./views/report.js";
import {clearResult, fillCanteenSelect, initRecommend} from "./views/recommend.js";
import {renderPrefsSummary} from "./views/summary.js";
import {initTheme} from "./views/theme.js";

// --- záložky: #/ = jedálny lístok, #/odporucanie = AI odporúčanie, #/report = mesačný report, #/profil = môj profil
// (na mobile má profil aj preferencie a kalendár - tie sú na počítači v ľavom stĺpci)
const PAGES = {"#/odporucanie": "ai", "#/report": "report", "#/profil": "profile"};
const currentPage = () => PAGES[location.hash] || "menu";

function route() {
  const page = currentPage();
  document.body.dataset.page = page;  // mobilné CSS podľa toho ukáže len panely danej záložky
  $("#view-menu").hidden = page !== "menu";
  $("#view-ai").hidden = page !== "ai";
  $("#view-report").hidden = page !== "report";
  $("#view-profile").hidden = page !== "profile";
  $$(".tabs a").forEach(a => a.classList.toggle("on", a.dataset.page === page));
  if (page === "report") loadReport();
  if (page === "profile") renderProfilePage();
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

// rozbaľovacie výbery jedální: text v hlavičke podľa zaškrtnutých, zatvoriť po kliknutí mimo
document.addEventListener("change", e => { const multi = e.target.closest("details.multi"); if (multi) syncMulti(multi); });
document.addEventListener("click", e => {
  $$("details.multi[open]").forEach(d => { if (!d.contains(e.target)) d.open = false; });
});

// --- kto na čo reaguje
on(EVENTS.MENU_LOADED, () => {
  loadCartForDay();
  loadNutrition();
  fillCanteenSelect();
  renderPreferredCanteens();  // zoznam jedální poznáme až z lístka
  clearResult();  // odporúčanie patrí k inému dňu
  renderMenu();
  updateCart();
});
on(EVENTS.CART_CHANGED, () => { renderMenu(); updateCart(); renderNutrition(); });
on(EVENTS.PREFS_CHANGED, () => { renderMenu(); updateCart(); renderPrefsSummary(); renderNutrition(); reloadPlanSoon(); renderCalendar(); });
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
  if (currentPage() === "profile") renderProfilePage();
  renderCalendar();
  renderPrefsSummary();
  loadNutrition();
  loadPlan();
});
on(EVENTS.PURCHASES_CHANGED, () => { updateCart(); clearResult(); loadNutrition(); });  // odporúčanie treba prepočítať
on(EVENTS.MENU_REFRESHED, () => { clearResult(); fillCanteenSelect(); renderMenu(); updateCart(); renderNutrition(); });
on(EVENTS.RECOMMENDED, renderMenu);
on(EVENTS.ANNOTATED, renderNutrition);  // odhad z košíka potrebuje anotácie  // prečiarknuté vylúčené a zvýraznený najlepší návrh

// --- štart
initTheme();
initMenu();
initCart();
initRecommend();
initCalendar();
initPlan();
initMobile();
window.addEventListener("hashchange", route);
$("#home").addEventListener("click", goHome);
route();
loadMenu();
startAutoRefresh();
initAuth();
