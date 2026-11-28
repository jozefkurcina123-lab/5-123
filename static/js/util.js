// Drobné pomôcky: DOM, formátovanie, localStorage.

export const $ = sel => document.querySelector(sel);
export const $$ = sel => [...document.querySelectorAll(sel)];

/** Escapovanie textu do HTML (všetko z API a od používateľa ide cez esc). */
export const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

/** 4.2 -> "4,20 €" */
export const eur = n => n.toFixed(2).replace(".", ",") + " €";

/** 0.85 -> "0,85" */
export const decimalComma = n => String(n).replace(".", ",");

/** "2026-11-30" -> "30. 11." */
export const dayMonth = iso => { const [, m, d] = iso.split("-"); return `${+d}. ${+m}.`; };

export const spinner = text => `<span class="spinner"></span>${text}`;

/** Prepínač typu segmented control: označí kliknuté tlačidlo a vráti jeho data-v. */
export function selectSegment(container, button) {
  container.querySelectorAll("button").forEach(b => b.classList.toggle("on", b === button));
  return button.dataset.v;
}

/** Trvalé nastavenia prehliadača (profil, košík pre deň, jedáleň). */
export const store = {
  get: (key, fallback) => {
    try { return JSON.parse(localStorage.getItem("dotacka:" + key)) ?? fallback; } catch { return fallback; }
  },
  set: (key, value) => localStorage.setItem("dotacka:" + key, JSON.stringify(value)),
};
