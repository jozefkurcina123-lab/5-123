// Jednoriadkový odkaz na profil pod AI formulárom („Tvoj profil · Upraviť“).
// Celý formulár preferencií je v Profile - nastavuje sa raz, netreba ho mať stále na očiach.

import {state} from "../state.js";
import {$} from "../util.js";

export function renderPrefsSummary() {
  const who = state.profile ? "Tvoj profil" : "Preferencie";
  $("#prefsSummary").innerHTML = `<span><b>${who}</b></span><span class="edit">Upraviť</span>`;
}
