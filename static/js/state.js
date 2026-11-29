// Zdieľaný stav aplikácie a jednoduchá zbernica udalostí.
// Moduly sa navzájom nevolajú priamo: ohlásia zmenu (emit) a main.js rozhodne, čo sa prekreslí.

export const state = {
  profiles: [],
  profile: null,        // {id, name, prefs} alebo null pre hosťa
  guestPrefs: null,     // lokálne preferencie, ak nie je prihlásený
  menu: null,           // lístok vybraného dňa z /api/menu
  date: null,
  homeDate: null,       // predvolený deň (klik na nadpis sa naň vráti)
  annotations: {},      // AI anotácie podľa id položky
  scores: {},           // skóre z posledného odporúčania (vylúčené položky sa prečiarknu)
  picked: new Set(),    // položky najlepšieho návrhu (zvýraznené v lístku)
  cart: new Map(),      // id položky -> počet kusov
  tier: "1",            // počet dotácií 1-4 (dropdown v "Viac možností")
  lastOptions: [],      // návrhy z posledného odporúčania (pre "Vložiť do košíka")
};

export const prefs = () => state.profile?.prefs || state.guestPrefs || {allergens: [], skip_types: []};

const listeners = {};
export const on = (event, fn) => (listeners[event] ||= []).push(fn);
export const emit = (event, payload) => (listeners[event] || []).forEach(fn => fn(payload));

export const EVENTS = {
  MENU_LOADED: "menu:loaded",
  CART_CHANGED: "cart:changed",
  PREFS_CHANGED: "prefs:changed",
  PROFILE_SELECTED: "profile:selected",
  PURCHASES_CHANGED: "purchases:changed",
  RECOMMENDED: "recommended",
  ANNOTATED: "annotated",      // AI anotácie lístka dobehli
  MENU_REFRESHED: "menu:refreshed",  // ten istý deň, nová verzia lístka (obnova každú minútu)
};
