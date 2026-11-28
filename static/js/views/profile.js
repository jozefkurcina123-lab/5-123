// Voliteľné prihlásenie/registrácia, profilové menu v hlavičke, stránka Môj profil a formulár preferencií.

import {api} from "../api.js";
import {EVENTS, emit, prefs, state} from "../state.js";
import {$, $$, EMAIL_INVALID, esc, isEmail, selectSegment, store, syncMulti} from "../util.js";
import {migrateGuestCart} from "./cart.js";

const ALLERGENS = ["Obilniny (lepok)", "Kôrovce", "Vajcia", "Ryby", "Arašidy", "Sója", "Mlieko", "Orechy", "Zeler",
  "Horčica", "Sezam", "Oxid siričitý", "Vlčí bôb", "Mäkkýše"];
const SAVE_DELAY_MS = 400;
const DEFAULT_PREFS = {
  diet: "maso", dislikes: "", min_protein_g: 0, max_budget: null,
  skip_types: [], one_meal_only: false, allergens: [], kcal_target: 0, preferred_canteens: [],
};

/** Checkboxy obľúbených jedální: všetky jedálne z lístka (aj keď dnes nevaria) + uložené, ktoré v ňom nie sú. */
export function renderPreferredCanteens(saved = prefs().preferred_canteens || []) {
  const names = [...new Set([...(state.menu?.canteens || []).map(c => c.name), ...saved])];
  $("#prefCanteens").innerHTML = names.map(name =>
    `<label><input type="checkbox" name="pref_canteen" value="${esc(name)}"${saved.includes(name) ? " checked" : ""}> ${esc(name)}</label>`
  ).join("");
  syncMulti($("#prefCanteens").closest("details"));
}

let authMode = "login";

const initials = name => (name || "?").trim().split(/\s+/).map(p => p[0]).join("").slice(0, 2).toUpperCase();

export async function initAuth() {
  $("#allergens").innerHTML = ALLERGENS.map((name, i) =>
    `<label><input type="checkbox" name="allergen" value="${i + 1}"> ${i + 1}. ${name}</label>`).join("");
  $("#prefsForm").addEventListener("input", onPrefsChanged);
  $("#prefsForm").addEventListener("change", onPrefsChanged);
  $("#diet").addEventListener("click", e => {
    if (!e.target.dataset.v) return;
    selectSegment($("#diet"), e.target);
    onPrefsChanged();
  });

  $("#authTabs").addEventListener("click", e => {
    if (!e.target.dataset.v) return;
    setAuthMode(selectSegment($("#authTabs"), e.target));
  });
  $("#authForm").addEventListener("submit", onAuthSubmit);
  $("#loginBtn").addEventListener("click", openAuthModal);
  $("#authClose").addEventListener("click", closeAuthModal);
  $("#authGate").addEventListener("click", e => { if (e.target === $("#authGate")) closeAuthModal(); });
  $("#logoutBtn").addEventListener("click", onLogout);

  $("#profileBtn").addEventListener("click", e => {
    e.stopPropagation();
    toggleProfileMenu($("#profileMenu").hidden);
  });
  $("#profileMenu").addEventListener("click", e => {
    if (e.target.closest("[data-close-menu]")) toggleProfileMenu(false);
  });
  document.addEventListener("click", e => {
    if (!e.target.closest("#profileWrap")) toggleProfileMenu(false);
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape") toggleProfileMenu(false); });

  try {
    const user = await api.me();
    onSignedIn(user);
  } catch {
    onSignedOut();
  }
}

function toggleProfileMenu(open) {
  $("#profileMenu").hidden = !open;
  $("#profileBtn").setAttribute("aria-expanded", String(open));
}

export function openAuthModal() {
  showAuthErr("");
  $("#authGate").hidden = false;
  $("#authEmail").focus();
}

export function closeAuthModal() {
  $("#authGate").hidden = true;
}

function setAuthMode(mode) {
  authMode = mode;
  const reg = mode === "register";
  $("#authNameWrap").hidden = !reg;
  $("#authName").required = reg;
  $("#authPass").autocomplete = reg ? "new-password" : "current-password";
  $("#authSubmit").textContent = reg ? "Vytvoriť účet" : "Prihlásiť sa";
  showAuthErr("");
}

function showAuthErr(msg) {
  $("#authErr").hidden = !msg;
  $("#authErr").textContent = msg || "";
}

/** Chyba pri konkrétnom poli: text pod poľom + červený rámik (rovnaké správanie ako pri dopyte). */
function showFieldErr(input, box, msg) {
  box.hidden = !msg;
  box.textContent = msg || "";
  input.classList.toggle("invalid", Boolean(msg));
  input.setAttribute("aria-invalid", String(Boolean(msg)));
  if (msg) input.focus();
}

/** Overí e-mail ešte pred odoslaním; vráti true, ak je v poriadku (backend má rovnaké pravidlo). */
function checkEmail(input, box) {
  const value = input.value.trim();
  const msg = !value ? "Zadaj e-mail." : !isEmail(value) ? EMAIL_INVALID : "";
  showFieldErr(input, box, msg);
  return !msg;
}

function setAvatar(el, user) {
  if (user.avatar_url) {
    el.innerHTML = `<img src="${esc(user.avatar_url)}" alt="">`;
  } else {
    el.textContent = initials(user.name);
  }
}

function updateHeaderUser(user) {
  $("#userName").textContent = user.name;
  setAvatar($("#userAvatar"), user);
}

async function resizeAvatar(file, maxPx = 160) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error("Obrázok sa nepodarilo načítať."));
      i.src = url;
    });
    const scale = Math.min(1, maxPx / Math.max(img.width, img.height));
    const w = Math.max(1, Math.round(img.width * scale));
    const h = Math.max(1, Math.round(img.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    canvas.getContext("2d").drawImage(img, 0, 0, w, h);
    return canvas.toDataURL("image/jpeg", 0.85);
  } finally {
    URL.revokeObjectURL(url);
  }
}

function onSignedIn(user) {
  migrateGuestCart(user.id);
  state.profile = user;
  closeAuthModal();
  toggleProfileMenu(false);
  updateHeaderUser(user);
  $("#profileWrap").hidden = false;
  $("#loginBtn").hidden = true;
  fillForm(user.prefs);
  $("#prefsSaved").textContent = "Ukladá sa do profilu.";
  emit(EVENTS.PROFILE_SELECTED);
}

function onSignedOut() {
  state.profile = null;
  state.guestPrefs = {...DEFAULT_PREFS, ...store.get("guest_prefs", {})};
  toggleProfileMenu(false);
  $("#profileWrap").hidden = true;
  $("#loginBtn").hidden = false;
  fillForm(state.guestPrefs);
  $("#prefsSaved").textContent = "Ukladá sa lokálne (pre účet sa prihlás).";
  emit(EVENTS.PROFILE_SELECTED);
}

async function onAuthSubmit(e) {
  e.preventDefault();
  showAuthErr("");
  showFieldErr($("#authEmail"), $("#authEmailErr"), "");
  const email = $("#authEmail").value.trim();
  // pri registrácii kontrolujeme formát e-mailu vopred, aby sa hláška ukázala pri poli
  if (authMode === "register" && !checkEmail($("#authEmail"), $("#authEmailErr"))) return;
  const btn = $("#authSubmit");
  btn.disabled = true;
  try {
    const password = $("#authPass").value;
    const user = authMode === "register"
      ? await api.register({email, name: $("#authName").value.trim(), password})
      : await api.login({email, password});
    if (authMode === "register" && localStorage.getItem("dotacka:guest_prefs") !== null && state.guestPrefs) {
      user.prefs = await api.savePrefs(state.guestPrefs);
      localStorage.removeItem("dotacka:guest_prefs");
    }
    $("#authPass").value = "";
    onSignedIn(user);
  } catch (err) {
    // chybu konkrétneho poľa (napr. "Zadaj platný e-mail.") ukážeme pri poli, inak v hlavičke formulára
    if (err.status === 422 || /e-mail/i.test(err.message || "")) {
      showFieldErr($("#authEmail"), $("#authEmailErr"), err.message);
    } else {
      showAuthErr(err.message);
    }
  } finally {
    btn.disabled = false;
  }
}

async function onLogout() {
  toggleProfileMenu(false);
  try {
    await api.logout();
  } catch {
    // aj pri sieťovej chybe prepneme na hosťa
  }
  onSignedOut();
}

export function renderProfilePage() {
  const box = $("#profileView");
  if (!state.profile) {
    box.innerHTML = `<div class="empty">Pre úpravu profilu sa <button type="button" class="link-btn" id="profLogin">prihlás</button>.</div>`;
    $("#profLogin").addEventListener("click", openAuthModal);
    return;
  }
  const u = state.profile;
  box.innerHTML = `
    <div class="profile-grid">
      <div class="panel profile-card">
        <div class="profile-hero">
          <span class="avatar lg" id="profilePageAvatar"></span>
          <div>
            <h2>${esc(u.name)}</h2>
            <div class="hint">${esc(u.email || "")}</div>
            <div class="avatar-actions">
              <input type="file" id="avatarInput" accept="image/png,image/jpeg,image/webp" hidden>
              <button type="button" class="btn-ghost" id="avatarPickBtn">Nahrať fotku</button>
              ${u.avatar_url ? `<button type="button" class="btn-ghost" id="avatarClearBtn">Odstrániť</button>` : ""}
            </div>
            <div class="hint" id="avatarStatus"></div>
          </div>
        </div>
        <form id="renameForm" autocomplete="off">
          <label for="profileNameInput">Meno profilu</label>
          <input type="text" id="profileNameInput" value="${esc(u.name)}" required maxlength="60">
          <div class="hint" id="renameStatus"></div>
          <div class="profile-actions">
            <button type="submit" class="go">Uložiť meno</button>
            <a href="#/report" class="btn-ghost">Mesačný report</a>
          </div>
        </form>
      </div>

      <div class="panel profile-card">
        <h3>Zmena e-mailu</h3>
        <form id="emailForm" autocomplete="off">
          <label for="newEmailInput">Nový e-mail</label>
          <input type="email" id="newEmailInput" value="${esc(u.email || "")}" required maxlength="254">
          <div class="err field-err" id="newEmailErr" hidden></div>
          <label for="emailPassInput">Aktuálne heslo</label>
          <input type="password" id="emailPassInput" required autocomplete="current-password">
          <div class="hint" id="emailStatus"></div>
          <div class="profile-actions"><button type="submit" class="go">Zmeniť e-mail</button></div>
        </form>

        <hr class="sep">
        <h3>Zmena hesla</h3>
        <form id="passForm" autocomplete="off">
          <label for="curPassInput">Aktuálne heslo</label>
          <input type="password" id="curPassInput" required autocomplete="current-password">
          <label for="newPassInput">Nové heslo</label>
          <input type="password" id="newPassInput" required minlength="8" placeholder="min. 8 znakov" autocomplete="new-password">
          <div class="hint" id="passStatus"></div>
          <div class="profile-actions"><button type="submit" class="go">Zmeniť heslo</button></div>
        </form>
      </div>
    </div>`;

  setAvatar($("#profilePageAvatar"), u);

  $("#avatarPickBtn").addEventListener("click", () => $("#avatarInput").click());
  $("#avatarInput").addEventListener("change", async e => {
    const file = e.target.files?.[0];
    if (!file) return;
    $("#avatarStatus").textContent = "Spracúvam…";
    try {
      const dataUrl = await resizeAvatar(file);
      const updated = await api.saveAvatar(dataUrl);
      state.profile = updated;
      updateHeaderUser(updated);
      renderProfilePage();
      $("#avatarStatus").textContent = "Fotka uložená.";
    } catch (err) {
      $("#avatarStatus").textContent = "Chyba: " + err.message;
    }
  });
  $("#avatarClearBtn")?.addEventListener("click", async () => {
    try {
      const updated = await api.saveAvatar(null);
      state.profile = updated;
      updateHeaderUser(updated);
      renderProfilePage();
    } catch (err) {
      $("#avatarStatus").textContent = "Chyba: " + err.message;
    }
  });

  $("#renameForm").addEventListener("submit", async e => {
    e.preventDefault();
    const name = $("#profileNameInput").value.trim();
    if (!name) return;
    $("#renameStatus").textContent = "Ukladám…";
    try {
      const updated = await api.renameMe(name);
      state.profile = updated;
      updateHeaderUser(updated);
      renderProfilePage();
      $("#renameStatus").textContent = "Meno uložené.";
    } catch (err) {
      $("#renameStatus").textContent = "Chyba: " + err.message;
    }
  });

  $("#emailForm").addEventListener("submit", async e => {
    e.preventDefault();
    if (!checkEmail($("#newEmailInput"), $("#newEmailErr"))) return;
    $("#emailStatus").textContent = "Ukladám…";
    try {
      const updated = await api.changeEmail($("#newEmailInput").value.trim(), $("#emailPassInput").value);
      state.profile = updated;
      $("#emailPassInput").value = "";
      renderProfilePage();
      $("#emailStatus").textContent = "E-mail zmenený.";
    } catch (err) {
      if (err.status === 422) {
        showFieldErr($("#newEmailInput"), $("#newEmailErr"), err.message);
        $("#emailStatus").textContent = "";
      } else {
        $("#emailStatus").textContent = "Chyba: " + err.message;
      }
    }
  });

  $("#passForm").addEventListener("submit", async e => {
    e.preventDefault();
    $("#passStatus").textContent = "Ukladám…";
    try {
      await api.changePassword($("#curPassInput").value, $("#newPassInput").value);
      $("#curPassInput").value = "";
      $("#newPassInput").value = "";
      $("#passStatus").textContent = "Heslo zmenené.";
    } catch (err) {
      $("#passStatus").textContent = "Chyba: " + err.message;
    }
  });
}

function fillForm(p) {
  $$("#diet button").forEach(b => b.classList.toggle("on", b.dataset.v === p.diet));
  $("#minProtein").value = p.min_protein_g || "";
  $("#maxBudget").value = p.max_budget ?? "";
  $("#kcal").value = p.kcal_target || "";
  $("#dislikes").value = p.dislikes;
  $$('[name="skip"]').forEach(c => c.checked = p.skip_types.includes(c.value));
  $('[name="one_meal_only"]').checked = p.one_meal_only;
  $$('[name="allergen"]').forEach(c => c.checked = p.allergens.includes(+c.value));
  renderPreferredCanteens(p.preferred_canteens || []);
}

function readForm() {
  const num = v => v === "" ? null : Number(v);
  return {
    diet: $("#diet button.on")?.dataset.v || "maso",
    min_protein_g: num($("#minProtein").value) || 0,
    max_budget: num($("#maxBudget").value),
    kcal_target: num($("#kcal").value) || 0,
    dislikes: $("#dislikes").value,
    skip_types: $$('[name="skip"]:checked').map(c => c.value),
    one_meal_only: $('[name="one_meal_only"]').checked,
    allergens: $$('[name="allergen"]:checked').map(c => +c.value),
    preferred_canteens: $$('[name="pref_canteen"]:checked').map(c => c.value),
  };
}

let saveTimer;
function onPrefsChanged() {
  const formPrefs = readForm();
  if (!state.profile) {
    state.guestPrefs = formPrefs;
    store.set("guest_prefs", formPrefs);
    $("#prefsSaved").textContent = "Uložené lokálne.";
    emit(EVENTS.PREFS_CHANGED);
    return;
  }
  state.profile.prefs = formPrefs;
  emit(EVENTS.PREFS_CHANGED);
  clearTimeout(saveTimer);
  $("#prefsSaved").textContent = "Ukladám…";
  saveTimer = setTimeout(async () => {
    try {
      await api.savePrefs(state.profile.prefs);
      $("#prefsSaved").textContent = "Uložené do profilu.";
    } catch (e) {
      $("#prefsSaved").textContent = "Uloženie zlyhalo: " + e.message;
    }
  }, SAVE_DELAY_MS);
}
