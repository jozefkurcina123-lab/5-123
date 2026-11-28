// Jednoriadkový súhrn preferencií pod AI formulárom („Vegetarián · max 6 € · bez polievok · Upraviť“).
// Celý formulár preferencií je v Profile - nastavuje sa raz, netreba ho mať stále na očiach.

import {prefs, state} from "../state.js";
import {$, eur} from "../util.js";

const DIETS = {vegetarian: "Vegetarián", vegan: "Vegán"};
const SKIPS = {"polievky": "bez polievok", "dezerty": "bez dezertov", "šaláty": "bez šalátov", "nápoje": "bez nápojov"};

export function renderPrefsSummary() {
  const p = prefs();
  const parts = [
    DIETS[p.diet],
    p.min_protein_g ? `${p.min_protein_g} g bielkovín` : "",
    p.max_budget != null ? `max ${eur(p.max_budget).replace(",00", "")}` : "",
    p.kcal_target ? `~${p.kcal_target} kcal` : "",
    ...(p.skip_types || []).map(t => SKIPS[t] || `bez ${t}`),
    p.one_meal_only ? "1 jedlo" : "",
    p.allergens?.length ? `bez ${p.allergens.length} alergénov` : "",
    p.dislikes?.trim() ? "+ čo nemáš rád" : "",
    p.preferred_canteens?.length ? `obľúbené jedálne: ${p.preferred_canteens.length}` : "",
  ].filter(Boolean);
  const who = state.profile ? "Tvoj profil" : "Preferencie";
  $("#prefsSummary").innerHTML = `<span><b>${who}:</b> ${parts.length ? parts.join(" · ") : "bez obmedzení"}</span>`
    + `<span class="edit">Upraviť</span>`;
}
