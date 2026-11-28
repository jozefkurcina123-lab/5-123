// Kalendár obedov: prihlásený študent si raz pridá osobný odkaz a návrhy obedov mu chodia do kalendára samé.

import {api} from "../api.js";
import {state} from "../state.js";
import {$, esc} from "../util.js";
import {openAuthModal} from "./profile.js";

const LOCAL_HOSTS = ["localhost", "127.0.0.1", "::1", "[::1]"];

export function initCalendar() {
  $("#calendarPanel").addEventListener("click", e => {
    if (e.target.closest("#calLogin")) openAuthModal();
    if (e.target.closest("#calCopy")) copyLink();
  });
  renderCalendar();
}

/** Volá sa pri prihlásení / odhlásení (EVENTS.PROFILE_SELECTED). */
export async function renderCalendar() {
  const box = $("#calendarPanel");
  if (!state.profile) {
    box.innerHTML = `
      <h3 class="cal-h">Obedy v kalendári</h3>
      <p class="hint">Prihlás sa a každý pracovný deň ti v kalendári pribudne návrh obeda podľa tvojich preferencií.
        Nemusíš ani otvárať appku.</p>
      <button type="button" class="btn-ghost cal-btn" id="calLogin">Prihlásiť sa</button>`;
    return;
  }
  box.innerHTML = `<h3 class="cal-h">Obedy v kalendári</h3><p class="hint">Načítavam odkaz…</p>`;
  try {
    const cal = await api.calendar();
    if (!state.profile) return;  // medzitým sa odhlásil
    const local = LOCAL_HOSTS.includes(new URL(cal.url).hostname);
    // webcal:// otvorí iba iPhone/Mac a Outlook; Android Chrome ho ignoruje -> tam Google Kalendár (odber cez URL)
    const google = `https://calendar.google.com/calendar/render?cid=${encodeURIComponent(cal.webcal)}`;
    const apple = /iPhone|iPad|iPod|Macintosh/.test(navigator.userAgent);
    const googleBtn = cls => `<a class="${cls}" href="${esc(google)}" target="_blank" rel="noopener">Pridať do Google Kalendára</a>`;
    const appleBtn = cls => `<a class="${cls}" href="${esc(cal.webcal)}">Pridať do Kalendára (iPhone, Mac, Outlook)</a>`;
    box.innerHTML = `
      <h3 class="cal-h">Obedy v kalendári</h3>
      <p class="hint">Každý pracovný deň ti v kalendári pribudne návrh obeda podľa tvojich preferencií,
        s pripomienkou 15 min vopred. Nastavíš raz, potom už nemusíš ani otvárať appku.</p>
      ${apple ? appleBtn("go cal-add") + googleBtn("btn-ghost cal-btn cal-alt") : googleBtn("go cal-add") + appleBtn("btn-ghost cal-btn cal-alt")}
      <details class="cal-help">
        <summary>Iné možnosti</summary>
        <div class="cal-row">
          <a class="btn-ghost cal-btn" href="${esc(cal.download)}" download="obedy-dotacka.ics">Stiahnuť .ics</a>
          <button type="button" class="btn-ghost cal-btn" id="calCopy">Kopírovať odkaz</button>
        </div>
        <input class="cal-url" id="calUrl" type="text" readonly value="${esc(cal.url)}" aria-label="Odkaz na kalendár">
        <p class="hint" id="calCopied" hidden>Odkaz skopírovaný.</p>
        <p><b>Ručne v Google Kalendári:</b> Ďalšie kalendáre → + → Z webovej adresy → vlož odkaz.</p>
        <p>Odkaz je osobný, nikomu ho neposielaj.</p>
      </details>
      ${local ? `<p class="hint cal-warn">Appka beží lokálne, Google Kalendár tento odkaz z internetu nedosiahne.
        Na skúšku použi <b>Iné možnosti → Stiahnuť .ics</b>.</p>` : ""}`;
  } catch (e) {
    box.innerHTML = `<h3 class="cal-h">Obedy v kalendári</h3><p class="hint err">Odkaz sa nepodarilo načítať: ${esc(e.message)}</p>`;
  }
}

async function copyLink() {
  const input = $("#calUrl");
  try {
    await navigator.clipboard.writeText(input.value);
  } catch {  // bez HTTPS clipboard API nefunguje, aspoň označíme text
    input.select();
    document.execCommand("copy");
  }
  $("#calCopied").hidden = false;
}
