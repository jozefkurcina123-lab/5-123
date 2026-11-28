// Svetlý / tmavý režim: tlačidlo vedľa účtu v hlavičke. Pri každom spustení aplikácie platí režim systému;
// ručná voľba platí len do zatvorenia karty (sessionStorage - prežije obnovenie stránky, nie nové spustenie).
// Prvé nastavenie (bez bliknutia) robí inline skript v index.html.

import {$} from "../util.js";

const KEY = "dotacka:theme";
const session = {
  get: () => { try { return sessionStorage.getItem(KEY); } catch { return null; } },
  set: value => { try { sessionStorage.setItem(KEY, value); } catch { /* súkromné okno: platí aspoň do reloadu */ } },
};
try { localStorage.removeItem(KEY); } catch { /* staršia verzia ukladala voľbu natrvalo */ }

const SYSTEM_DARK = matchMedia("(prefers-color-scheme: dark)");
const BAR_COLOR = {light: "#f6f5f2", dark: "#151614"};  // = --bg, farba lišty prehliadača na mobile
const ICONS = {
  // v tmavom režime ukážeme slnko (prepne na svetlý), vo svetlom mesiac
  dark: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>`,
  light: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>`,
};

const saved = () => {
  const theme = session.get();
  return theme === "dark" || theme === "light" ? theme : null;
};

function apply(theme) {
  document.documentElement.dataset.theme = theme;
  $("#themeColor").content = BAR_COLOR[theme];
  const label = theme === "dark" ? "Prepnúť na svetlý režim" : "Prepnúť na tmavý režim";
  const button = $("#themeBtn");
  button.innerHTML = ICONS[theme];
  button.title = label;
  button.setAttribute("aria-label", label);
}

export function initTheme() {
  apply(saved() || (SYSTEM_DARK.matches ? "dark" : "light"));
  $("#themeBtn").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    session.set(next);
    apply(next);
  });
  SYSTEM_DARK.addEventListener("change", e => { if (!saved()) apply(e.matches ? "dark" : "light"); });
}
