// Volania backendu. Chyby API (aj s textom "detail") sa vyhodia ako Error so statusom.

async function request(method, url, body) {
  const r = await fetch(url, {
    method,
    headers: body ? {"Content-Type": "application/json"} : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(data.detail || r.statusText);
    err.status = r.status;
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
  calendar: () => request("GET", "/api/me/calendar"),
  nutrition: date => request("GET", "/api/nutrition" + query({date})),
  plan: () => request("GET", "/api/plan"),
  planAction: (date, action) => request("POST", `/api/plan/${date}/${action}`),
  planApproveAll: () => request("POST", "/api/plan/approve-all"),
};
