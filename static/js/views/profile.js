// Voliteľné prihlásenie/registrácia a formulár preferencií (hosť ukladá lokálne, prihlásený do profilu).

import {api} from "../api.js";
import {EVENTS, emit, state} from "../state.js";
import {$, $$, selectSegment, store} from "../util.js";
import {migrateGuestCart} from "./cart.js";

const ALLERGENS = ["Obilniny (lepok)", "Kôrovce", "Vajcia", "Ryby", "Arašidy", "Sója", "Mlieko", "Orechy", "Zeler",
  "Horčica", "Sezam", "Oxid siričitý", "Vlčí bôb", "Mäkkýše"];
const SAVE_DELAY_MS = 400;
const DEFAULT_PREFS = {
  diet: "maso", dislikes: "", min_protein_g: 0, max_budget: null,
  skip_types: [], one_meal_only: false, allergens: [], kcal_target: 0,
};

let authMode = "login";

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

  try {
    const user = await api.me();
    onSignedIn(user);
  } catch {
    onSignedOut();
  }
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

function onSignedIn(user) {
  migrateGuestCart(user.id);
  state.profile = user;
  closeAuthModal();
  $("#userName").hidden = false;
  $("#userName").textContent = user.name;
  $("#logoutBtn").hidden = false;
  $("#loginBtn").hidden = true;
  fillForm(user.prefs);
  $("#prefsSaved").textContent = "Ukladá sa do profilu.";
  emit(EVENTS.PROFILE_SELECTED);
}

function onSignedOut() {
  state.profile = null;
  state.guestPrefs = {...DEFAULT_PREFS, ...store.get("guest_prefs", {})};
  $("#userName").hidden = true;
  $("#logoutBtn").hidden = true;
  $("#loginBtn").hidden = false;
  fillForm(state.guestPrefs);
  $("#prefsSaved").textContent = "Ukladá sa lokálne (pre účet sa prihlás).";
  emit(EVENTS.PROFILE_SELECTED);
}

async function onAuthSubmit(e) {
  e.preventDefault();
  showAuthErr("");
  const btn = $("#authSubmit");
  btn.disabled = true;
  try {
    const email = $("#authEmail").value.trim();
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
    showAuthErr(err.message);
  } finally {
    btn.disabled = false;
  }
}

async function onLogout() {
  try {
    await api.logout();
  } catch {
    // aj pri sieťovej chybe prepneme na hosťa
  }
  onSignedOut();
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
