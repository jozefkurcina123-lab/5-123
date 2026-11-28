// Volania backendu. Chyby API (aj s textom "detail") sa vyhodia ako Error so statusom.

// FastAPI vracia pri validačných chybách `detail` ako zoznam objektov {type, loc, msg, ctx}.
// Preložíme najčastejšie typy, aby používateľ nevidel "Chyba: [object Object]".
const VALIDATION_MESSAGES = {
  string_too_long: d => `Text je príliš dlhý (max. ${d?.ctx?.max_length} znakov).`,
  string_too_short: d => `Text je príliš krátky (min. ${d?.ctx?.min_length} znakov).`,
  missing: () => "Chýba povinný údaj.",
  json_invalid: () => "Neplatný formát požiadavky.",
  int_parsing: () => "Očakávané je celé číslo.",
  float_parsing: () => "Očakávané je číslo.",
  greater_than: d => `Hodnota musí byť väčšia ako ${d?.ctx?.gt}.`,
  greater_than_equal: d => `Hodnota musí byť aspoň ${d?.ctx?.ge}.`,
  less_than_equal: d => `Hodnota môže byť najviac ${d?.ctx?.le}.`,
};

const validationText = d => (VALIDATION_MESSAGES[d?.type]?.(d)) || d?.msg || "";

/** `detail` z API -> text pre používateľa (nikdy "[object Object]"). */
export function errorText(detail, fallback = "") {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const msgs = detail.map(d => (typeof d === "string" ? d : validationText(d))).filter(Boolean);
    if (msgs.length) return [...new Set(msgs)].join(" ");
  } else if (detail && typeof detail === "object") {
    const msg = validationText(detail);
    if (msg) return msg;
  }
  return fallback;
}

async function request(method, url, body) {
  const r = await fetch(url, {
    method,
    headers: body ? {"Content-Type": "application/json"} : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(errorText(data.detail, r.statusText || `Chyba ${r.status}`));
    err.status = r.status;
    err.detail = data.detail;
    throw err;
  }
  return data;
}

const query = params => {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== ""));
  return q.toString() ? "?" + q : "";
};

export const api = {
  me: () => request("GET", "/api/me"),
  renameMe: name => request("PATCH", "/api/me", {name}),
  changeEmail: (email, password) => request("PATCH", "/api/me/email", {email, password}),
  changePassword: (current_password, new_password) => request("PATCH", "/api/me/password", {current_password, new_password}),
  saveAvatar: avatar_url => request("PUT", "/api/me/avatar", {avatar_url}),
  login: body => request("POST", "/api/auth/login", body),
  register: body => request("POST", "/api/auth/register", body),
  logout: () => request("POST", "/api/auth/logout"),
  savePrefs: prefs => request("PUT", "/api/me/preferences", prefs),
  menu: date => request("GET", "/api/menu" + query({date})),
  annotations: date => request("GET", "/api/annotations" + query({date})),
  cart: body => request("POST", "/api/cart", body),
  purchase: body => request("POST", "/api/purchase", body),
  addPurchase: body => request("POST", "/api/ledger", body),
  updatePurchase: (id, body) => request("PUT", `/api/ledger/${id}`, body),
  deletePurchase: id => request("DELETE", `/api/ledger/${id}`),
  recommend: body => request("POST", "/api/recommend", body),
  report: () => request("GET", "/api/report"),
  nutrition: date => request("GET", "/api/nutrition" + query({date})),
};
