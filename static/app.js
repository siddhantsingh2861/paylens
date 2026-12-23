"use strict";

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const LABEL = { bu: "BU", age_band: "Age band", tenure_band: "Tenure band", then_by: "Then by", group_by: "Group by", as_of: "Rules as of" };
const label = (d) => LABEL[d] || d[0].toUpperCase() + d.slice(1).replace("_", " ");

const STATUS = [
  { key: "breach", label: "Below a statutory minimum", icon: "✕", fill: "#C23A2F" },
  { key: "warning", label: "Statutory warning", icon: "!", fill: "#D29B2B" },
  { key: "unchecked", label: "No minimum wage rule loaded", icon: "?", fill: "url(#hatch)" },
  { key: "ok", label: "Compliant", icon: "✓", fill: "#1F8A5B" },
];
const SEV = { high: { icon: "!", label: "High" }, medium: { icon: "!", label: "Medium" }, low: { icon: "i", label: "Low" } };
const EVENT_COLOR = { "Annual revision": "#257DE0", Promotion: "#F47230", Correction: "#00B894", "Statutory correction": "#00B894", Hire: "#526072" };
const GENDER_COLOR = { Male: "#257DE0", Female: "#F47230" };
const UNIT = { "per hour": "/hr", "per month": "/mo", "per year": "/yr" };

const VIEWS = {
  home: { title: "Home", sub: "", filters: false },
  compliance: { title: "Compliance", sub: "Statutory minimums and pay ranges, by jurisdiction.", filters: true },
  employees: { title: "Employees", sub: "Search anyone in your scope and open their full pay picture.", filters: true },
  cases: { title: "Cases", sub: "Everyone who needs a look, from compliance breaches to pay parity and progression.", filters: true },
  insights: { title: "Insights", sub: "How pay is spread, how it tracks performance and how it has grown.", filters: true },
  equity: { title: "Pay equity", sub: "Gender pay gaps, and how pay, increases and promotions compare across groups.", filters: true },
  explorer: { title: "Explorer", sub: "Cut pay by any two dimensions.", filters: true },
  merit: { title: "Pay cycles", sub: "", filters: false },
  worksheet: { title: "Worksheet", sub: "", filters: false, parent: "merit" },
  calibration: { title: "Calibration", sub: "Compare proposals across functions before approving them.", filters: false },
  requests: { title: "Off-cycle requests", sub: "Promotions and pay changes between cycles, raised by function heads and approved by the rewards team.", filters: false },
  employee: { title: "Employee", sub: "", filters: false, parent: "employees" },
  roles: { title: "Roles", sub: "What each role is worth, scored on six factors. Points place a role in the grade structure.", filters: false },
  role: { title: "Role", sub: "", filters: false, parent: "roles" },
  paymodel: { title: "Pay model", sub: "The pay line PayLens fits to what you actually pay, and the ranges it implies.", filters: false },
  readiness: { title: "Data readiness", sub: "What PayLens has, what it had to estimate, and what would sharpen the analysis.", filters: false },
  rules: { title: "Statutory rules", sub: "", filters: false },
  data: { title: "Data", sub: "", filters: false },
};
const NAV = {
  admin: [["Overview", ["home"]], ["Cycles", ["merit", "calibration", "requests"]], ["Pay structure", ["roles", "paymodel"]], ["People", ["employees", "cases"]],
    ["Analysis", ["insights", "equity", "explorer"]], ["Guardrails", ["compliance", "rules"]], ["Setup", ["readiness", "data"]]],
  analyst: [["Overview", ["home"]], ["People", ["employees", "cases"]], ["Analysis", ["insights", "equity", "explorer"]], ["Pay structure", ["roles", "paymodel"]],
    ["Guardrails", ["compliance", "rules"]], ["Setup", ["data"]]],
  function_head: [["Cycles", ["merit", "requests"]], ["People", ["employees", "cases"]], ["Analysis", ["insights", "explorer"]]],
};

const ICON_PATHS = {
  home: "M3 11l9-7 9 7 M5 9.5V20h5v-6h4v6h5V9.5",
  calibration: "M4 21V14 M4 10V3 M12 21v-9 M12 8V3 M20 21v-5 M20 12V3 M1 14h6 M9 8h6 M17 16h6",
  requests: "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z M14 3v6h6 M12 18v-6 M9 15h6",
  compliance: "M12 3l8 3v6c0 4.5-3.4 8.2-8 9-4.6-.8-8-4.5-8-9V6l8-3z M8.5 12l2.5 2.5 4.5-5",
  employees: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M2 21c0-3.9 3.1-7 7-7s7 3.1 7 7 M17 3.5a4 4 0 0 1 0 7.5 M22 21c0-3.3-2-6-5-6.8",
  cases: "M5 21V4 M5 4h11l-2 4 2 4H5",
  insights: "M4 20V10 M10 20V4 M16 20v-7 M22 20H2",
  equity: "M12 3v18 M5 7h14 M5 7l-3 7a3 3 0 0 0 6 0L5 7z M19 7l-3 7a3 3 0 0 0 6 0l-3-7z M8 21h8",
  explorer: "M3 3h18v18H3z M3 9h18 M3 15h18 M9 3v18",
  merit: "M3 7h18v13H3z M16 13h2 M3 7l3-4h12l3 4",
  rules: "M4 4h11a3 3 0 0 1 3 3v14H7a3 3 0 0 1-3-3V4z M8 8h6 M8 12h6",
  roles: "M4 7h16v13H4z M9 7V4h6v3 M4 12h16",
  paymodel: "M3 3v18h18 M7 15l4-4 3 2 6-7 M7 18h.01 M10 9h.01 M15 16h.01 M18 12h.01",
  readiness: "M9 6h11 M9 12h11 M9 18h11 M3.5 6l1.5 1.5 2.5-3 M3.5 12l1.5 1.5 2.5-3 M3.5 18l1.5 1.5 2.5-3",
  data: "M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3z M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6 M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
};
const icon = (v) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICON_PATHS[v]}"/></svg>`;

let meta = null;
const state = {
  currency: "INR", as_of: "", region: "", country: "", bu: "", function: "", grade: "",
  group_by: "country", then_by: "", metric: "fixed", kind: "", page: 1,
  emp: { q: "", sort: "emp_id", desc: false, page: 1, flagged: false },
  cases: { category: "", type: "", severity: "", page: 1, sort: "", desc: false },
  xsort: "", xdesc: false, tsorts: {}, roles: { q: "", fn: "", show: "" }, pmCountry: "",
  dimension: "nationality", cycleId: null, poolFunction: "", newCycle: false, ws: null,
  nc: { name: "", eff: "", cutoff: "", mode: "total", total: null, flat: 5, pcts: {}, preview: null },
};

const nf = (cur, digits = 0) => new Intl.NumberFormat(cur === "INR" ? "en-IN" : "en-US", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
const fmt = (v, digits = 0) => (v == null ? "–" : nf(state.currency, digits).format(v));
const money = (v, cur) => (v == null ? "–" : `${esc(cur)} ${nf(cur).format(Math.round(v))}`);
const plain = (v) => (v == null ? "–" : new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(v));
const pct = (v, d = 1) => (v == null ? "–" : `${Number(v).toFixed(d)}%`);
const ratio = (v) => (v == null ? "–" : Number(v).toFixed(2));
const compact = (v, cur) => {
  if (v == null) return "–";
  if (cur === "INR") return v >= 1e7 ? `${(v / 1e7).toFixed(2)} Cr` : v >= 1e5 ? `${(v / 1e5).toFixed(1)} L` : nf(cur).format(v);
  return v >= 1e6 ? `${(v / 1e6).toFixed(2)}M` : v >= 1e3 ? `${(v / 1e3).toFixed(0)}k` : nf(cur).format(v);
};
const parseAmount = (text) => {
  const m = String(text ?? "").replace(/,/g, "").trim().toLowerCase().match(/^(\d*\.?\d+)\s*(cr|crore|crores|l|lakh|lakhs|lac|lacs|k|thousand|m|mn|million|b|bn|billion)?$/);
  if (!m) return NaN;
  const scale = { cr: 1e7, crore: 1e7, crores: 1e7, l: 1e5, lakh: 1e5, lakhs: 1e5, lac: 1e5, lacs: 1e5, k: 1e3, thousand: 1e3, m: 1e6, mn: 1e6, million: 1e6, b: 1e9, bn: 1e9, billion: 1e9 }[m[2]] || 1;
  return Math.round(parseFloat(m[1]) * scale);
};
const amountHint = (input, hintId) => {
  const v = parseAmount(input.value), el = $(hintId);
  if (el) el.textContent = Number.isFinite(v) && v > 0 ? `= ${state.currency} ${fmt(v)}` : "Type an amount like 36.5 Cr, 40 L, 4.2M or 3,65,00,000";
};
const ordinal = (n) => { const s = ["th", "st", "nd", "rd"], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
const dateText = (d) => (d ? new Date(d + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "–");
const sw = (s) => `<span class="sw ${s.key}" aria-hidden="true">${s.icon}</span>`;
const sevBadge = (sev) => `<span class="row" data-v="${{ high: 0, medium: 1, low: 2 }[sev]}"><span class="sw ${sev}" aria-hidden="true">${SEV[sev].icon}</span>${SEV[sev].label}</span>`;
const empLink = (id, name) => `<a class="emp" href="#/employee/${encodeURIComponent(id)}">${esc(name || id)}</a>${name ? `<span class="id">${esc(id)}</span>` : ""}`;
const miniBar = (value, max, fill = "#2D3FBF") => `<svg class="mini" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true"><rect width="100" height="8" fill="#E7EBF0"/><rect width="${Math.max(0, Math.min(100, (100 * (value || 0)) / (max || 1))).toFixed(1)}" height="8" fill="${fill}"/></svg>`;
const statusBadge = (s) => `<span class="badge ${esc(s)}">${esc(String(s).replace("_", " ").replace(/^./, (c) => c.toUpperCase()))}</span>`;

function toast(text) {
  let el = $("#toast");
  if (!el) { el = document.createElement("div"); el.id = "toast"; el.setAttribute("role", "status"); document.body.append(el); }
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { el.hidden = true; }, 3000);
}

async function api(path, options) {
  const res = await fetch(path, options);
  if (res.status === 401 && !path.endsWith("/login")) { showLogin(); throw new Error("Your session ended. Sign in again."); }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The server could not complete that request.");
  return body;
}
const send = (path, method, body) => api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function query(extra = {}) {
  const q = new URLSearchParams();
  for (const k of ["currency", "as_of", ...GLOBAL_FILTERS]) if (state[k]) q.set(k, state[k]);
  for (const [k, v] of Object.entries(extra)) if (v !== "" && v != null && v !== false) q.set(k, v);
  return q.toString();
}

function table(headers, rows, numericFrom = 99, cls = "", rowAttrs = () => "") {
  const c = (i) => ((Array.isArray(numericFrom) ? numericFrom.includes(i) : i >= numericFrom) ? ' class="n"' : "");
  const sortable = !/\bnosort\b/.test(cls);
  const th = (h, i) => (sortable && h && !String(h).includes("<button") ? `<button type="button" data-tsort="${i}">${h}</button>` : h);
  return `<div class="scroll"><table class="${cls}"><thead><tr>${headers.map((h, i) => `<th${c(i)}>${th(h, i)}</th>`).join("")}</tr></thead><tbody>${rows
    .map((r, ri) => `<tr ${rowAttrs(ri)}>${r.map((v, i) => (typeof v === "object" && v ? `<td class="${v.cls}">${v.html}</td>` : `<td${c(i)}>${v}</td>`)).join("")}</tr>`).join("")}</tbody></table></div>`;
}
const empty = (text) => `<p class="empty">${esc(text)}</p>`;
const GLOBAL_FILTERS = ["region", "country", "state", "location", "bu", "function", "grade"];

const GEO = ["region", "country", "state", "location"];

function facetOptions(key) {
  const f = meta.facets;
  if (!f) return meta.filters[key] || [];
  const at = f.keys.indexOf(key), level = GEO.indexOf(key);
  const narrows = (k) => (level >= 0 ? GEO.indexOf(k) >= 0 && GEO.indexOf(k) < level : GEO.includes(k));
  const others = f.keys.map((k, i) => [i, k]).filter(([i, k]) => i !== at && state[k] && narrows(k)).map(([i, k]) => [i, state[k]]);
  const found = new Set(f.rows.filter((r) => others.every(([i, v]) => r[i] === v)).map((r) => r[at]).filter(Boolean));
  return (meta.filters[key] || []).filter((v) => found.has(v));
}

function fillParents(key) {
  const f = meta.facets, level = GEO.indexOf(key);
  if (!f || level < 1 || !state[key]) return;
  const at = f.keys.indexOf(key);
  const rows = f.rows.filter((r) => r[at] === state[key]);
  for (const parent of GEO.slice(0, level)) {
    const values = new Set(rows.map((r) => r[f.keys.indexOf(parent)]).filter(Boolean));
    if (values.size === 1) state[parent] = [...values][0];
  }
}

function reconcileFilters() {
  let changed = true;
  while (changed) {
    changed = false;
    for (const k of GLOBAL_FILTERS) if (state[k] && !facetOptions(k).includes(state[k])) { state[k] = ""; changed = true; }
  }
}
const globalFilters = () => GLOBAL_FILTERS.filter((k) => state[k]).map((k) => `${label(k)}: ${state[k]}`);
const plural = (n, one, many = `${one}s`) => `${fmt(n)} ${n === 1 ? one : many}`;
const andList = (items) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

function countBar({ noun, nouns = `${noun}s`, total, all, page, perPage, filters = [], groups, groupNoun = "group", notes = [], clear, filterable = true }) {
  const word = (n) => (n === 1 ? noun : nouns);
  let lead;
  if (!total) lead = `No ${nouns} to show`;
  else if (perPage && total > perPage) lead = `Showing ${fmt((page - 1) * perPage + 1)}–${fmt(Math.min(total, page * perPage))} of ${fmt(total)} ${word(total)}`;
  else lead = `Showing ${!filters.length && total > 1 ? "all " : ""}${fmt(total)} ${word(total)}`;
  if (groups) lead += ` in ${plural(groups, groupNoun)}`;
  const parts = [];
  if (filters.length) parts.push(`${all != null && all !== total ? `Filtered from ${fmt(all)} by` : "Filtered by"} ${andList(filters.map(esc))}.`);
  else if (filterable) parts.push("No filters applied.");
  if (perPage && total > perPage) parts.push(`Page ${page} of ${Math.ceil(total / perPage)}.`);
  parts.push(...notes);
  return `<p class="countbar" role="status"><strong>${lead}.</strong> ${parts.join(" ")}${filters.length && clear ? ` <button type="button" class="linkbtn" data-clear="${clear}">Clear filters</button>` : ""}</p>`;
}

const CLEARERS = {
  global: () => { GLOBAL_FILTERS.forEach((k) => { state[k] = ""; }); state.page = 1; state.emp.page = 1; state.cases.page = 1; },
  ex: () => { CLEARERS.global(); state.kind = ""; state.page = 1; },
  emp: () => { CLEARERS.global(); Object.assign(state.emp, { q: "", flagged: false, page: 1 }); },
  cases: () => { CLEARERS.global(); Object.assign(state.cases, { category: "", type: "", severity: "", page: 1 }); },
  roles: () => { Object.assign(state.roles, { q: "", fn: "", show: "" }); },
  req: () => { state.req.status = ""; },
  ws: () => {
    Object.assign(state.ws, { q: "", grade: "", bu: "", location: "", rating: "", show: "" });
    $$("[data-wsf]").forEach((s) => { if (s.dataset.wsf !== "group") s.value = ""; });
    const q = $("#ws-q"); if (q) q.value = "";
  },
};

const SCOPE_VIEWS = new Set(["compliance", "cases", "insights", "equity"]);
async function scopeCount(view) {
  if (!SCOPE_VIEWS.has(view)) return;
  const d = await api(`/api/headcount?${query()}`);
  const f = globalFilters(), host = $("#controls");
  if (!host || route().view !== view) return;
  const text = f.length ? `<strong>${fmt(d.shown)} of ${plural(d.all, "person", "people")}</strong> match ${andList(f.map(esc))}. <button type="button" class="linkbtn" data-clear="global">Clear filters</button>`
    : `<strong>All ${plural(d.all, "person", "people")}</strong> ${role() === "admin" ? "in the data" : "in your scope"}. No filters applied.`;
  host.querySelector(".scopecount")?.remove();
  host.insertAdjacentHTML("beforeend", `<p class="scopecount" role="status">${text}</p>`);
}
const sortHead = (attr, sort, desc, key, text) => `<button type="button" data-${attr}="${key}" ${sort === key ? `aria-sort="${desc ? "descending" : "ascending"}"` : ""}>${text}</button>`;

const SCALE = { cr: 1e7, crore: 1e7, l: 1e5, lakh: 1e5, k: 1e3, m: 1e6, mn: 1e6, b: 1e9, bn: 1e9 };
function cellValue(td) {
  const tagged = td.dataset.v !== undefined ? td : td.querySelector("[data-v]");
  if (tagged) { const v = tagged.dataset.v; return v === "" ? null : Number.isNaN(Number(v)) ? v.toLowerCase() : Number(v); }
  const box = td.querySelector("input[type=checkbox]");
  if (box) return box.checked ? 1 : 0;
  const field = td.querySelector("input,select,textarea");
  if (field) return field.value === "" ? null : Number.isNaN(Number(field.value)) ? field.value.toLowerCase() : Number(field.value);
  const s = td.textContent.replace(/\s+/g, " ").trim();
  if (!s || /^[–—-]$/.test(s) || /^(none|none yet|too few|not fitted|review)$/i.test(s)) return null;
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return Date.parse(s.slice(0, 10));
  if (/^(\d{1,2} )?[A-Z][a-z]{2,8} \d{4}$/.test(s)) { const d = Date.parse(/^\d/.test(s) ? s : `1 ${s}`); if (!Number.isNaN(d)) return d; }
  const m = s.replace(/^[A-Z]{3}\s+/, "").replace(/,/g, "").replace(/−/g, "-").match(/^([+-]?\d+(?:\.\d+)?)\s*(cr|crore|l|lakh|k|m|mn|b|bn)?(?![a-z])/i);
  if (m) return Number(m[1]) * (SCALE[(m[2] || "").toLowerCase()] || 1);
  return s.toLowerCase();
}

function compareValues(a, b, desc) {
  if (a == null || b == null) return a == null && b == null ? 0 : a == null ? 1 : -1;
  if (typeof a !== typeof b) return typeof a === "number" ? -1 : 1;
  const r = typeof a === "number" ? a - b : a.localeCompare(b, undefined, { numeric: true });
  return desc ? -r : r;
}

function sortTable(btn, desc) {
  const th = btn.closest("th"), tableEl = btn.closest("table"), tbody = tableEl?.tBodies[0];
  if (!tbody) return;
  const col = [...th.parentElement.children].indexOf(th);
  const rows = [...tbody.rows];
  if (desc === undefined) {
    const current = btn.getAttribute("aria-sort");
    if (current) desc = current === "ascending";
    else {
      const vals = rows.map((r) => r.cells[col] && cellValue(r.cells[col])).filter((v) => v != null);
      desc = vals.length > 0 && vals.filter((v) => typeof v === "number").length > vals.length / 2;
    }
  }
  tableEl.querySelectorAll("th button[data-tsort]").forEach((b) => b.removeAttribute("aria-sort"));
  btn.setAttribute("aria-sort", desc ? "descending" : "ascending");
  const segments = [[]], anchors = [];
  rows.forEach((r) => {
    if (r.classList.contains("grouprow") || r.classList.contains("totalrow") || r.cells.length !== th.parentElement.children.length) { anchors.push(r); segments.push([]); }
    else segments[segments.length - 1].push(r);
  });
  const keyed = (seg) => seg.map((r) => [cellValue(r.cells[col]), r]).sort((x, y) => compareValues(x[0], y[0], desc)).map((x) => x[1]);
  const frag = document.createDocumentFragment();
  segments.forEach((seg, i) => { if (i) frag.appendChild(anchors[i - 1]); keyed(seg).forEach((r) => frag.appendChild(r)); });
  tbody.appendChild(frag);
  const all = [...$("#view").querySelectorAll("table")];
  state.tsorts[`${location.hash}|${all.indexOf(tableEl)}`] = { col: Number(btn.dataset.tsort), desc };
}

function reapplySorts() {
  [...$("#view").querySelectorAll("table")].forEach((tableEl, i) => {
    const s = state.tsorts[`${location.hash}|${i}`];
    const btn = s && tableEl.querySelector(`th button[data-tsort="${s.col}"]`);
    if (btn) sortTable(btn, s.desc);
  });
}

function showLogin() { $("#app").hidden = true; $("#login").hidden = false; window.scrollTo(0, 0); }
const role = () => meta.user.role;
const CASES_SUB = VIEWS.cases.sub;
const defaultView = () => (role() === "function_head" ? "merit" : "home");
const allowedView = (v) => { const views = (NAV[role()] || NAV.analyst).flatMap(([, vs]) => vs); return views.includes(v) || views.includes(VIEWS[v]?.parent); };

function route() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const view = VIEWS[parts[0]] && allowedView(parts[0]) ? parts[0] : defaultView();
  return { view, args: parts.slice(1) };
}

async function start() {
  try { meta = await api("/api/meta"); reconcileFilters(); } catch { return showLogin(); }
  state.as_of = state.as_of || meta.today;
  state.nc.cutoff = state.nc.cutoff || meta.today;
  $("#login").hidden = true;
  $("#app").hidden = false;
  const u = meta.user;
  const roleName = { admin: "Rewards team", analyst: "HR analyst", function_head: `${u.function} head` }[u.role] || u.role;
  $("#who").textContent = u.username;
  $("#scope").textContent = `${roleName}. Sees ${u.country || "all countries"}, ${u.bu ? u.bu + " BU" : "all BUs"}${u.function ? `, ${u.function} only` : ""}.`;
  VIEWS.merit.title = u.role === "admin" ? "Pay cycles" : "My budgets";
  VIEWS.requests.title = u.role === "admin" ? "Off-cycle requests" : "Requests";
  const head = u.role === "function_head";
  VIEWS.employees.title = head ? "My team" : "Employees";
  VIEWS.employees.sub = head ? `Everyone in ${u.function}. Open a person to see their pay, peers and history.` : "Search anyone in your scope and open their full pay picture.";
  VIEWS.cases.sub = head ? `People in ${u.function} whose pay needs a look, from statutory breaches to parity and progression.` : CASES_SUB;
  $("#tabs").innerHTML = (NAV[u.role] || NAV.analyst).map(([group, views]) =>
    `<div class="navgroup"><p>${group}</p>${views.map((v) => `<a href="#/${v}" data-view="${v}">${icon(v)}<span>${VIEWS[v].title}</span></a>`).join("")}</div>`).join("");
  render();
}

function select(name, options, all) {
  const items = (all !== undefined ? [["", all]] : []).concat(options.map((o) => (Array.isArray(o) ? o : [o, o])));
  return `<label>${esc(label(name))}<select data-key="${name}">${items
    .map(([v, t]) => `<option value="${esc(v)}" ${state[name] === v ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
}

function controls(view) {
  if (!VIEWS[view].filters) return "";
  let html = GLOBAL_FILTERS.filter((k) => (meta.filters[k] || []).length > 1).map((k) => {
    const opts = facetOptions(k);
    return opts.length ? select(k, opts, "All") : `<label>${esc(label(k))}<select data-key="${k}" disabled><option>Not recorded</option></select></label>`;
  }).join("");
  html += `<span class="sep"></span><label>As of<input type="date" data-key="as_of" value="${esc(state.as_of)}"></label>`;
  if (view !== "equity") html += select("currency", meta.currencies);
  if (view === "explorer") {
    const dims = meta.dimensions.map((d) => [d, label(d)]);
    html += `<span class="sep"></span>` + select("group_by", dims) + select("then_by", dims, "None") +
      select("metric", [["fixed", "Fixed pay"], ["total", "Total pay"], ["base", "Basic"], ["variable", "Variable"]]);
  }
  return html;
}

let renderId = 0;
async function render() {
  const id = ++renderId;
  const { view, args } = route();
  const navView = VIEWS[view].parent || view;
  $$("#tabs a").forEach((a) => { a.classList.toggle("on", a.dataset.view === navView); a.toggleAttribute("aria-current", a.dataset.view === navView); });
  $("#title").textContent = VIEWS[view].title;
  $("#subtitle").textContent = VIEWS[view].sub;
  try { $("#controls").innerHTML = controls(view); }
  catch (err) { $("#controls").innerHTML = ""; $("#view").innerHTML = `<p class="error">This screen could not load: ${esc(err.message)}. If the server was just updated, restart it and refresh the page.</p>`; return; }
  const views = { home: homeView, compliance, employees, cases, insights, equity, explorer, merit, worksheet, employee, rules: rulesView, data: dataView, roles: rolesView, role: roleView, paymodel: payModelView, readiness: readinessView, calibration: calibrationView, requests: requestsView };
  try {
    const html = await views[view](...args);
    if (id !== renderId) return;
    $("#view").innerHTML = html;
    after[view]?.(...args);
    reapplySorts();
    scopeCount(view).catch(() => {});
  } catch (err) {
    if (id === renderId) $("#view").innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
}
const after = {};

function statusBar(c) {
  const total = c.headcount || 1, gap = 3;
  let x = 0, rects = "";
  const parts = STATUS.filter((s) => c.status[s.key] > 0);
  const usable = 1000 - gap * (parts.length - 1);
  parts.forEach((s, i) => {
    const n = c.status[s.key], w = (usable * n) / total;
    const tip = `${c.country}: ${n} of ${c.headcount} (${Math.round((100 * n) / total)}%) ${s.label.toLowerCase()}`;
    rects += `<rect x="${x.toFixed(1)}" y="0" width="${w.toFixed(1)}" height="14" fill="${s.fill}" data-tip="${esc(tip)}"/>`;
    x += w + (i < parts.length - 1 ? gap : 0);
  });
  return `<svg class="jbar" viewBox="0 0 1000 14" preserveAspectRatio="none" role="img" aria-label="${esc(parts.map((s) => `${c.status[s.key]} ${s.label}`).join(", "))}">${rects}</svg>`;
}

function strip(countries) {
  const groups = meta.filters.region.map((r) => [r, countries.filter((c) => c.region === r)]).filter(([, cs]) => cs.length);
  const rows = (cs) => cs.map((c) => {
    const flag = c.status.breach ? `${sw(STATUS[0])} ${c.status.breach} below minimum`
      : c.status.unchecked === c.headcount ? `${sw(STATUS[2])} No rule loaded` : `<span class="muted">No breaches</span>`;
    return `<div class="jrow"><span class="jname">${esc(c.country)}</span><span class="jcount">${fmt(c.headcount)}</span>${statusBar(c)}<span class="jflag">${flag}</span></div>`;
  }).join("");
  return `<ul class="legend">${STATUS.map((s) => `<li>${sw(s)}${s.label}</li>`).join("")}</ul>` +
    groups.map(([r, cs]) => `<div class="region"><h3>${esc(r)}</h3>${rows(cs)}</div>`).join("");
}

async function compliance() {
  const [o, ex] = await Promise.all([api(`/api/overview?${query()}`), api(`/api/exceptions?${query({ kind: state.kind, page: state.page, sort: state.xsort, desc: state.xdesc ? "true" : "" })}`)]);
  const C = o.countries;
  const sum = (k) => C.reduce((t, c) => t + c[k], 0);
  const breaches = sum("breaches"), cur = esc(state.currency);
  const asOf = state.as_of === meta.today ? "today" : `on ${dateText(state.as_of)}`;
  const lede = breaches
    ? `<strong>${fmt(breaches)} ${breaches === 1 ? "person is" : "people are"}</strong> paid below a statutory minimum ${asOf}. Bringing them up costs <strong>${cur} ${fmt(sum("breach_cost"))}</strong> a year.`
    : `Everyone in view is paid at or above the statutory minimum ${asOf}.`;
  const facts = [["Statutory warnings", fmt(sum("warnings"))], ["Below their pay range", fmt(sum("below_range"))],
    [`Cost to reach range minimum, ${cur} a year`, fmt(sum("range_cost"))], ["No minimum wage rule loaded", fmt(C.reduce((t, c) => t + c.status.unchecked, 0))]];
  const bus = [...new Set(o.heatmap.map((h) => h.bu))].sort();
  const heat = table(["Country", ...bus.map(esc)], C.map((c) => [esc(c.country), ...bus.map((b) => {
    const h = o.heatmap.find((x) => x.country === c.country && x.bu === b);
    if (!h) return { cls: "cell", html: "–" };
    const share = h.exceptions / h.headcount, step = Math.min(4, Math.floor(share * 10));
    return { cls: `cell h${step}`, html: `${Math.round(share * 100)}% <span class="muted">of ${h.headcount}</span>` };
  })]), 99, "heat");
  const kinds = [["", "All"], ["breach", "Breaches"], ["warning", "Warnings"], ["range", "Pay range"]];
  const icon = { breach: STATUS[0], warning: STATUS[1] };
  const pages = Math.max(1, Math.ceil(ex.total / ex.per_page));
  const xh = (key, text) => sortHead("xsort", state.xsort, state.xdesc, key, text);
  const list = table([xh("type", "Type"), xh("name", "Employee"), xh("country", "Country"), xh("bu", "BU"), xh("grade", "Grade"), xh("issue", "Issue"), xh("actual", "Paid"), xh("required", "Required")],
    ex.rows.map((r) => [
      `<span class="row">${icon[r.type] ? sw(icon[r.type]) : ""}${r.type === "range" ? "Pay range" : r.type[0].toUpperCase() + r.type.slice(1)}</span>`,
      empLink(r.emp_id, r.name), esc(r.country), esc(r.bu), esc(r.grade),
      r.source ? `<a href="${esc(r.source)}" target="_blank" rel="noopener noreferrer" title="${esc(r.note)}">${esc(r.issue)}</a>` : esc(r.issue),
      plain(r.actual), `${plain(r.required)} <span class="muted">${r.unit === "% of total" ? "% of pay" : esc(r.currency) + UNIT[r.unit]}</span>`]), 6);
  return `<section class="lede"><p class="lede-text">${lede}</p><dl class="facts">${facts.map(([t, v]) => `<div><dt>${esc(t)}</dt><dd>${v}</dd></div>`).join("")}</dl></section>
    <section class="block"><h2>Jurisdictions</h2><p class="sub">Each bar is one country's headcount, split by each person's worst statutory finding.</p>${strip(C)}</section>
    <section class="block"><h2>Exception rate by BU</h2><p class="sub">Share of people with a statutory finding or pay outside their range.</p>${heat}</section>
    <section class="block"><h2>Exceptions <span class="muted">${fmt(ex.total)}</span></h2>
      <div class="toolbar"><div class="seg" role="group" aria-label="Exception type">${kinds.map(([k, t]) => `<button type="button" data-kind="${k}" class="${state.kind === k ? "on" : ""}" aria-pressed="${state.kind === k}">${t}</button>`).join("")}</div>
      <a class="btn" href="/api/exceptions.csv?${esc(query({ kind: state.kind }))}">Download exceptions</a></div>
      ${countBar({ noun: "exception", total: ex.total, all: ex.all, page: ex.page, perPage: ex.per_page, clear: "ex",
        filters: [...(state.kind ? [`Type: ${kinds.find(([k]) => k === state.kind)[1]}`] : []), ...globalFilters()] })}
      ${list}
      <div class="pager"><button type="button" class="btn" data-page="-1" ${ex.page <= 1 ? "disabled" : ""}>Previous</button><span class="muted">Page ${ex.page} of ${pages}</span><button type="button" class="btn" data-page="1" ${ex.page >= pages ? "disabled" : ""}>Next</button></div>
    </section>`;
}

async function employees() {
  return `<section class="block"><div class="toolbar"><div class="row">
      <input type="search" id="emp-q" value="${esc(state.emp.q)}" placeholder="Search by name, employee ID or title" aria-label="Search employees">
      <label class="row"><input type="checkbox" id="emp-flagged" ${state.emp.flagged ? "checked" : ""}> Only people with cases</label></div></div>
      <div id="emp-table">${await employeeTable()}</div></section>`;
}

async function employeeTable() {
  const e = state.emp;
  const data = await api(`/api/employees?${query({ q: e.q, sort: e.sort, desc: e.desc ? "true" : "", page: e.page, flagged: e.flagged ? "true" : "" })}`);
  const head = (key, text, numeric) => `<button type="button" data-sort="${key}" ${e.sort === key ? `aria-sort="${e.desc ? "descending" : "ascending"}"` : ""}>${text}</button>`;
  const rows = data.rows.map((r) => [
    empLink(r.emp_id, r.name), esc(r.country), esc(r.function), esc(r.grade), esc(r.designation),
    fmt(r.fixed_reporting), ratio(r.compa), r.model_gap == null ? "–" : `${r.model_gap > 0 ? "+" : ""}${r.model_gap.toFixed(0)}%`, r.peer_pct == null ? '<span class="muted">–</span>' : `<span class="minicell">${miniBar(r.peer_pct, 100)}${r.peer_pct}</span>`,
    r.rating ?? "–", r.months_since_increase >= 24 ? `<span class="row"><span class="sw medium" aria-hidden="true">!</span>${r.months_since_increase} mo</span>` : `${r.months_since_increase} mo`,
    r.cases ? `<span class="row"><span class="sw ${r.worst}" aria-hidden="true">${SEV[r.worst].icon}</span>${r.cases}</span>` : '<span class="muted">None</span>']);
  const pages = Math.max(1, Math.ceil(data.total / data.per_page));
  const bar = countBar({ noun: "employee", total: data.total, all: data.all, page: data.page, perPage: data.per_page, clear: "emp",
    filters: [...(e.q.trim() ? [`Search: “${e.q.trim()}”`] : []), ...(e.flagged ? ["Only people with cases"] : []), ...globalFilters()] });
  return bar + (rows.length ? table([head("name", "Employee"), head("country", "Country"), head("function", "Function"), head("grade", "Grade"), head("designation", "Title"),
      head("fixed", `Fixed pay, ${esc(state.currency)}`), head("compa", "Compa-ratio"), head("model_gap", "Vs pay line"), head("peer_pct", "Peer percentile"), head("rating", "Rating"),
      head("months_since_increase", "Since last increase"), head("cases", "Cases")], rows, 5, "", (i) => `class="click" data-href="#/employee/${encodeURIComponent(data.rows[i].emp_id)}"`)
    : empty("No one matches. Clear the search or the filters.")) +
    `<div class="pager"><button type="button" class="btn" data-epage="-1" ${data.page <= 1 ? "disabled" : ""}>Previous</button><span class="muted">Page ${data.page} of ${pages}</span><button type="button" class="btn" data-epage="1" ${data.page >= pages ? "disabled" : ""}>Next</button></div>`;
}

async function refreshEmployees() {
  const el = $("#emp-table");
  if (el) el.innerHTML = await employeeTable();
}

function rangeChart(p) {
  const r = p.range;
  if (!r) return empty("No pay range is set for this grade.");
  const peer = p.peers?.median;
  const lo = Math.min(r.min, p.fixed, peer ?? r.min) * 0.93, hi = Math.max(r.max, p.fixed, peer ?? r.max) * 1.05;
  const W = 500, L = 10, R = 490, x = (v) => L + ((v - lo) / (hi - lo)) * (R - L);
  const cur = p.currency;
  let s = `<rect x="${x(r.min)}" y="34" width="${x(r.max) - x(r.min)}" height="18" rx="3" fill="#E8EBFA"/>`;
  [0.25, 0.75].forEach((q) => { const v = r.min + q * (r.max - r.min); s += `<line x1="${x(v)}" x2="${x(v)}" y1="34" y2="52" stroke="#FFFFFF" stroke-width="2"/>`; });
  s += `<line x1="${x(r.mid)}" x2="${x(r.mid)}" y1="30" y2="56" stroke="#2D3FBF" stroke-width="2"/>`;
  for (const [v, t, anchor] of [[r.min, "Min", "start"], [r.mid, "Mid", "middle"], [r.max, "Max", "end"]])
    s += `<text x="${x(v)}" y="72" text-anchor="${anchor}">${t} ${compact(v, cur)}</text>`;
  if (peer) s += `<line x1="${x(peer)}" x2="${x(peer)}" y1="30" y2="56" stroke="#526072" stroke-width="1.5" stroke-dasharray="3 3" data-tip="Peer median ${esc(money(peer, cur))}"/><text x="${x(peer)}" y="88" text-anchor="middle">Peer median</text>`;
  s += `<path d="M ${x(p.fixed) - 7} 14 L ${x(p.fixed) + 7} 14 L ${x(p.fixed)} 26 Z" fill="#16202E"/>`;
  s += `<text class="strong" x="${Math.min(R - 60, Math.max(L + 60, x(p.fixed)))}" y="9" text-anchor="middle">${esc(compact(p.fixed, cur))}</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} 94" role="img" aria-label="Fixed pay ${esc(money(p.fixed, cur))} against range ${esc(money(r.min, cur))} to ${esc(money(r.max, cur))}">${s}</svg>`;
}

function peerStrip(p) {
  const pts = p.peers?.points;
  if (!pts) return "";
  const vals = pts.map((q) => q.fixed), lo = Math.min(...vals) * 0.97, hi = Math.max(...vals) * 1.03;
  const W = 1080, H = 120, L = 10, R = 1070, x = (v) => L + ((v - lo) / (hi - lo)) * (R - L);
  let s = "";
  for (let i = 0; i <= 4; i++) {
    const v = lo + ((hi - lo) * i) / 4;
    s += `<line x1="${x(v)}" x2="${x(v)}" y1="8" y2="92" stroke="#E7EBF0"/><text x="${x(v)}" y="110" text-anchor="${i === 0 ? "start" : i === 4 ? "end" : "middle"}">${esc(compact(v, p.currency))}</text>`;
  }
  s += `<line x1="${x(p.peers.median)}" x2="${x(p.peers.median)}" y1="4" y2="96" stroke="#526072" stroke-dasharray="3 3"/>`;
  pts.forEach((q, i) => {
    if (q.self) return;
    const y = 18 + ((i * 37) % 66);
    const tip = `${q.gender === "Female" ? "Woman" : q.gender === "Male" ? "Man" : "Peer"}, ${q.tenure} yrs, rated ${q.rating ?? "–"}: ${money(q.fixed, p.currency)}`;
    s += `<circle cx="${x(q.fixed).toFixed(1)}" cy="${y}" r="4.5" fill="${GENDER_COLOR[q.gender] || "#A9B2BE"}" fill-opacity=".85" stroke="#FFFFFF" stroke-width="1.5" data-tip="${esc(tip)}"/>`;
  });
  s += `<circle cx="${x(p.fixed).toFixed(1)}" cy="51" r="8" fill="#16202E" stroke="#FFFFFF" stroke-width="2.5" data-tip="${esc(p.name)}: ${esc(money(p.fixed, p.currency))}"/>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(p.name)} among ${pts.length} peers">${s}</svg>
    <ul class="legend"><li><span class="dot" aria-hidden="true"></span><svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="5" fill="#16202E"/></svg>${esc(p.name)}</li><li><span class="dot s1"></span>Men</li><li><span class="dot s2"></span>Women</li><li>Dashed line: peer median</li></ul>`;
}

function historyChart(p) {
  const ev = p.events.filter((e) => e.fixed_after);
  if (ev.length < 2) return empty("Not enough pay history to chart.");
  const t = (d) => new Date(d + "T00:00:00").getTime();
  const end = t(state.as_of || meta.today);
  const start = t(ev[0].effective_date);
  const vals = ev.map((e) => e.fixed_after), lo = Math.min(...vals) * 0.9, hi = Math.max(...vals) * 1.06;
  const W = 1080, H = 240, L = 64, R = 1064, T = 12, B = 206;
  const x = (d) => L + ((t(d) - start) / Math.max(1, end - start)) * (R - L), xt = (ms) => L + ((ms - start) / Math.max(1, end - start)) * (R - L);
  const y = (v) => B - ((v - lo) / (hi - lo)) * (B - T);
  let s = "";
  for (let i = 0; i <= 3; i++) {
    const v = lo + ((hi - lo) * i) / 3;
    s += `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="#E7EBF0"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${esc(compact(v, p.currency))}</text>`;
  }
  const y0 = new Date(start).getFullYear(), y1 = new Date(end).getFullYear(), stepY = Math.max(1, Math.ceil((y1 - y0) / 8));
  for (let yr = y0 + 1; yr <= y1; yr += stepY) s += `<text x="${xt(new Date(yr, 0, 1).getTime())}" y="${B + 18}" text-anchor="middle">${yr}</text>`;
  let d = `M ${x(ev[0].effective_date)} ${y(ev[0].fixed_after)}`;
  ev.slice(1).forEach((e) => { d += ` H ${x(e.effective_date)} V ${y(e.fixed_after)}`; });
  d += ` H ${R}`;
  s += `<path d="${d}" fill="none" stroke="#16202E" stroke-width="2"/>`;
  ev.forEach((e) => {
    const tip = `${dateText(e.effective_date)}. ${e.event}${e.pct != null ? ` +${Number(e.pct).toFixed(1)}%` : ""}${e.grade_from && e.grade_from !== e.grade_to ? ` ${e.grade_from} to ${e.grade_to}` : ""}: ${money(e.fixed_after, p.currency)}`;
    s += `<circle cx="${x(e.effective_date).toFixed(1)}" cy="${y(e.fixed_after).toFixed(1)}" r="${e.event === "Annual revision" ? 4 : 6}" fill="${EVENT_COLOR[e.event]}" stroke="#FFFFFF" stroke-width="1.5" data-tip="${esc(tip)}"/>`;
  });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Fixed pay over time for ${esc(p.name)}">${s}</svg>
    <ul class="legend">${["Hire", "Annual revision", "Promotion", "Correction"].map((k) => `<li><svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="5" fill="${EVENT_COLOR[k]}"/></svg>${k}</li>`).join("")}</ul>`;
}

async function employee(id) {
  const p = await api(`/api/employee/${encodeURIComponent(id)}?${query()}`);
  $("#title").textContent = p.name;
  $("#subtitle").textContent = `${p.designation}. ${p.function} function, ${p.bu} BU.`;
  const cur = p.currency, h = p.history, peers = p.peers;
  const facts = [["Employee ID", esc(p.emp_id)], ["Grade", esc(p.grade)], ["Location", `${esc(p.location)}, ${esc(p.country)}`],
    ["Tenure", `${p.tenure} yrs <span class="muted">since ${dateText(p.hire_date)}</span>`], ["Rating", p.rating ?? "–"],
    ["Gender", esc(p.gender)], ["Age", p.age], ["Nationality", esc(p.nationality)]];
  const flags = p.cases.length ? `<section class="block"><h2>Needs attention <span class="muted">${p.cases.length}</span></h2><p class="sub">Select a case to see how it was worked out.</p><ul class="flags">${p.cases.map((c) =>
    `<li><span class="sw ${c.severity}" aria-hidden="true">${SEV[c.severity].icon}</span>${working(c, `<b>${esc(c.type)}</b><span class="cat">${esc(c.category)}, ${SEV[c.severity].label.toLowerCase()}</span><br><span class="muted">${esc(c.detail)}${c.cost ? ` Cost to fix about ${money(c.cost, c.currency)} a year.` : ""}</span>`)}</li>`).join("")}</ul></section>` : "";
  const varShare = p.total ? (100 * (p.variable || 0)) / p.total : 0;
  const pay = `<section class="block"><h2>Pay</h2><p class="sub">Annual amounts in ${esc(cur)}.</p><dl class="kv">
      <dt>Basic</dt><dd>${money(p.base, cur)}</dd><dt>Dearness allowance</dt><dd>${money(p.da, cur)}</dd><dt>Allowances</dt><dd>${money(p.allowances, cur)}</dd>
      <dt class="total">Fixed pay</dt><dd class="total">${money(p.fixed, cur)}</dd><dt>Variable at target</dt><dd>${money(p.variable, cur)}</dd>
      <dt class="total">Total pay</dt><dd class="total">${money(p.total, cur)}</dd><dt>Variable share of total</dt><dd>${pct(varShare)}</dd>
      <dt>Basic and DA share of total</dt><dd>${pct(p.total ? (100 * ((p.base || 0) + (p.da || 0))) / p.total : 0)}</dd></dl></section>`;
  const rangeText = p.range ? `Compa-ratio <strong>${ratio(p.compa_ratio)}</strong>. ${p.penetration < 0 ? "Below the range minimum" : p.penetration > 100 ? "Above the range maximum" : `${p.penetration}% of the way through the range`}.` : "";
  const modelText = p.model_pay ? `<p class="note">Role worth <strong>${p.role_points} points</strong> (${allowedView("roles") ? (p.points_source === "evaluated" ? `<a href="#/role/${encodeURIComponent(p.designation)}">scored role</a>` : `estimated from ${esc(p.grade)}, <a href="#/role/${encodeURIComponent(p.designation)}">score the role</a>`) : (p.points_source === "evaluated" ? "scored role" : `estimated from ${esc(p.grade)}`)}). The pay line puts this role in ${esc(p.function)}, ${esc(p.location)} at ${money(p.model_pay, cur)}, so this person is ${Math.abs(p.model_gap)}% ${p.model_gap < 0 ? "below" : "above"} it.${p.range?.source === "model" ? " No range is uploaded for this grade, so the range shown is modelled from the pay line." : ""}</p>` : "";
  const range = `<section class="block"><h2>Position in range</h2><p class="sentence">${rangeText}</p>${rangeChart(p)}${modelText}
      ${p.next_grade ? `<p class="note">The median for ${esc(p.next_grade.grade)} in the same function and country is ${money(p.next_grade.median, cur)}, ${pct(100 * (p.next_grade.median / p.fixed - 1), 0)} above current fixed pay.</p>` : ""}</section>`;
  const standing = peers ? `<section class="block"><h2>Standing among peers</h2>
      <p class="sentence">Paid more than <strong>${peers.percentile}%</strong> of ${peers.n} peers: ${esc(peers.label)}.</p>${peerStrip(p)}
      <div class="grid3"><dl class="kv"><dt>Peer median</dt><dd>${money(peers.median, cur)}</dd><dt>Middle half</dt><dd>${compact(peers.p25, cur)} to ${compact(peers.p75, cur)}</dd><dt>Lowest to highest</dt><dd>${compact(peers.min, cur)} to ${compact(peers.max, cur)}</dd></dl>
      <dl class="kv"><dt>Women's median <span class="muted">(${peers.women})</span></dt><dd>${peers.women_median ? money(peers.women_median, cur) : "Too few"}</dd><dt>Men's median <span class="muted">(${peers.men})</span></dt><dd>${peers.men_median ? money(peers.men_median, cur) : "Too few"}</dd><dt>Same title median</dt><dd>${peers.title_median ? money(peers.title_median, cur) : "Too few"}</dd></dl>
      <dl class="kv"><dt>This person vs median</dt><dd>${pct(100 * (p.fixed / peers.median - 1))}</dd><dt>Peer median compa-ratio</dt><dd>${ratio(peers.compa_median)}</dd><dt>Own compa-ratio</dt><dd>${ratio(p.compa_ratio)}</dd></dl></div></section>`
    : `<section class="block"><h2>Standing among peers</h2>${empty("Fewer than five peers in the same grade and country, so there is no fair comparison.")}</section>`;
  const histFacts = [["Joined as", `${esc(h.hire_grade || "–")} on ${compact(h.hire_fixed, cur)}`], ["Growth since joining", pct(h.growth_since_hire)],
    ["Yearly growth", pct(h.cagr)], ["Average annual revision", pct(h.avg_revision)], ["Promotions", h.promotions],
    ["Last increase", h.last_increase ? `${new Date(h.last_increase + "T00:00:00").toLocaleDateString("en-GB", { month: "short", year: "numeric" })} <small>${h.months_since_increase} mo ago</small>` : "None yet"], ["Time in grade", `${h.years_in_grade} yrs`]];
  const timeline = table(["Date", "Event", "Grade", "Before", "After", "Change", "Note"], [...p.events].reverse().map((e) => [
    dateText(e.effective_date), `<span class="ev"><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="5" fill="${EVENT_COLOR[e.event]}"/></svg>${esc(e.event)}</span>`,
    e.grade_from && e.grade_from !== e.grade_to ? `${esc(e.grade_from)} to <strong>${esc(e.grade_to)}</strong>` : esc(e.grade_to),
    e.fixed_before ? nf(cur).format(e.fixed_before) : "–", nf(cur).format(e.fixed_after), e.pct == null ? "–" : `+${Number(e.pct).toFixed(1)}%`, { cls: "wrap", html: esc(e.note) }]), 3);
  const history = `<section class="block"><h2>Pay history</h2><p class="sub">Fixed pay after every revision, promotion and correction since joining.</p>
      <dl class="figures">${histFacts.map(([t, v]) => `<div><dt>${t}</dt><dd>${v}</dd></div>`).join("")}</dl>${historyChart(p)}<h3 class="note">Every change</h3>${countBar({ noun: "pay event", total: p.events.length, filterable: false,
        notes: [`${andList(Object.entries(p.events.reduce((m, e) => ({ ...m, [e.event]: (m[e.event] || 0) + 1 }), {})).map(([k, n]) => `${fmt(n)} ${k.toLowerCase()}${n === 1 ? "" : "s"}`))}.`] })}${timeline}</section>`;
  let cycle = "";
  if (p.cycle) {
    const pr = p.cycle.proposal;
    const total = pr ? (pr.merit_pct || 0) + (pr.correction_pct || 0) + (pr.promotion ? pr.promotion_pct || 0 : 0) : null;
    cycle = `<section class="block"><h2>${esc(p.cycle.name)}</h2><p class="sub">${p.cycle.eligible ? `Eligible. Guideline ${pct(p.cycle.guideline)} for this rating and compa-ratio. Budget ${statusBadge(p.cycle.pool_status || "not_started")}` : "Not eligible: joined after the cycle cut-off."}</p>
      ${pr ? `<dl class="kv"><dt>Proposed merit</dt><dd>${pct(pr.merit_pct)}</dd><dt>Promotion</dt><dd>${pr.promotion ? `Yes, +${pct(pr.promotion_pct)}` : "No"}</dd><dt>Correction</dt><dd>${pct(pr.correction_pct)}</dd>
      <dt class="total">Total increase</dt><dd class="total">${pct(total)}, new fixed pay ${money(p.fixed * (1 + total / 100), cur)}</dd></dl>${pr.comment ? `<p class="note">${esc(pr.comment)}</p>` : ""}` : p.cycle.eligible ? empty("No increase proposed yet.") : ""}</section>`;
  }
  const awards = p.awards?.length ? `<section class="block"><h2>Bonuses and long-term incentives</h2><p class="sub">Payouts and grants from applied cycles, in ${esc(cur)}.</p>
      ${table(["Cycle", "Type", "Date", "Target", "% of target", "Amount", "Vesting"], p.awards.map((a) => [esc(a.cycle), esc(a.kind_label), dateText(a.effective_date), money(a.target, a.currency), pct(a.pct, 0), `<strong>${money(a.amount, a.currency)}</strong>`,
        a.vesting.length ? a.vesting.map((v) => `${compact(v.amount, a.currency)} on ${dateText(v.date)}`).join("<br>") : `<span class="muted">Paid</span>`]), 3)}</section>` : "";
  const reqLabel = { pending: "Waiting", approved: "Approved", rejected: "Rejected" };
  const requests = p.requests?.length || p.can_request ? `<section class="block"><div class="toolbar"><h2>Off-cycle requests</h2>${p.can_request && !p.requests.some((r) => r.status === "pending") ? `<a class="btn primary" href="#/requests/new/${encodeURIComponent(p.emp_id)}">Raise a request</a>` : ""}</div>
      ${p.requests.length ? table(["Raised", "Type", "Increase", "Effective", "Status", "Reason"], p.requests.map((r) => [esc((r.requested_at || "").slice(0, 10)), esc(r.type) + (r.new_grade ? ` to ${esc(r.new_grade)}` : ""), pct(r.pct, 1), dateText(r.effective_date),
        `${esc(reqLabel[r.status])}${r.decision_note ? `<br><span class="muted">${esc(r.decision_note)}</span>` : ""}`, { cls: "wrap", html: esc(r.reason) }]), 2) : empty("No requests for this person.")}</section>` : "";
  return `<p><a href="#/employees">Back to employees</a></p><dl class="facts-row">${facts.map(([t, v]) => `<div><dt>${t}</dt><dd>${v}</dd></div>`).join("")}</dl>
    ${flags}<div class="grid2">${pay}${range}</div><br>${standing}${history}${cycle}${awards}${requests}`;
}

function workingText(c) {
  const b = c.basis || {};
  return [...(b.inputs || []).map((i) => `${i.label}: ${i.value}`), b.rule ? `Rule: ${b.rule}` : "", b.cost ? `Cost: ${b.cost}` : ""].filter(Boolean).join("\n");
}

function working(c, head) {
  const b = c.basis;
  if (!b || !(b.inputs || []).length) return `<div>${head}</div>`;
  return `<details class="why" title="${esc(workingText(c))}"><summary>${head}<span class="howlink">How this was worked out</span></summary>
    <div class="workings"><dl>${b.inputs.map((i) => `<dt>${esc(i.label)}</dt><dd>${esc(String(i.value))}</dd>`).join("")}
    ${b.rule ? `<dt class="sep">Rule</dt><dd class="sep">${esc(b.rule)}</dd>` : ""}${b.cost ? `<dt>Cost to fix</dt><dd>${esc(b.cost)}</dd>` : ""}</dl></div></details>`;
}

async function cases() {
  const c = state.cases;
  const data = await api(`/api/cases?${query({ category: c.category, type: c.type, severity: c.severity, page: c.page, sort: c.sort, desc: c.desc ? "true" : "" })}`);
  const s = data.summary, cur = esc(state.currency);
  const cats = ["Compliance", "Range", "Parity", "Performance", "Progression"];
  const figures = [["People with a case", fmt(s.people)], ["Cases", fmt(s.types.reduce((t, x) => t + x.count, 0))],
    ["High severity", fmt(s.types.reduce((t, x) => t + x.high, 0))], [`Estimated cost to fix, ${cur} a year`, compact(s.cost, state.currency)]];
  const types = table(["Case type", "Category", "Cases", "High", `Cost to fix, ${cur}`], s.types.filter((t) => !c.category || t.category === c.category).map((t) => [
    `<button type="button" class="btn ghost small" data-ctype="${esc(t.type)}" aria-pressed="${c.type === t.type}">${c.type === t.type ? "✓ " : ""}${esc(t.type)}</button>`,
    esc(t.category), fmt(t.count), t.high ? fmt(t.high) : "–", t.cost ? fmt(t.cost) : '<span class="muted">Review</span>']), 2);
  const pages = Math.max(1, Math.ceil(data.total / data.per_page));
  const ch = (key, text) => sortHead("csort", c.sort, c.desc, key, text);
  const list = data.rows.length ? table([ch("severity", "Severity"), ch("name", "Employee"), ch("country", "Country"), ch("function", "Function"), ch("grade", "Grade"),
    ch("type", "Case"), ch("detail", "Detail"), ch("cost", "Cost to fix")], data.rows.map((r) => [
    sevBadge(r.severity), empLink(r.emp_id, r.name), esc(r.country), esc(r.function), esc(r.grade), esc(r.type), { cls: "wrap detailcell", html: working(r, esc(r.detail)) },
    r.cost ? money(r.cost, r.currency) : "–"]), 7, "caselist") : empty("No cases match these filters.");
  return `<dl class="figures">${figures.map(([t, v]) => `<div><dt>${t}</dt><dd>${v}</dd></div>`).join("")}</dl>
    <section class="block"><div class="toolbar"><div class="seg" role="group" aria-label="Category">${[["", "All"], ...cats.map((k) => [k, k])].map(([k, t]) =>
      `<button type="button" data-ccat="${k}" class="${c.category === k ? "on" : ""}" aria-pressed="${c.category === k}">${t}${k ? ` <span class="muted">${s.by_category[k] || 0}</span>` : ""}</button>`).join("")}</div>
      <div class="seg" role="group" aria-label="Severity">${[["", "Any severity"], ["high", "High"], ["medium", "Medium"], ["low", "Low"]].map(([k, t]) =>
      `<button type="button" data-csev="${k}" class="${c.severity === k ? "on" : ""}" aria-pressed="${c.severity === k}">${t}</button>`).join("")}</div></div>
      <h2>Case types</h2><p class="sub">Cost to fix is the yearly amount to bring each person to the threshold that clears the case. Pick a type to list only those cases.</p>${types}</section>
    <section class="block"><div class="toolbar"><h2>${c.type ? esc(c.type) : "All cases"} <span class="muted">${fmt(data.total)}</span></h2>
      <div class="row">${c.type ? `<button type="button" class="btn" data-ctype="">Show all types</button>` : ""}<a class="btn" href="/api/cases.csv?${esc(query({ category: c.category, type: c.type, severity: c.severity }))}">Download cases</a></div></div>
      ${countBar({ noun: "case", total: data.total, all: data.all, page: data.page, perPage: data.per_page, clear: "cases",
        filters: [...(c.category ? [`Category: ${c.category}`] : []), ...(c.type ? [`Type: ${c.type}`] : []), ...(c.severity ? [`Severity: ${c.severity[0].toUpperCase()}${c.severity.slice(1)}`] : []), ...globalFilters()] })}
      ${list}<div class="pager"><button type="button" class="btn" data-cpage="-1" ${data.page <= 1 ? "disabled" : ""}>Previous</button><span class="muted">Page ${data.page} of ${pages}</span><button type="button" class="btn" data-cpage="1" ${data.page >= pages ? "disabled" : ""}>Next</button></div></section>`;
}

function histogram(bins) {
  const W = 500, H = 210, L = 34, R = 492, T = 14, B = 176, max = Math.max(...bins.map((b) => b.count), 1);
  const bw = (R - L) / bins.length;
  let s = "";
  for (let i = 0; i <= 3; i++) { const v = Math.round((max * i) / 3); const yy = B - ((B - T) * i) / 3; s += `<line x1="${L}" x2="${R}" y1="${yy}" y2="${yy}" stroke="#E7EBF0"/><text x="${L - 6}" y="${yy + 4}" text-anchor="end">${v}</text>`; }
  bins.forEach((b, i) => {
    const h = ((B - T) * b.count) / max, x0 = L + i * bw;
    s += `<rect x="${(x0 + 1).toFixed(1)}" y="${(B - h).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="#2D3FBF" data-tip="${esc(b.label)}: ${b.count} people"/>`;
    if (b.from != null && Math.abs((b.from * 100) % 20) < 0.01) s += `<text x="${x0}" y="${B + 16}" text-anchor="middle">${b.from.toFixed(1)}</text>`;
  });
  const one = bins.findIndex((b) => b.from === 1);
  if (one > 0) s += `<line x1="${L + one * bw}" x2="${L + one * bw}" y1="${T}" y2="${B}" stroke="#16202E" stroke-dasharray="4 3"/><text class="strong" x="${L + one * bw + 4}" y="${T}">Midpoint</text>`;
  s += `<text x="${(L + R) / 2}" y="${H - 2}" text-anchor="middle">Compa-ratio</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Distribution of compa-ratios">${s}</svg>`;
}

async function insights() {
  const d = await api(`/api/insights?${query()}`);
  const h = d.headline;
  const figures = [["Average compa-ratio", ratio(h.compa_avg)], ["Median compa-ratio", ratio(h.compa_median)], ["Below 0.90", pct(h.below_090)],
    ["Above 1.10", pct(h.above_110)], ["Promoted in last 3 years", pct(h.promoted_3y)], ["No increase for 2+ years", fmt(h.no_raise_24m)]];
  const maxCompa = Math.max(...d.by_rating.map((r) => r.compa)), maxInc = Math.max(...d.by_rating.map((r) => r.last_revision || 0));
  const rating = table(["Rating", "People", "Average compa-ratio", "Last annual increase", "Promoted in 3 years"], d.by_rating.map((r) => [
    r.rating, fmt(r.n), `<span class="minicell">${miniBar(r.compa, maxCompa * 1.1)}${ratio(r.compa)}</span>`, `<span class="minicell">${miniBar(r.last_revision, maxInc * 1.1, "#257DE0")}${pct(r.last_revision)}</span>`, pct(r.promoted_3y)]), 1);
  const pen = d.penetration;
  const penTable = table(["Country", ...pen.labels], pen.rows.map((r) => [esc(r.country), ...r.counts.map((n, i) => {
    const share = n / (r.n || 1), step = Math.min(4, Math.floor(share * 8));
    return { cls: `cell h${step}`, html: `${Math.round(share * 100)}%` };
  })]), 99, "heat");
  const sinceMax = Math.max(...d.since_increase.map((s) => s.count), 1);
  const since = table(["Since last increase", "People", ""], d.since_increase.map((s) => [esc(s.label), fmt(s.count), miniBar(s.count, sinceMax, s.label.startsWith("24") || s.label.startsWith("36") ? "#D29B2B" : "#2D3FBF")]), 1);
  const steps = table(["Country", ...["G1", "G2", "G3", "G4", "G5", "G6"]], d.grade_steps.map((r) => [esc(r.country), ...r.grades.map((g) =>
    g.median ? `${compact(g.median, r.currency)}${g.step != null ? ` <span class="muted">+${g.step}%</span>` : ""}` : "–")]), 1);
  const mixMax = Math.max(...d.pay_mix.map((m) => m.variable_share), 1);
  const mix = table(["Grade", "People", "Variable share of total pay"], d.pay_mix.map((m) => [esc(m.grade), fmt(m.n), `<span class="minicell">${miniBar(m.variable_share, mixMax * 1.1)}${pct(m.variable_share)}</span>`]), 1);
  const tenure = table(["Tenure", "People", "Average compa-ratio"], d.tenure_compa.map((t) => [esc(t.band), fmt(t.n), `<span class="minicell">${miniBar(t.compa, 1.3)}${ratio(t.compa)}</span>`]), 1);
  const tr = d.increase_trend, all = tr.countries.flatMap((c) => c.values).filter((v) => v != null), tmax = Math.max(...all, 1);
  const trend = table(["Country", ...tr.years.map(String)], tr.countries.map((c) => [esc(c.country), ...c.values.map((v) =>
    v == null ? { cls: "cell", html: "–" } : { cls: `cell h${Math.min(4, Math.floor((v / tmax) * 4.99))}`, html: pct(v) })]), 99, "heat");
  return `<dl class="figures">${figures.map(([t, v]) => `<div><dt>${t}</dt><dd>${v}</dd></div>`).join("")}</dl>
    <div class="grid2"><section class="block"><h2>Compa-ratio spread</h2><p class="sub">Fixed pay against range midpoint, for everyone in view.</p>${histogram(d.compa_hist)}</section>
      <section class="block"><h2>Pay against performance</h2><p class="sub">Higher ratings should mean higher compa-ratios, bigger increases and more promotions.</p>${rating}</section></div><br>
    <div class="grid2"><section class="block"><h2>Position in range by country</h2><p class="sub">Share of people in each quarter of their pay range.</p>${penTable}</section>
      <section class="block"><h2>Time since last increase</h2><p class="sub">People with at least a year of tenure.</p>${since}</section></div><br>
    <section class="block"><h2>Grade differentials</h2><p class="sub">Median fixed pay by grade in local currency, and the step up from the grade below. Uneven steps point to compression or overlap.</p>${steps}</section>
    <div class="grid2"><section class="block"><h2>Pay mix by grade</h2><p class="sub">Average variable pay at target as a share of total pay.</p>${mix}</section>
      <section class="block"><h2>Compa-ratio by tenure</h2><p class="sub">Long-serving people should sit further into their range.</p>${tenure}</section></div><br>
    <section class="block"><h2>Annual increase history</h2><p class="sub">Average annual revision by country and year, including people who got nothing.</p>${trend}</section>`;
}

function gapChart(data) {
  const cs = data.countries;
  const values = cs.flatMap((c) => (c.adjusted ? [c.adjusted.low, c.adjusted.high] : []));
  if (!values.length) return empty("Not enough women and men in view to estimate a like-for-like gap.");
  const lo = Math.min(-5, Math.floor(Math.min(...values) / 5) * 5), hi = Math.max(10, Math.ceil(Math.max(...values) / 5) * 5);
  const L = 150, R = 760, W = 880, row = 32, top = 34, H = top + cs.length * row + 30;
  const x = (v) => L + ((v - lo) / (hi - lo)) * (R - L);
  let svg = "";
  for (let t = lo; t <= hi; t += 5) svg += `<line x1="${x(t)}" x2="${x(t)}" y1="${top - 8}" y2="${H - 26}" stroke="${t === 0 ? "#526072" : "#E7EBF0"}"/><text class="axis" x="${x(t)}" y="${H - 8}" text-anchor="middle">${t}%</text>`;
  const th = data.threshold;
  svg += `<line x1="${x(th)}" x2="${x(th)}" y1="${top - 8}" y2="${H - 26}" stroke="#16202E" stroke-width="1.5" stroke-dasharray="4 4"/><text class="axis" x="${x(th) + 6}" y="${top - 14}">EU review trigger, ${th}%</text>`;
  svg += `<text class="axis" x="${x(0) - 6}" y="${top - 14}" text-anchor="end">Women paid more</text>`;
  cs.forEach((c, i) => {
    const y = top + i * row + row / 2;
    svg += `<text x="0" y="${y + 4}">${esc(c.country)}</text>`;
    if (!c.adjusted) { svg += `<text class="axis" x="${L}" y="${y + 4}">Sample too small</text>`; return; }
    const a = c.adjusted, tip = `${c.country}: ${a.gap}% like-for-like gap (95% range ${a.low}% to ${a.high}%)${a.significant ? "" : ", not statistically significant"}`;
    svg += `<rect x="${L}" y="${y - row / 2}" width="${R - L}" height="${row}" fill="transparent" data-tip="${esc(tip)}"/>`;
    svg += `<line x1="${x(a.low)}" x2="${x(a.high)}" y1="${y}" y2="${y}" stroke="#2D3FBF" stroke-width="2" data-tip="${esc(tip)}"/>`;
    svg += `<circle cx="${x(a.gap)}" cy="${y}" r="6" fill="${c.eu ? "#2D3FBF" : "#FFFFFF"}" stroke="#2D3FBF" stroke-width="2" data-tip="${esc(tip)}"/>`;
    svg += `<text x="${W}" y="${y + 4}" text-anchor="end">${a.gap}%${a.significant ? "" : " (n.s.)"}</text>`;
  });
  return `<svg class="gapchart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Like-for-like gender pay gap by country">${svg}</svg>`;
}

function dumbbell(w, m) {
  const lo = 0.8, hi = 1.25, x = (v) => 4 + ((Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo)) * 102;
  return `<svg width="110" height="16" viewBox="0 0 110 16" aria-hidden="true"><line x1="${x(1)}" x2="${x(1)}" y1="0" y2="16" stroke="#D6DCE4"/><line x1="${x(w)}" x2="${x(m)}" y1="8" y2="8" stroke="#A9B2BE" stroke-width="2"/>
    <circle cx="${x(w)}" cy="8" r="5" fill="${GENDER_COLOR.Female}"/><circle cx="${x(m)}" cy="8" r="5" fill="${GENDER_COLOR.Male}"/></svg>`;
}

async function equity() {
  const data = await api(`/api/equity?${query({ dimension: state.dimension })}`);
  const x = data.extra;
  const p100 = (v) => (v == null ? "–" : `${v}%`);
  const eu = (c) => (c.eu ? (c.reporting_required ? "Applies. Reporting required" : "Applies. Under 100 people") : '<span class="muted">Not in the EU</span>');
  const summary = table(["Country", "People", "Women", "Mean gap", "Median gap", "Like-for-like gap", "EU directive"],
    data.countries.map((c) => [esc(c.country), fmt(c.headcount), fmt(c.genders.Female || 0), p100(c.raw?.mean_gap), p100(c.raw?.median_gap),
      c.adjusted ? `${p100(c.adjusted.gap)}${c.adjusted.significant ? "" : ' <span class="muted">not significant</span>'}` : '<span class="muted">Sample too small</span>', eu(c)]), 1);
  const promo = x.promotion;
  const figures = [["Women promoted in 3 years", promo.Female ? pct(promo.Female.rate) : "–"], ["Men promoted in 3 years", promo.Male ? pct(promo.Male.rate) : "–"],
    ["Largest compa-ratio gap by grade", x.compa_by_grade.length ? ratio(Math.max(...x.compa_by_grade.map((g) => g.gap))) : "–"],
    ["Largest increase gap at the same rating", x.increase_by_rating.length ? `${Math.max(...x.increase_by_rating.map((r) => r.gap)).toFixed(2)} pts` : "–"]];
  const byGrade = table(["Grade", "Women", "Men", "Women", "Men", "Gap", ""], x.compa_by_grade.map((g) => [
    esc(g.grade), g.women, g.men, ratio(g.women_compa), ratio(g.men_compa), `<span class="${g.gap >= 0.05 ? "error" : ""}">${g.gap > 0 ? "+" : ""}${g.gap.toFixed(3)}</span>`, dumbbell(g.women_compa, g.men_compa)]), 1);
  const inc = table(["Rating", "Women", "Men", "Women's last increase", "Men's last increase", "Gap"], x.increase_by_rating.map((r) => [
    r.rating, r.women, r.men, pct(r.women_pct, 2), pct(r.men_pct, 2), `<span class="${r.gap >= 0.5 ? "error" : ""}">${r.gap > 0 ? "+" : ""}${r.gap.toFixed(2)} pts</span>`]), 1);
  const dims = ["nationality", "age_band", "tenure_band", "location", "function", "bu", "region"];
  const maxDev = Math.max(...x.groups.map((g) => Math.abs(g.vs_all)), 0.01);
  const groups = table([esc(label(x.dimension)), "People", "Average compa-ratio", "Median", "Against everyone"], x.groups.map((g) => [
    esc(g.group), fmt(g.n), ratio(g.compa), ratio(g.median),
    `<span class="minicell">${miniBar(Math.abs(g.vs_all), maxDev, g.vs_all < 0 ? "#F47230" : "#257DE0")}${g.vs_all > 0 ? "+" : ""}${g.vs_all.toFixed(3)}</span>`]), 1);
  const cohorts = data.countries.filter((c) => c.cohorts.some((k) => k.over_threshold)).map((c) => {
    const flagged = c.cohorts.filter((k) => k.over_threshold);
    return `<section class="block"><h2>${esc(c.country)}</h2><p class="sub">${flagged.length} of ${c.cohorts.length} grade and function groups have a mean gap of ${data.threshold}% or more in either direction${c.eu ? ", which the EU directive asks you to explain or fix" : ""}.</p>
      ${table(["Grade", "Function", "Women", "Men", "Mean gap", "Median gap"], flagged.slice(0, 8).map((k) => [esc(k.grade), esc(k.function), k.women, k.men, p100(k.mean_gap), p100(k.median_gap)]), 2)}</section>`;
  }).join("");
  return `<dl class="figures">${figures.map(([t, v]) => `<div><dt>${t}</dt><dd>${v}</dd></div>`).join("")}</dl>
    <section class="block"><h2>Like-for-like gender pay gap</h2><p class="sub">The gap between women and men doing similar work, after allowing for grade, function, location, tenure and rating. Positive means women are paid less. The line shows the 95% range.</p>
      <ul class="legend"><li><svg width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="6" fill="#2D3FBF"/></svg>EU country</li><li><svg width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="5" fill="#fff" stroke="#2D3FBF" stroke-width="2"/></svg>Outside the EU</li></ul>
      ${gapChart(data)}<p class="note">${esc(data.eu_note)} <a href="${esc(data.eu_source)}" target="_blank" rel="noopener noreferrer">Source</a></p></section>
    <div class="grid2"><section class="block"><h2>Compa-ratio by gender and grade</h2><p class="sub">Compa-ratio removes grade and currency, so women and men can be compared directly. Gaps of 0.05 or more are marked.</p>
      <ul class="legend"><li><span class="dot s2"></span>Women</li><li><span class="dot s1"></span>Men</li><li>Grey line: midpoint</li></ul>${byGrade}</section>
      <section class="block"><h2>Last increase by rating and gender</h2><p class="sub">Same rating, same budget logic. A gap of half a point or more is marked.</p>${inc}</section></div><br>
    <section class="block"><div class="toolbar"><div><h2>Compa-ratio by group</h2><p class="sub">Average compa-ratio for each group against everyone in view. Groups under 5 people are left out.</p></div>
      <label class="row">Compare by <select id="dimension">${dims.map((d) => `<option value="${d}" ${state.dimension === d ? "selected" : ""}>${esc(label(d))}</option>`).join("")}</select></label></div>${groups}</section>
    <section class="block"><h2>Gaps on fixed pay</h2><p class="sub">Mean and median gaps compare all women with all men in a country, so they include differences in grade and role.</p>${summary}</section>${cohorts}`;
}

function rangeMark(r, max) {
  const x = (v) => ((300 * v) / (max || 1)).toFixed(1);
  const tip = `${r.keys.join(", ")}: min ${fmt(r.min)}, middle half ${fmt(r.p25)} to ${fmt(r.p75)}, median ${fmt(r.median)}, max ${fmt(r.max)}`;
  return `<svg class="range" viewBox="0 0 300 18" preserveAspectRatio="none" role="img" aria-label="${esc(tip)}">
    <rect x="0" y="0" width="300" height="18" fill="transparent" data-tip="${esc(tip)}"/>
    <rect x="${x(r.min)}" y="8.5" width="${Math.max(0.5, x(r.max) - x(r.min))}" height="1" fill="#526072" data-tip="${esc(tip)}"/>
    <rect x="${x(r.p25)}" y="3" width="${Math.max(1, x(r.p75) - x(r.p25))}" height="12" fill="#2D3FBF" data-tip="${esc(tip)}"/>
    <rect x="${(x(r.median) - 1).toFixed(1)}" y="1" width="2" height="16" fill="#16202E" data-tip="${esc(tip)}"/></svg>`;
}

async function explorer() {
  const groups = [state.group_by, state.then_by].filter((g, i, a) => g && a.indexOf(g) === i);
  const data = await api(`/api/explore?${query({ group_by: groups.join(","), metric: state.metric })}`);
  const max = Math.max(...data.rows.filter((r) => !r.suppressed).map((r) => r.max));
  const rows = data.rows.map((r) => [...r.keys.map(esc), fmt(r.headcount), ...(r.suppressed
    ? ['<span class="muted">Hidden</span>', "", "", "", "", { cls: "range-cell", html: "" }]
    : [fmt(r.min), fmt(r.median), fmt(r.max), r.compa ?? "–", `${r.female_pct}%`, { cls: "range-cell", html: rangeMark(r, max) }])]);
  const metric = { fixed: "Fixed pay", total: "Total pay", base: "Basic pay", variable: "Variable pay" }[state.metric];
  const hidden = data.rows.filter((r) => r.suppressed);
  const bar = countBar({ noun: "person", nouns: "people", total: data.people, all: data.all, groups: data.rows.length, clear: "global", filters: globalFilters(),
    notes: [`Grouped by ${andList(groups.map((g) => label(g).toLowerCase()))}.`, ...(hidden.length ? [`${plural(hidden.length, "group")} with ${plural(hidden.reduce((s, r) => s + r.headcount, 0), "person", "people")} ${hidden.length === 1 ? "is" : "are"} hidden because ${hidden.length === 1 ? "it is" : "they are"} under ${data.min_group} people.`] : [])] });
  return `<section class="block"><h2>${metric} a year, in ${esc(state.currency)}</h2>${bar}
    <p class="sub">${state.metric === "fixed" || state.metric === "total" ? `Compa-ratio is ${metric.toLowerCase()} divided by each person's range midpoint, then averaged.` : "Compa-ratio needs fixed or total pay, so it is blank for this measure."} In the spread column, the thin line runs from lowest to highest pay, the blue bar covers the middle half and the dark tick is the median.</p>
    ${table([...groups.map((g) => esc(label(g))), "People", "Lowest", "Median", "Highest", "Compa-ratio", "Women", "Spread"], rows, groups.length)}
    <p class="note">Exchange rates are illustrative. ${role() === "admin" ? "" : `Groups under ${data.min_group} people are hidden to protect individual pay.`}</p></section>`;
}

function budgetBar(spent, amount) {
  const used = amount ? spent / amount : 0, w = Math.min(1, used) * 1000;
  return `<svg class="budgetbar" viewBox="0 0 1000 12" preserveAspectRatio="none" role="img" aria-label="${Math.round(used * 100)}% of budget used">
    <rect width="1000" height="12" rx="3" fill="#E7EBF0"/><rect width="${w.toFixed(0)}" height="12" rx="3" fill="${used > 1.0001 ? "#C23A2F" : "#2D3FBF"}"/></svg>`;
}

async function pickCycle() {
  const list = await api("/api/cycles");
  if (!list.length) return { list, cycleId: null };
  if (!list.some((c) => c.id === state.cycleId)) state.cycleId = (list.find((c) => c.status === "open") || list[0]).id;
  return { list, cycleId: state.cycleId };
}

const cycleSelect = (list) => `<label class="row">Cycle <select id="cycle-pick">${list.map((c) => `<option value="${c.id}" ${c.id === state.cycleId ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label>`;

function matrixTable(m, budgetPct, editable) {
  return table(["Rating", ...m.labels.map(esc)], ["5", "4", "3", "2", "1"].map((r) => [
    `<strong>${r}</strong>`, ...m.rows[r].map((v, i) => editable
      ? `<input type="number" step="0.05" min="0" max="5" data-mx="${r}:${i}" value="${v}" aria-label="Rating ${r}, ${esc(m.labels[i])}">`
      : budgetPct != null ? pct(v * budgetPct) : `${v}x`)]), 1, "matrix");
}

const BUDGET_WORD = { salary_review: "% of eligible fixed payroll", bonus: "% of target bonus", lti: "% of target grant" };
const BUDGET_MAX = { salary_review: 30, bonus: 200, lti: 200 };

async function merit() {
  const { list, cycleId } = await pickCycle();
  if (role() !== "admin") return meritHead(list, cycleId);
  const summary = await api(`/api/cycles/summary?${query()}`);
  const cur = esc(state.currency);
  const overview = summary.cycles.length ? table(["Cycle", "Type", "Stage", "Effective", `Budget, ${cur}`, `Spent, ${cur}`, "Used", "People", ""],
    summary.cycles.map((c) => [
      `<button type="button" class="btn ghost small" data-cycle="${c.id}" aria-pressed="${c.id === state.cycleId}">${c.id === state.cycleId ? "✓ " : ""}${esc(c.name)}</button>`,
      kindBadge(c.kind), esc(c.stage), dateText(c.effective_date), compact(c.budget, state.currency), compact(c.spent, state.currency),
      { cls: "range-cell", html: `<div class="minicell">${budgetBar(c.spent, c.budget)}<span>${c.used_pct}%</span></div>` },
      fmt(c.people_raised),
      `<button type="button" class="btn small danger" data-delcycle="${c.id}" data-name="${esc(c.name)}" data-status="${c.status}">Delete</button>`]), 4)
    : empty("No cycles yet. Start one to set a budget and send it to function heads.");
  const byKind = Object.entries(summary.cycles.reduce((m, c) => ({ ...m, [KIND_LABEL[c.kind].toLowerCase()]: (m[KIND_LABEL[c.kind].toLowerCase()] || 0) + 1 }), {}));
  const cyclesBar = summary.cycles.length ? countBar({ noun: "cycle", total: summary.cycles.length, filterable: false,
    notes: [`${andList(byKind.map(([k, n]) => `${fmt(n)} ${k}`))}. ${fmt(summary.cycles.filter((c) => c.status !== "applied").length)} still in progress.`] }) : "";
  const all = `<section class="block"><div class="toolbar"><div><h2>All cycles</h2><p class="sub">Salary reviews, bonuses and long-term incentives. For applied cycles, spent is what was actually paid. Pick a cycle to manage it.</p></div>
      ${state.newCycle ? "" : `<button type="button" class="btn primary" id="nc-toggle">Start a new cycle</button>`}</div>${cyclesBar}${overview}</section>${state.newCycle ? newCycleForm() : ""}`;
  if (!cycleId || state.newCycle) return all;
  const d = await api(`/api/cycles/${cycleId}?${query()}`);
  const c = d.cycle, kind = c.kind, award = kind !== "salary_review";
  $("#subtitle").textContent = "Run salary reviews, bonuses and long-term incentives: set budgets, collect proposals, approve them and apply, while staying compliant.";
  const actions = { draft: `<button type="button" class="btn primary" data-cstatus="open">Open for function heads</button>`,
    open: `<button type="button" class="btn" data-cstatus="closed">Close cycle</button>`,
    closed: `<button type="button" class="btn" data-cstatus="open">Reopen</button><button type="button" class="btn danger" id="apply-cycle">Apply approved ${kind === "salary_review" ? "increases" : kind === "bonus" ? "payouts" : "grants"}</button>`, applied: "" }[c.status];
  const t = d.totals, locked = c.status === "applied";
  const figures = locked && d.applied
    ? [[`Paid, ${cur}`, compact(d.applied.spent, state.currency)], ["People", fmt(d.applied.people)], ...(kind === "salary_review" ? [["Promotions", fmt(d.applied.promotions)], [`Statutory top-ups, ${cur}`, compact(d.applied.statutory, state.currency)]] : [])]
    : [[`Total budget, ${cur}`, compact(t.amount, state.currency)], [`Proposed, ${cur}`, `${compact(t.spent, state.currency)} <small>${t.amount ? Math.round((100 * t.spent) / t.amount) : 0}%</small>`],
      ["Budgets submitted", `${t.by_status.submitted} <small>of ${t.pools}</small>`], ["Approved", `${t.by_status.approved} <small>of ${t.pools}</small>`],
      t.overdue ? ["Past deadline", `<span class="error">${t.overdue}</span>`] : ["Promotions proposed", award ? "–" : fmt(d.promotions)]];
  const funcs = [...new Set(d.pools.map((p) => p.function))];
  if (!funcs.includes(state.poolFunction)) state.poolFunction = (d.pools.find((p) => p.status === "submitted") || d.pools[0] || {}).function || "";
  const pools = d.pools.filter((p) => p.function === state.poolFunction);
  const fnRows = funcs.map((f) => {
    const ps = d.pools.filter((p) => p.function === f), amt = ps.reduce((s, p) => s + p.amount_reporting, 0), sp = ps.reduce((s, p) => s + p.spent_reporting, 0);
    const counts = ["submitted", "approved", "draft", "returned", "not_started"].map((s) => [s, ps.filter((p) => p.status === s).length]).filter(([, n]) => n);
    const late = ps.filter((p) => p.overdue).length;
    return [`<button type="button" class="btn ghost small" data-fn="${esc(f)}" aria-pressed="${f === state.poolFunction}">${f === state.poolFunction ? "✓ " : ""}${esc(f)}</button>`,
      esc([...new Set(ps.map((p) => p.owner || "Unassigned"))].join(", ")), ps.length, fmt(amt), fmt(sp),
      { cls: "range-cell", html: `<div class="minicell">${budgetBar(sp, amt)}<span>${amt ? ((100 * sp) / amt).toFixed(1) : 0}%</span></div>` },
      `<span class="row">${counts.map(([s, n]) => `${statusBadge(s)}<span class="muted">${n}</span>`).join(" ")}${late ? ` <span class="error">${late} late</span>` : ""}</span>`];
  });
  const letterLink = (p) => (locked || p.status === "approved") ? `<a href="/api/letters/${c.id}?country=${encodeURIComponent(p.country)}&function=${encodeURIComponent(p.function)}" target="_blank" rel="noopener">Letters</a>` : "";
  const poolRows = pools.map((p) => [
    `<a href="#/worksheet/${c.id}/${encodeURIComponent(p.country)}/${encodeURIComponent(p.function)}">${esc(p.country)}</a>`,
    locked ? esc(p.owner || "–") : `<select data-owner="${esc(p.country)}|${esc(p.function)}" aria-label="Owner"><option value="">Unassigned</option>${d.heads.map((h) => `<option ${h === p.owner ? "selected" : ""}>${esc(h)}</option>`).join("")}</select>`,
    `${fmt(p.filled)} <span class="muted">of ${fmt(p.headcount)}</span>`,
    locked ? `${+p.budget_pct.toFixed(2)}%` : `<input type="number" step="0.01" min="0" max="${BUDGET_MAX[kind]}" data-bpct="${esc(p.country)}|${esc(p.function)}" value="${+p.budget_pct.toFixed(2)}" aria-label="Budget percent">`,
    money(p.amount, p.currency), money(p.spent, p.currency), { cls: "range-cell", html: `<div class="minicell">${budgetBar(p.spent, p.amount)}<span class="${p.used_pct > 100 ? "error" : ""}">${p.used_pct}%</span></div>` },
    ...(kind === "salary_review" && !locked ? [p.statutory?.people ? `<span class="row"><span class="sw ${d.statutory?.state === "approved" ? "ok" : "breach"}" aria-hidden="true">${d.statutory?.state === "approved" ? "✓" : "!"}</span>${p.statutory.people}</span>` : "–"] : []),
    `${statusBadge(p.status)}${p.overdue ? ` <span class="error">late</span>` : ""}`,
    `<span class="row">${p.status === "submitted" && c.status === "open" ? `<button type="button" class="btn small primary" data-pact="approve" data-pool="${esc(p.country)}|${esc(p.function)}">Approve</button><button type="button" class="btn small" data-pact="return" data-pool="${esc(p.country)}|${esc(p.function)}">Return</button>`
      : p.status === "approved" && c.status === "open" ? `<button type="button" class="btn small" data-pact="return" data-pool="${esc(p.country)}|${esc(p.function)}">Return</button>` : ""}${letterLink(p)}</span>`]);
  const poolHead = ["Country", "Owner", "Filled in", `Budget ${award ? "%" : "%"}`, "Budget", "Proposed", "Used", ...(kind === "salary_review" && !locked ? ["Top-ups"] : []), "Status", ""];
  const checks = d.checks.length ? `<ul class="checks">${d.checks.map((k) => `<li><span class="sw ${k.severity}" aria-hidden="true">!</span><div><strong>${esc(k.check)}</strong><br><span class="muted">${esc(k.detail)}</span>
      ${k.ids ? `<br>${k.ids.slice(0, 6).map((id) => `<a href="#/employee/${encodeURIComponent(id)}">${esc(id)}</a>`).join(", ")}` : ""}</div></li>`).join("")}</ul>` : empty("Nothing to flag in the proposals so far.");
  const incMax = Math.max(...d.by_rating.map((r) => r.avg), 1);
  const unitWord = award ? "Average payout, % of target" : "Average proposed increase";
  const byRating = d.by_rating.length ? table(["Rating", "People", unitWord], d.by_rating.map((r) => [r.rating, fmt(r.n), `<span class="minicell">${miniBar(r.avg, incMax * 1.1)}${pct(r.avg, award ? 0 : 2)}</span>`]), 1) : empty("No proposals yet.");
  const dates = `<div class="form-row stage-dates"><label>Proposals due<input type="date" id="st-propose" value="${esc(c.stages.propose_by || "")}" ${locked ? "disabled" : ""}></label>
      <label>Approvals due<input type="date" id="st-approve" value="${esc(c.stages.approve_by || "")}" ${locked ? "disabled" : ""}></label>${locked ? "" : `<button type="button" class="btn" id="save-stages">Save dates</button>`}</div>`;
  return `${all}
    <section class="block"><div class="toolbar"><div class="row"><h2>${esc(c.name)}</h2>${kindBadge(kind)}${statusBadge(c.status)}</div><div class="row">${actions}</div></div>
      <p class="sub">${kind === "salary_review" ? `Increases take effect ${dateText(c.effective_date)}` : kind === "bonus" ? `Paid on ${dateText(c.effective_date)}` : `Granted on ${dateText(c.effective_date)}`}. Eligible if joined on or before ${dateText(c.eligibility_cutoff)}${kind === "lti" ? ` and in ${esc(Object.keys(c.settings.grades).join(", "))}` : kind === "bonus" ? " and on a bonus plan" : ""}.</p>
      ${stageTrack(c)}${dates}
      <dl class="figures">${figures.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl></section>
    ${kind === "salary_review" && !locked ? complianceSection(d) : ""}
    <section class="block"><h2>Budgets by function</h2><p class="sub">Totals in ${cur}. Pick a function to see its budget in each country, who owns it and whether it is on time.</p>
      ${countBar({ noun: "function", total: fnRows.length, filterable: false, notes: [`Together they hold ${plural(d.pools.length, "country budget")} for ${plural(d.pools.reduce((s, p) => s + p.headcount, 0), "eligible person", "eligible people")}.`] })}
      ${table(["Function", "Owner", "Countries", `Budget, ${cur}`, `Proposed, ${cur}`, "Used", "Status"], fnRows, 3)}</section>
    <section class="block"><div class="toolbar"><div><h2>${esc(state.poolFunction)} budgets by country</h2><p class="sub">Each budget is ${BUDGET_WORD[kind]}, in local currency. Change the percent or the owner, then save. Open a country to see the worksheet.${kind === "salary_review" ? " Top-ups are people who need a statutory top-up, paid from the compliance budget." : ""}</p></div>
      ${locked ? "" : `<button type="button" class="btn primary" id="save-pools">Save budget changes</button>`}</div>
      ${countBar({ noun: "country budget", total: pools.length, filters: [`Function: ${state.poolFunction}`], all: d.pools.length,
        notes: [`${plural(pools.reduce((s, p) => s + p.headcount, 0), "eligible person", "eligible people")}. Pick another function above to switch.`] })}
      ${table(poolHead, poolRows, 2, "pools")}</section>
    <div class="grid2"><section class="block"><h2>Checks before approval</h2><p class="sub">Things the rewards team usually questions. <a href="#/calibration">Open calibration</a> to compare functions side by side.</p>${checks}</section>
      <section class="block"><h2>${award ? "Payout" : "Proposed increase"} by rating</h2><p class="sub">${award ? "Higher ratings should get clearly more of their target." : "Merit, promotion and correction together. Higher ratings should get clearly more."}</p>${byRating}</section></div><br>
    ${cycleSettings(d, locked)}`;
}

function complianceSection(d) {
  const s = d.statutory, cur = esc(state.currency);
  if (!s) return "";
  const stateText = { none: ["ok", "✓", "Nobody needs a top-up"], approved: ["ok", "✓", "Approved"], pending: ["breach", "!", "Waiting for approval"], changed: ["warning", "!", "Changed since approval"] }[s.state];
  const approvedBy = s.approved ? `Approved by ${esc(s.approved.by)} on ${esc(s.approved.at.slice(0, 10))} for ${plural(s.approved.people, "person", "people")}.` : "";
  const byCountry = s.by_country.length ? table(["Country", "People", "Top-up, local", `Top-up, ${cur}`], s.by_country.map((r) => [esc(r.country), fmt(r.people), money(r.topup, r.currency), compact(r.topup_reporting, state.currency)]), 1) : "";
  const people = s.items.length ? `<details class="method"><summary>See all ${plural(s.items.length, "person", "people")}</summary>${table(["Employee", "Country", "Function", "Proposed", "New fixed", "Top-up", "Minimum that binds", "From"],
    s.items.map((i) => [empLink(i.emp_id, i.name), esc(i.country), esc(i.function), i.eligible ? pct(i.pct) : `<span class="muted">Not eligible</span>`, money(i.new_fixed, i.currency), money(i.topup, i.currency),
      esc(i.rule), `${dateText(i.from)}${i.starts_later ? ' <span class="muted">announced</span>' : ""}`]), 3)}</details>` : "";
  const warnings = s.warnings.length ? `<ul class="checks">${s.warnings.map((w) => `<li><span class="sw warning" aria-hidden="true">!</span><div><strong>${esc(w.check)}, ${esc(w.country)}</strong><br><span class="muted">${esc(w.detail)}</span><br>${w.ids.map((id) => `<a href="#/employee/${encodeURIComponent(id)}">${esc(id)}</a>`).join(", ")}</div></li>`).join("")}</ul>` : empty("No warnings.");
  const eq = s.equity.length ? table(["Country", "Women", "Men", "Gap before", "Gap after", "Change", "EU grades at 5% or more"], s.equity.map((r) => [esc(r.country), fmt(r.women), fmt(r.men), pct(r.before), pct(r.after),
    `<span class="${r.change > 0.2 ? "error" : r.change < -0.2 ? "good" : ""}">${r.change > 0 ? "+" : ""}${r.change.toFixed(1)} pts</span>`,
    r.eu ? (r.flagged.length ? r.flagged.map((g) => `${esc(g.grade)} ${pct(g.after)}`).join(", ") : "None") : `<span class="muted">Not EU</span>`]), 1) : empty("Too few women or men to compare.");
  return `<section class="block guard"><div class="toolbar"><div class="row"><h2>Compliance budget</h2><span class="row"><span class="sw ${stateText[0]}" aria-hidden="true">${stateText[1]}</span>${stateText[2]}</span></div>
      ${s.people && s.state !== "approved" ? `<button type="button" class="btn primary" id="approve-compliance">Approve compliance budget</button>` : ""}</div>
    <p class="sub">New pay is checked against every minimum wage in force between ${dateText(s.window[0])} and ${dateText(s.window[1])}, including rates already announced. Anyone who would fall short gets a statutory top-up. Top-ups come from this budget, not from function heads' merit budgets.</p>
    <dl class="figures"><div><dt>People needing a top-up</dt><dd>${fmt(s.people)}</dd></div><div><dt>Compliance budget, ${cur}</dt><dd>${compact(s.total_reporting, state.currency)}</dd></div></dl>
    ${s.people && s.state !== "approved" ? `<p class="note warn">Approving a budget that includes any of these people, and applying the cycle, is blocked until the compliance budget is approved.${s.state === "changed" ? " Proposals changed after the last approval, so approve it again." : ""}</p>` : approvedBy ? `<p class="note">${approvedBy}</p>` : ""}
    ${byCountry}${people}
    <h3 class="gap-top">Warnings</h3><p class="sub">Rules marked as warnings. They are shown, not enforced.</p>${warnings}
    <h3 class="gap-top">Gender pay gap, before and after this cycle</h3><p class="sub">Mean fixed pay gap, women against men. A rising gap means the cycle widens it.</p>${eq}</section>`;
}

function cycleSettings(d, locked) {
  const c = d.cycle, cur = esc(state.currency);
  if (c.kind === "salary_review") {
    const countries = Object.keys(c.country_budgets).sort();
    const budgets = table(["Country", "Budget, % of eligible fixed payroll"], countries.map((k) => [esc(k), locked ? `${c.country_budgets[k]}%` : `<input type="number" step="0.01" min="0" max="30" data-cb="${esc(k)}" value="${c.country_budgets[k]}" aria-label="${esc(k)} budget percent">`]), 1);
    return `<div class="grid2"><section class="block"><h2>Overall and country budgets</h2>
      ${locked ? "" : `<div class="form-row"><label>Overall budget, ${cur}<input type="text" id="total-budget" inputmode="decimal" value="${esc(compact(d.totals.amount, state.currency))}"></label><span class="muted" id="total-hint">= ${cur} ${fmt(d.totals.amount)}</span><button type="button" class="btn" id="rescale">Rescale every budget</button></div>
      <p class="note">Rescaling multiplies every function and country budget by the same factor, so their differences stay.</p><br>`}
      <p class="sub">Saving a country budget resets every function budget in that country.</p>${budgets}${locked ? "" : `<p><button type="button" class="btn" id="save-budgets">Save country budgets</button></p>`}</section>
      <section class="block"><h2>Guideline matrix</h2><p class="sub">Multiples of each country's budget percent, by rating and compa-ratio band.</p>${matrixTable(c.matrix, null, !locked)}
      ${locked ? "" : `<p><button type="button" class="btn" id="save-matrix">Save matrix</button></p>`}</section></div>`;
  }
  const s = c.settings;
  const factors = table(["Rating", "Multiplier"], ["5", "4", "3", "2", "1"].map((r) => [`<strong>${r}</strong>`, locked ? `${s.rating_factors[r]}x` : `<input type="number" step="0.05" min="0" max="3" data-rf="${r}" value="${s.rating_factors[r]}" aria-label="Rating ${r} multiplier">`]), 1, "matrix");
  const specific = c.kind === "bonus"
    ? `<div class="form-row"><label>Company factor<input type="number" step="0.05" min="0" max="2" id="set-factor" value="${s.company_factor}" ${locked ? "disabled" : ""}></label>
       <label>Performance year from<input type="date" id="set-start" value="${esc(s.period_start || "")}" ${locked ? "disabled" : ""}></label><label>to<input type="date" id="set-end" value="${esc(s.period_end || "")}" ${locked ? "disabled" : ""}></label></div>
       <p class="note">Each budget starts at company factor × target bonus. Higher ratings get a bigger share of it through the multipliers, and the guideline is scaled so paying everyone at guideline uses exactly the budget. People who joined during the year get a share of their target for the months they worked. Changing the company factor resets every budget.</p>`
    : `${table(["Grade", "Target grant, % of fixed pay"], Object.entries(s.grades).map(([g, v]) => [esc(g), locked ? `${v}%` : `<input type="number" step="1" min="1" max="200" data-lg="${esc(g)}" value="${v}" aria-label="${esc(g)} target">`]), 1)}
       <div class="form-row"><label>Vesting, years<input type="number" min="1" max="6" step="1" id="set-vest" value="${s.vesting_years}" ${locked ? "disabled" : ""}></label></div>
       <p class="note">Target grant = fixed pay × grade target. Higher ratings get a bigger share of the budget through the multipliers, scaled so granting everyone at guideline uses exactly the budget. Grants vest in equal parts each year after the grant date.</p>`;
  return `<section class="block"><h2>${c.kind === "bonus" ? "Bonus plan" : "Grant plan"}</h2><div class="grid2"><div>${specific}</div><div><h3>Rating multipliers</h3>${factors}</div></div>
    ${locked ? "" : `<p><button type="button" class="btn" id="save-settings">Save plan</button></p>`}</section>`;
}

async function meritHead(list, cycleId) {
  if (!cycleId) return `<section class="block">${empty("No budget has been allocated to you yet. The rewards team will let you know when a cycle opens.")}</section>`;
  const d = await api(`/api/cycles/${cycleId}/pools`);
  const c = d.cycle, award = c.kind !== "salary_review";
  $("#subtitle").textContent = `${c.name}. ${c.kind === "salary_review" ? "Increases take effect" : c.kind === "bonus" ? "Paid on" : "Granted on"} ${dateText(c.effective_date)}.${c.stages.propose_by ? ` Proposals due ${dateText(c.stages.propose_by)}.` : ""}`;
  const cards = d.pools.map((p) => `<a class="pool-card" href="#/worksheet/${cycleId}/${encodeURIComponent(p.country)}/${encodeURIComponent(p.function)}">
      <div class="row"><h3>${esc(p.function)}, ${esc(p.country)}</h3><span class="spacer"></span>${statusBadge(p.status)}</div>
      <p>${p.headcount} eligible people. Budget ${money(p.amount, p.currency)} (${+p.budget_pct.toFixed(2)}${BUDGET_WORD[c.kind]})</p>
      ${budgetBar(p.spent, p.amount)}<p>${money(p.spent, p.currency)} proposed, ${p.used_pct}% used. ${p.filled} of ${p.headcount} filled in.${p.overdue ? ' <span class="error">Past the deadline.</span>' : ""}</p></a>`).join("");
  const guide = award
    ? `<section class="block"><h2>How the guideline works</h2><p class="sub">${c.kind === "bonus" ? "Each person's guideline is a share of their target bonus" : "Each person's guideline is a share of a grant worth their grade's target of fixed pay"}, set by their rating. Paying everyone at guideline uses exactly your budget.</p>
      ${table(["Rating", "Multiplier"], ["5", "4", "3", "2", "1"].map((r) => [`<strong>${r}</strong>`, `${c.settings.rating_factors[r]}x`]), 1, "matrix")}</section>`
    : `<section class="block"><h2>Guideline matrix</h2><p class="sub">Suggested merit increase as a multiple of the country budget, by rating and position in range. Your worksheet shows each person's guideline in percent. Statutory top-ups are added by the rewards team and do not use your budget.</p>${matrixTable(c.matrix, null, false)}</section>`;
  return `<section class="block"><div class="toolbar"><div class="row"><h2>Your budgets</h2>${kindBadge(c.kind)}</div>${list.length > 1 ? cycleSelect(list) : ""}</div>
      ${stageTrack(c)}<p class="sub">One budget per country you cover. Open one to propose ${award ? (c.kind === "bonus" ? "payouts" : "grants") : "increases"}, then submit it for approval.</p>
      ${countBar({ noun: "budget", total: d.pools.length, filterable: false, notes: [`${plural(d.pools.reduce((s, p) => s + p.headcount, 0), "eligible person", "eligible people")}, ${fmt(d.pools.reduce((s, p) => s + p.filled, 0))} filled in so far.`] })}
      <div class="pool-cards">${cards}</div></section>${guide}`;
}

function newCycleForm() {
  const nc = state.nc, kind = nc.kind || "salary_review";
  const modes = [["total", "Total amount"], ["flat", "Same % everywhere"], ["country", "% by country"]];
  const kinds = [["salary_review", "Salary review"], ["bonus", "Bonus"], ["lti", "Long-term incentive"]];
  const effLabel = { salary_review: "Increases take effect", bonus: "Payout date", lti: "Grant date" }[kind];
  return `<section class="block" id="nc"><h2>New cycle</h2>
    <div class="seg" role="group" aria-label="Cycle type">${kinds.map(([k, l]) => `<button type="button" data-nckind="${k}" class="${kind === k ? "on" : ""}" aria-pressed="${kind === k}">${l}</button>`).join("")}</div><br><br>
    <p class="sub">${kind === "salary_review" ? "The budget is a share of eligible fixed payroll. Every function in a country gets that country's percent, and you can fine-tune each function later."
      : kind === "bonus" ? "The budget is a share of everyone's target bonus, from the variable pay in the employee file. 100% funds everyone at target."
      : "Grants go to the grades in the grant plan. The budget is a share of each person's target grant, 100% by default."}</p>
    <div class="form-row"><label>Name<input id="nc-name" value="${esc(nc.name)}" placeholder="${{ salary_review: "Annual review 2028", bonus: "Annual bonus 2027-28", lti: "Long-term incentive grant 2027" }[kind]}"></label><label>${effLabel}<input type="date" id="nc-eff" value="${esc(nc.eff)}"></label>
      <label>Eligible if joined on or before<input type="date" id="nc-cut" value="${esc(nc.cutoff)}"></label></div>
    <div class="form-row"><label>Proposals due<input type="date" id="nc-propose" value="${esc(nc.propose_by || "")}"></label><label>Approvals due<input type="date" id="nc-approve" value="${esc(nc.approve_by || "")}"></label>
      ${kind === "bonus" ? `<label>Company factor<input type="number" id="nc-factor" min="0" max="2" step="0.05" value="${nc.factor ?? 1}"></label><label>Performance year from<input type="date" id="nc-pstart" value="${esc(nc.pstart || "")}"></label><label>to<input type="date" id="nc-pend" value="${esc(nc.pend || "")}"></label>` : ""}</div><br>
    ${kind === "salary_review" ? `<h3>How to set the budget</h3><br><div class="seg" role="group" aria-label="Budget method">${modes.map(([k, l]) => `<button type="button" data-ncmode="${k}" class="${nc.mode === k ? "on" : ""}" aria-pressed="${nc.mode === k}">${l}</button>`).join("")}</div><br><br>
    <div class="form-row">${nc.mode === "total" ? `<label>Total budget, ${esc(state.currency)}<input type="text" id="nc-total" inputmode="decimal" value="${nc.total ? esc(compact(nc.total, state.currency)) : ""}"></label><span class="muted" id="nc-total-hint">${nc.total ? `= ${esc(state.currency)} ${fmt(nc.total)}` : ""}</span><p class="note">Country percents are scaled from the defaults so they add up to this total.</p>`
      : nc.mode === "flat" ? `<label>Budget for every country, % of payroll<input type="number" id="nc-flat" min="0" max="30" step="0.1" value="${nc.flat}"></label>` : `<p class="note">Set the percent for each country in the table.</p>`}</div>` : ""}
    <div id="nc-preview">${empty("Loading eligible people")}</div>
    <p class="error" id="nc-error"></p><div class="row"><button type="button" class="btn primary" id="nc-go">Create cycle as draft</button><button type="button" class="btn" id="nc-cancel">Cancel</button></div></section>`;
}

function ncPercents() {
  const nc = state.nc, rows = nc.preview?.countries || [];
  if ((nc.kind || "salary_review") !== "salary_review") return Object.fromEntries(rows.map((r) => [r.country, r.default_pct]));
  const base = rows.reduce((s, r) => s + (r.default_pct * r.payroll_reporting) / 100, 0);
  const factor = nc.mode === "total" && base ? (Number(nc.total) || 0) / base : 1;
  return Object.fromEntries(rows.map((r) => [r.country, nc.mode === "flat" ? Number(nc.flat) || 0 : nc.mode === "country" ? Number(nc.pcts[r.country] ?? r.default_pct) : r.default_pct * factor]));
}

function drawNcPreview() {
  const box = $("#nc-preview");
  const rows = state.nc.preview?.countries;
  if (!box || !rows) return;
  const kind = state.nc.kind || "salary_review", salary = kind === "salary_review";
  const pcts = ncPercents(), cur = state.nc.preview.currency;
  box.innerHTML = table(["Country", "Eligible people", salary ? "Eligible payroll" : "Total target", "Budget %", "Budget", `Budget, ${esc(cur)}`], rows.map((r) => [
    esc(r.country), fmt(r.headcount), money(r.payroll, r.currency),
    salary && state.nc.mode === "country" ? `<input type="number" step="0.1" min="0" max="30" data-ncpct="${esc(r.country)}" value="${pcts[r.country]}" aria-label="${esc(r.country)} budget percent">` : `<span data-ncv="${esc(r.country)}"></span>`,
    `<span data-ncl="${esc(r.country)}"></span>`, `<span data-ncr="${esc(r.country)}"></span>`]), 1) + `<p class="sentence">Total budget <strong id="nc-sum"></strong> across ${fmt(rows.reduce((s, r) => s + r.headcount, 0))} eligible people.</p>`;
  updateNc();
}

function updateNc() {
  const rows = state.nc.preview?.countries || [], pcts = ncPercents();
  let sum = 0;
  rows.forEach((r) => {
    const p = pcts[r.country], rep = (r.payroll_reporting * p) / 100;
    sum += rep;
    const v = $(`[data-ncv="${CSS.escape(r.country)}"]`); if (v) v.textContent = `${p.toFixed(2)}%`;
    $(`[data-ncl="${CSS.escape(r.country)}"]`).textContent = money((r.payroll * p) / 100, r.currency);
    $(`[data-ncr="${CSS.escape(r.country)}"]`).textContent = fmt(rep);
  });
  $("#nc-sum").textContent = `${state.nc.preview.currency} ${fmt(sum)}`;
  const limit = BUDGET_MAX[state.nc.kind || "salary_review"];
  const over = Object.entries(pcts).filter(([, p]) => p > limit || p < 0).map(([k]) => k);
  $("#nc-error").textContent = over.length ? `Budgets must be between 0% and ${limit}%. Check ${over.join(", ")}.` : "";
}

async function loadNcPreview() {
  const nc = state.nc, kind = nc.kind || "salary_review";
  if (!nc.cutoff) return;
  nc.preview = await api(`/api/cycles/preview?cutoff=${nc.cutoff}&currency=${state.currency}&kind=${kind}${kind === "bonus" ? `&company_factor=${Number(nc.factor ?? 1)}` : ""}`);
  if (nc.total == null) nc.total = Math.round(nc.preview.countries.reduce((s, r) => s + (r.default_pct * r.payroll_reporting) / 100, 0));
  drawNcPreview();
}

after.merit = () => {
  $("#cycle-pick")?.addEventListener("change", (e) => { state.cycleId = Number(e.target.value); render(); });
  $("#nc-toggle")?.addEventListener("click", () => { state.newCycle = true; render(); });
  if (state.newCycle && $("#nc")) loadNcPreview().catch((err) => toast(err.message));
  $("#save-pools")?.addEventListener("click", async () => {
    const changes = {};
    $$("[data-bpct]").forEach((i) => { if (i.value !== i.defaultValue) (changes[i.dataset.bpct] ||= {}).budget_pct = Number(i.value); });
    $$("[data-owner]").forEach((s) => { const orig = [...s.options].find((o) => o.defaultSelected)?.value ?? ""; if (s.value !== orig) (changes[s.dataset.owner] ||= {}).owner = s.value; });
    const body = Object.entries(changes).map(([k, v]) => { const [country, fn] = k.split("|"); return { country, function: fn, ...v }; });
    if (!body.length) return toast("No budget changes to save");
    try { await send(`/api/cycles/${state.cycleId}/pools`, "PUT", body); toast(`${body.length} budget${body.length > 1 ? "s" : ""} saved`); render(); } catch (err) { toast(err.message); }
  });
  $("#save-matrix")?.addEventListener("click", async () => {
    const rows = { 1: [], 2: [], 3: [], 4: [], 5: [] };
    $$("[data-mx]").forEach((i) => { const [r, c] = i.dataset.mx.split(":"); rows[r][Number(c)] = Number(i.value); });
    try { await send(`/api/cycles/${state.cycleId}`, "PUT", { matrix: { rows } }); toast("Matrix saved"); render(); } catch (err) { toast(err.message); }
  });
  $("#save-budgets")?.addEventListener("click", async () => {
    const country_budgets = {};
    $$("[data-cb]").forEach((i) => { if (i.value !== i.defaultValue) country_budgets[i.dataset.cb] = Number(i.value); });
    if (!Object.keys(country_budgets).length) return toast("No country budget changes to save");
    try { await send(`/api/cycles/${state.cycleId}`, "PUT", { country_budgets }); toast("Country budgets saved"); render(); } catch (err) { toast(err.message); }
  });
  $("#save-stages")?.addEventListener("click", async () => {
    try { await send(`/api/cycles/${state.cycleId}`, "PUT", { stages: { propose_by: $("#st-propose").value, approve_by: $("#st-approve").value } }); toast("Dates saved"); render(); } catch (err) { toast(err.message); }
  });
  $("#save-settings")?.addEventListener("click", async () => {
    const settings = { rating_factors: Object.fromEntries($$("[data-rf]").map((i) => [i.dataset.rf, Number(i.value)])) };
    if ($("#set-factor")) Object.assign(settings, { company_factor: Number($("#set-factor").value), period_start: $("#set-start").value, period_end: $("#set-end").value });
    if ($("#set-vest")) Object.assign(settings, { vesting_years: Number($("#set-vest").value), grades: Object.fromEntries($$("[data-lg]").map((i) => [i.dataset.lg, Number(i.value)])) });
    try { await send(`/api/cycles/${state.cycleId}`, "PUT", { settings }); toast("Plan saved and budgets recalculated"); render(); } catch (err) { toast(err.message); }
  });
  $("#approve-compliance")?.addEventListener("click", async () => {
    try { const r = await send(`/api/cycles/${state.cycleId}/compliance/approve`, "POST", {}); toast(`Compliance budget approved for ${r.approved.people} people`); render(); } catch (err) { toast(err.message); }
  });
  $("#rescale")?.addEventListener("click", async () => {
    if (!(parseAmount($("#total-budget").value) > 0)) return toast("Type an amount like 36.5 Cr, 40 L, 4.2M or 3,65,00,000");
    try { await send(`/api/cycles/${state.cycleId}`, "PUT", { total_budget: parseAmount($("#total-budget").value), currency: state.currency }); toast("Every budget rescaled"); render(); } catch (err) { toast(err.message); }
  });
  $("#apply-cycle")?.addEventListener("click", async () => {
    const typed = window.prompt("This writes approved changes into employee pay, pay history or award records, and cannot be undone here. Type APPLY to continue.");
    if (typed !== "APPLY") return toast("Not applied");
    try { const r = await send(`/api/cycles/${state.cycleId}/apply`, "POST", { confirm: "APPLY" }); toast(`Applied for ${r.applied} people`); render(); } catch (err) { toast(err.message); }
  });
};

let sheet = null;
const rowTotal = (r) => (sheet?.award ? Number(r.award_pct) || 0 : (Number(r.merit_pct) || 0) + (Number(r.correction_pct) || 0) + (r.promotion ? Number(r.promotion_pct) || 0 : 0));
const rowTopup = (r, t) => Math.max(0, ...(r.floors || []).map((f) => f.required - f.now * (1 + t / 100)));
function rowFigures(r) {
  const t = rowTotal(r);
  if (sheet.award) { const amount = (r.target * t) / 100; return { t, cost: amount, amount, topup: 0, nfix: r.fixed }; }
  const topup = rowTopup(r, t);
  return { t, cost: (r.fixed * t) / 100, topup, nfix: r.fixed * (1 + t / 100) + topup };
}
const AWARD_SHOW = [["", "Everyone"], ["unfilled", "Nothing proposed yet"], ["above", "Above guideline"], ["below", "Below guideline"], ["prorated", "Joined during the year"]];
const SHOW = [["", "Everyone"], ["unfilled", "No increase yet"], ["above", "Above guideline"], ["below", "Below guideline"],
  ["below_min", "Still below range minimum"], ["strong_low", "Strong performers low in range"], ["promo", "Promotions"]];
const GROUPS = [["", "No grouping"], ["grade", "Grade"], ["bu", "BU"], ["location", "Location"], ["rating", "Rating"], ["designation", "Title"]];

async function worksheet(cycleId, country, fn) {
  const d = await api(`/api/cycles/${cycleId}/worksheet?country=${encodeURIComponent(country)}&function=${encodeURIComponent(fn)}`);
  const key = `${cycleId}|${country}|${fn}`;
  if (state.ws?.key !== key) state.ws = { key, q: "", grade: "", bu: "", location: "", rating: "", show: "", group: "grade", sort: "", desc: false };
  const award = d.cycle.kind !== "salary_review";
  sheet = { ...d, cycleId, country, fn, award, changed: new Set() };
  $("#title").textContent = `${fn}, ${country}`;
  $("#subtitle").textContent = `${d.cycle.name}. ${{ salary_review: "Increases take effect", bonus: "Paid on", lti: "Granted on" }[d.cycle.kind]} ${dateText(d.cycle.effective_date)}.`;
  const ed = d.editable, cur = d.pool.currency, st = d.pool.status, admin = role() === "admin";
  const letters = d.cycle.status === "applied" || st === "approved" ? `<a class="btn" href="/api/letters/${cycleId}?country=${encodeURIComponent(country)}&function=${encodeURIComponent(fn)}" target="_blank" rel="noopener">Letters</a>` : "";
  const buttons = letters + (ed ? `<button type="button" class="btn" id="fill-guide">Fill blanks shown from guideline</button><button type="button" class="btn" id="save-sheet">Save changes</button>` : "") +
    (!admin && ed ? `<button type="button" class="btn primary" id="submit-sheet">Submit for approval</button>` : "") +
    (admin && st === "submitted" && d.cycle.status === "open" ? `<button type="button" class="btn primary" data-pact="approve" data-pool="${esc(country)}|${esc(fn)}">Approve</button><button type="button" class="btn" data-pact="return" data-pool="${esc(country)}|${esc(fn)}">Return</button>` : "");
  const opts = (field) => [...new Set(d.rows.map((r) => String(r[field] ?? "")))].sort();
  const w = state.ws;
  const pick = (id, name, values, all) => `<label>${name}<select data-wsf="${id}">${[["", all], ...values.map((v) => [v, v])].map(([v, l]) => `<option value="${esc(v)}" ${w[id] === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const filters = `<div class="controls ws-filters"><label>Search<input type="search" id="ws-q" value="${esc(w.q)}" placeholder="Name, ID or title"></label>
      ${pick("grade", "Grade", opts("grade"), "All")}${pick("bu", "BU", opts("bu"), "All")}${pick("location", "Location", opts("location"), "All")}${pick("rating", "Rating", opts("rating"), "All")}
      <span class="sep"></span><label>Show<select data-wsf="show">${(award ? AWARD_SHOW : SHOW).map(([v, l]) => `<option value="${v}" ${w.show === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label>Group by<select data-wsf="group">${GROUPS.map(([v, l]) => `<option value="${v}" ${w.group === v ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>`;
  return `<p><a href="#/merit">Back to ${admin ? "pay cycles" : "my budgets"}</a></p>
    <div class="sticky"><section class="block"><div class="toolbar"><div class="row"><h2>Budget</h2>${statusBadge(st)}<span class="muted" id="dirty"></span></div><div class="row">${buttons}</div></div>
      <dl class="figures compact"><div><dt>Budget, ${esc(cur)}</dt><dd>${nf(cur).format(d.pool.amount)} <small>${+d.pool.budget_pct.toFixed(2)}%${award ? " of target" : ""}</small></dd></div><div><dt>Proposed</dt><dd id="ws-spent"></dd></div>
      <div><dt>Remaining</dt><dd id="ws-left"></dd></div><div><dt>${award ? "Average, % of target" : "Average increase"}</dt><dd id="ws-avg"></dd></div>
      <div><dt>${award ? "People with nothing" : "Statutory top-ups"}</dt><dd id="ws-promo"></dd></div></dl><div id="ws-bar"></div>
      ${d.pool.note ? `<p class="note">Note from the rewards team: ${esc(d.pool.note)}</p>` : ""}${ed ? "" : `<p class="note">This budget is ${esc(st.replace("_", " "))}${d.cycle.status !== "open" ? " and the cycle is not open" : ""}, so it is read only.</p>`}
      ${filters}<div id="ws-shown"></div></section></div>
    <section class="block"><p class="sub">${award
      ? `${d.cycle.kind === "bonus" ? "Target is the person's variable pay, prorated for people who joined during the year" : "Target is the grade's share of fixed pay"}. Guideline is the budget % times the rating multiplier, scaled so that paying everyone at guideline uses exactly the budget. Proposals more than 25 points from the guideline are marked in red.`
      : "Guideline comes from the matrix for each person's rating and compa-ratio. Totals over the guideline by more than 2 points, and new pay still below the range minimum, are marked in red. A statutory top-up is added when the new pay would fall below a minimum wage in the 12 months after the review. It comes from the compliance budget, not yours."}</p><div id="ws-table"></div></section>`;
}

function sheetMatches(r) {
  const w = state.ws, t = rowTotal(r), q = w.q.trim().toLowerCase();
  if (q && !`${r.emp_id} ${r.name} ${r.designation}`.toLowerCase().includes(q)) return false;
  for (const f of ["grade", "bu", "location", "rating"]) if (w[f] && String(r[f] ?? "") !== w[f]) return false;
  if (sheet.award) return { "": true, unfilled: t === 0, above: t > r.guideline + 25, below: t < r.guideline - 25, prorated: r.proration < 1 }[w.show];
  const nfix = r.fixed * (1 + t / 100);
  return { "": true, unfilled: t === 0, above: t > r.guideline + 2, below: t < r.guideline - 2, below_min: !!r.range && nfix < r.range.min,
    strong_low: (r.rating || 0) >= 4 && r.compa != null && r.compa < 0.9, promo: !!r.promotion }[w.show];
}

function awardRow(r, i) {
  const ed = sheet.editable, cur = sheet.pool.currency;
  const cells = [empLink(r.emp_id, r.name), esc(r.grade), r.rating ?? "–", r.gender === "Female" ? "W" : r.gender === "Male" ? "M" : "–", nf(cur).format(r.fixed),
    `${nf(cur).format(Math.round(r.target))}${r.proration < 1 ? ` <small class="muted">${Math.round(r.proration * 100)}% of year</small>` : ""}`, pct(r.guideline, 0),
    ed ? `<input type="number" step="1" min="0" max="200" data-i="${i}" data-f="award_pct" value="${r.award_pct}" aria-label="Payout percent of target for ${esc(r.name)}">` : pct(r.award_pct, 0)];
  return `<tr data-row="${i}">${cells.map((c, k) => `<td${k >= 4 && k <= 6 ? ' class="n"' : ""}>${c}</td>`).join("")}<td class="n"><span data-tot="${i}"></span></td>
    <td>${ed ? `<input type="text" maxlength="300" data-i="${i}" data-f="comment" value="${esc(r.comment)}" aria-label="Comment">` : esc(r.comment)}</td></tr>`;
}

function sheetRow(r, i) {
  if (sheet.award) return awardRow(r, i);
  const ed = sheet.editable, cur = sheet.pool.currency;
  const cells = [empLink(r.emp_id, r.name), esc(r.grade), r.rating ?? "–", r.gender === "Female" ? "W" : r.gender === "Male" ? "M" : "–", nf(cur).format(r.fixed), ratio(r.compa), pct(r.guideline),
    ed ? `<input type="number" step="0.1" min="0" max="30" data-i="${i}" data-f="merit_pct" value="${r.merit_pct}" aria-label="Merit percent for ${esc(r.name)}">` : pct(r.merit_pct),
    ed && r.can_promote ? `<input type="checkbox" data-i="${i}" data-f="promotion" ${r.promotion ? "checked" : ""} aria-label="Promote ${esc(r.name)}">` : r.promotion ? "Yes" : "–",
    ed && r.can_promote ? `<input type="number" step="0.5" min="0" max="40" data-i="${i}" data-f="promotion_pct" value="${r.promotion_pct}" ${r.promotion ? "" : "disabled"} aria-label="Promotion percent">` : r.promotion ? pct(r.promotion_pct) : "–",
    ed ? `<input type="number" step="0.5" min="0" max="50" data-i="${i}" data-f="correction_pct" value="${r.correction_pct}" aria-label="Correction percent">` : pct(r.correction_pct)];
  return `<tr data-row="${i}">${cells.map((c, k) => `<td${k >= 4 && k <= 6 ? ' class="n"' : ""}>${c}</td>`).join("")}<td class="n"><span data-tot="${i}"></span></td><td class="n"><span data-top="${i}"></span></td><td class="n"><span data-new="${i}"></span></td><td class="n"><span data-ncr="${i}"></span></td>
    <td>${ed ? `<input type="text" maxlength="300" data-i="${i}" data-f="comment" value="${esc(r.comment)}" aria-label="Comment">` : esc(r.comment)}</td></tr>`;
}

const WS_COLUMNS = [["name", "Employee"], ["grade", "Grade"], ["rating", "Rating"], ["gender", "Gender"], ["fixed", "Fixed, {cur}"], ["compa", "Compa"], ["guideline", "Guideline"],
  ["merit_pct", "Merit %"], ["promotion", "Promote"], ["promotion_pct", "Promotion %"], ["correction_pct", "Correction %"], ["total", "Total"], ["topup", "Top-up"], ["new_fixed", "New fixed"], ["new_compa", "New compa"], ["comment", "Comment"]];
const WS_AWARD_COLUMNS = [["name", "Employee"], ["grade", "Grade"], ["rating", "Rating"], ["gender", "Gender"], ["fixed", "Fixed, {cur}"], ["target", "Target"], ["guideline", "Guideline"],
  ["award_pct", "% of target"], ["amount", "Amount"], ["comment", "Comment"]];
function sheetKey(r, key) {
  const { t, nfix, topup, amount } = rowFigures(r);
  const v = { total: t, new_fixed: nfix, topup, amount, award_pct: Number(r.award_pct) || 0, new_compa: r.range ? nfix / r.range.mid : null, promotion: r.promotion ? 1 : 0,
    merit_pct: Number(r.merit_pct) || 0, promotion_pct: r.promotion ? Number(r.promotion_pct) || 0 : 0, correction_pct: Number(r.correction_pct) || 0 }[key];
  if (v !== undefined) return v;
  const raw = r[key];
  return raw == null || raw === "" ? null : typeof raw === "string" ? raw.toLowerCase() : raw;
}

function drawSheet() {
  const box = $("#ws-table");
  if (!box || !sheet) return;
  const w = state.ws, cur = sheet.pool.currency;
  const shown = sheet.rows.map((r, i) => [r, i]).filter(([r]) => sheetMatches(r));
  const groups = new Map();
  shown.forEach(([r, i]) => { const k = w.group ? String(r[w.group] ?? "–") : ""; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(i); });
  const keys = [...groups.keys()].sort((a, b) => (w.group === "rating" ? Number(b) - Number(a) : a.localeCompare(b)));
  if (w.sort) groups.forEach((ids) => ids.sort((a, b) => compareValues(sheetKey(sheet.rows[a], w.sort), sheetKey(sheet.rows[b], w.sort), w.desc)));
  sheet.groups = groups;
  const cols = sheet.award ? WS_AWARD_COLUMNS : WS_COLUMNS, numeric = sheet.award ? [4, 5, 6, 8] : [4, 5, 6, 11, 12, 13, 14];
  const head = cols.map(([key, text]) => sortHead("wssort", w.sort, w.desc, key, text.replace("{cur}", esc(cur))));
  const body = keys.map((k) => (w.group ? `<tr class="grouprow"><td colspan="${head.length}"><strong>${esc(GROUPS.find((g) => g[0] === w.group)[1])} ${esc(k)}</strong> <span class="muted" data-gs="${esc(k)}"></span></td></tr>` : "") +
    groups.get(k).map((i) => sheetRow(sheet.rows[i], i)).join("")).join("");
  box.innerHTML = shown.length ? `<div class="scroll sheetwrap"><table class="sheet"><thead><tr>${head.map((h, k) => `<th${numeric.includes(k) ? ' class="n"' : ""}>${h}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>`
    : empty("No one matches these filters.");
  refreshSheet();
}

function refreshSheet() {
  if (!sheet) return;
  const cur = sheet.pool.currency, award = sheet.award;
  let spent = 0, base = 0, extra = 0;
  const per = [];
  sheet.rows.forEach((r, i) => {
    const f = rowFigures(r);
    per[i] = f;
    spent += f.cost; base += award ? r.target : r.fixed;
    extra += award ? (f.t === 0 ? 1 : 0) : f.topup > 0 ? 1 : 0;
    const tot = $(`[data-tot="${i}"]`);
    if (!tot) return;
    if (award) {
      tot.textContent = nf(cur).format(Math.round(f.amount));
      tot.parentElement.classList.toggle("over", Math.abs(f.t - r.guideline) > 25);
    } else {
      const nw = $(`[data-new="${i}"]`), ncr = $(`[data-ncr="${i}"]`), top = $(`[data-top="${i}"]`);
      tot.textContent = pct(f.t); nw.textContent = nf(cur).format(Math.round(f.nfix)); ncr.textContent = r.range ? ratio(f.nfix / r.range.mid) : "–";
      top.innerHTML = f.topup > 0 ? `<span class="topup" title="${esc(r.floors.map((x) => `${x.rule} from ${x.from}`).join("; "))}">+${nf(cur).format(Math.round(f.topup))}</span>` : `<span class="muted">–</span>`;
      tot.parentElement.classList.toggle("over", f.t > r.guideline + 2);
      nw.parentElement.classList.toggle("over", !!r.range && f.nfix < r.range.min);
    }
    tot.closest("tr").classList.toggle("changed", sheet.changed.has(i));
  });
  const amount = sheet.pool.amount;
  $("#ws-spent").innerHTML = `${nf(cur).format(Math.round(spent))} <small>${amount ? ((100 * spent) / amount).toFixed(1) : 0}%</small>`;
  $("#ws-left").innerHTML = `<span class="${amount - spent < 0 ? "error" : ""}">${nf(cur).format(Math.round(amount - spent))}</span>`;
  $("#ws-avg").textContent = pct(base ? (100 * spent) / base : 0, award ? 0 : 2);
  $("#ws-promo").textContent = fmt(extra);
  $("#ws-bar").innerHTML = budgetBar(spent, amount);
  $("#dirty").textContent = sheet.changed.size ? `${sheet.changed.size} unsaved change${sheet.changed.size > 1 ? "s" : ""}` : "";
  const summarise = (ids, lead) => { const pay = ids.reduce((s, i) => s + (award ? sheet.rows[i].target : sheet.rows[i].fixed), 0), cost = ids.reduce((s, i) => s + per[i].cost, 0);
    return `${lead} Proposed ${nf(cur).format(Math.round(cost))}, average ${pct(pay ? (100 * cost) / pay : 0, award ? 0 : 2)}${award ? " of target" : ""}.`; };
  if (sheet.groups) {
    sheet.groups.forEach((ids, k) => { const el = $(`[data-gs="${CSS.escape(k)}"]`); if (el) el.textContent = summarise(ids, `${ids.length} people.`); });
    const all = [...sheet.groups.values()].flat(), w = state.ws;
    const filters = [...(w.q.trim() ? [`Search: “${w.q.trim()}”`] : []), ...["grade", "bu", "location", "rating"].filter((f) => w[f]).map((f) => `${f === "bu" ? "BU" : f[0].toUpperCase() + f.slice(1)}: ${w[f]}`),
      ...(w.show ? [`Show: ${(award ? AWARD_SHOW : SHOW).find(([v]) => v === w.show)[1]}`] : [])];
    const grouped = w.group ? sheet.groups.size : 0;
    const shownEl = $("#ws-shown");
    if (shownEl) shownEl.innerHTML = countBar({ noun: "person", nouns: "people", total: all.length, all: sheet.rows.length, filters, clear: "ws",
      groups: grouped, notes: [summarise(all, "").trim(), ...(grouped ? [`Grouped by ${GROUPS.find(([v]) => v === w.group)[1].toLowerCase()}.`] : [])] });
  }
}

async function saveSheet(quiet) {
  const rows = [...sheet.changed].map((i) => { const r = sheet.rows[i];
    return sheet.award ? { emp_id: r.emp_id, award_pct: Number(r.award_pct) || 0, comment: r.comment || "" }
      : { emp_id: r.emp_id, merit_pct: Number(r.merit_pct) || 0, promotion: !!r.promotion, promotion_pct: Number(r.promotion_pct) || 0, correction_pct: Number(r.correction_pct) || 0, comment: r.comment || "" }; });
  if (!rows.length) { if (!quiet) toast("Nothing to save"); return true; }
  try {
    await send(`/api/cycles/${sheet.cycleId}/proposals`, "PUT", { country: sheet.country, function: sheet.fn, rows });
    rows.forEach((r) => { const row = sheet.rows.find((x) => x.emp_id === r.emp_id); if (row) row.saved = true; });
    sheet.changed.clear(); refreshSheet(); if (!quiet) toast(`${rows.length} proposal${rows.length > 1 ? "s" : ""} saved`);
    return true;
  } catch (err) { toast(err.message); return false; }
}

const fitSheet = () => {
  const s = $(".sticky");
  if (s) document.documentElement.style.setProperty("--sticky-h", `${s.offsetHeight}px`);
};
window.addEventListener("resize", fitSheet);

after.worksheet = () => {
  drawSheet();
  fitSheet();
  $("#save-sheet")?.addEventListener("click", () => saveSheet(false));
  $("#fill-guide")?.addEventListener("click", () => {
    let n = 0;
    [...(sheet.groups?.values() || [])].flat().forEach((i) => {
      const r = sheet.rows[i];
      const f = sheet.award ? "award_pct" : "merit_pct";
      if (!r.saved && !Number(r[f])) { r[f] = r.guideline; const el = $(`[data-i="${i}"][data-f="${f}"]`); if (el) el.value = r.guideline; sheet.changed.add(i); n++; }
    });
    refreshSheet(); toast(n ? `Filled ${n} people from the guideline. Save to keep them.` : "Everyone shown already has a value");
  });
  $("#submit-sheet")?.addEventListener("click", async () => {
    if (!(await saveSheet(true))) return;
    try { await send(`/api/cycles/${sheet.cycleId}/pools/action`, "POST", { country: sheet.country, function: sheet.fn, action: "submit" }); toast("Submitted for approval"); render(); } catch (err) { toast(err.message); }
  });
};

async function rulesView() {
  const data = await api("/api/rules");
  const unit = (r) => r.type === "wage_share" ? `${r.min_share * 100}% of total pay` : `${plain(r.amount)} ${{ min_hourly: "per hour", min_monthly: "per month", min_annual: "per year" }[r.type]}`;
  const blocks = data.region_order.map((region) => {
    const rs = data.rules.filter((r) => data.regions[r.country] === region);
    if (!rs.length) return "";
    return `<section class="block"><h2>${esc(region)} <span class="muted">${plural(rs.length, "rule")}</span></h2>${table(["Country", "Applies to", "Rule", "Threshold", "From", "Until", "Severity", "Source"], rs.map((r) => [
      esc(r.country), esc([r.state, r.location, r.skill, r.nationality].filter(Boolean).join(", ") || (r.min_age ? `Age ${r.min_age}${r.max_age ? "–" + r.max_age : "+"}` : "Everyone")),
      { cls: "wrap", html: `${esc(r.name)}${r.note ? `<span class="muted"><br>${esc(r.note)}</span>` : ""}` },
      unit(r), esc(r.effective_from), esc(r.effective_to || "–"), `<span class="row">${sw(r.severity === "breach" ? STATUS[0] : STATUS[1])}${r.severity}</span>`,
      `<a href="${esc(r.source)}" target="_blank" rel="noopener noreferrer">Open</a>`]))}</section>`;
  }).join("");
  const countries = new Set(data.rules.map((r) => r.country));
  const regions = data.region_order.filter((rg) => data.rules.some((r) => data.regions[r.country] === rg));
  const rbar = countBar({ noun: "rule", total: data.rules.length, filterable: false, notes: [`They cover ${plural(countries.size, "country", "countries")} in ${plural(regions.length, "region")}.`] });
  return `${rbar}<p class="intro">Every rule has start and end dates. Set "As of" to a future date on the other screens to see who falls short once an announced rate starts. Checked ${esc(data.verified_on)}. ${esc(data.disclaimer)}</p>${blocks}`;
}

async function dataView() {
  const admin = role() === "admin";
  const u = meta.user;
  const scope = admin ? "You see everything." : `Only data in your scope (${[u.country, u.bu, u.function].filter(Boolean).join(", ")}) is included.`;
  const files = [
    ["paylens_base_data.zip", "Everything below, in one file", "all"],
    ["employees.csv", "One row per person, exactly as stored. Uses the import template columns, so you can edit it and import it again."],
    ["pay_history.csv", "Every hire, annual revision, promotion and correction, with pay before and after."],
    ["pay_ranges.csv", "Uploaded minimum, midpoint and maximum by country, BU and grade."],
    ["modelled_ranges.csv", "Ranges PayLens builds from the pay line, used wherever no range is uploaded."],
    ["role_profiles.csv", "Job description, overview and factor levels for every scored role. Same columns as the roles import."],
    ["exchange_rates.csv", "Rupees per unit of each currency, used for reporting totals."],
    ["statutory_rules.json", "Every statutory rule with its dates and source."],
  ];
  let html = `<section class="block"><h2>Download the data PayLens is using</h2><p class="sub">Files hold the stored data before any screen filters are applied. ${esc(scope)} Each download is recorded in the audit log.</p>
    <ul class="downloads">${files.map(([f, d, c]) => `<li class="${c || ""}"><a href="/api/download/${f}" download>${f}</a><span>${esc(d)}</span></li>`).join("")}</ul></section>`;
  if (!admin) return html;
  const log = await api("/api/audit");
  html += `<section class="block"><h2>Import employees from your HRIS</h2>
      <p class="sub">Export a CSV from your HRIS and upload it here. Columns are matched automatically and you can correct them before importing. Money fields are annual amounts. <a href="/api/template.csv">Download the template</a></p>
      <input type="file" id="emp-file" accept=".csv"><div id="mapping"></div></section>
    <div class="grid2"><section class="block"><h2>Import pay ranges</h2><p class="sub">Columns: country, bu (use * for all BUs), grade, currency, min, mid, max.</p>
      <input type="file" id="range-file" accept=".csv"><p id="range-result" class="note"></p></section>
    <section class="block"><h2>Import pay history</h2><p class="sub">Same columns as pay_history.csv. Replaces the history of every employee in the file.</p>
      <input type="file" id="history-file" accept=".csv"><p id="history-result" class="note"></p></section></div><br>
    <section class="block"><h2>Audit log</h2><p class="sub">The latest 100 sign-ins, profile views, imports, downloads and budget actions.</p>
      ${countBar({ noun: "entry", nouns: "entries", total: log.rows.length, filterable: false, notes: log.total > log.rows.length ? [`These are the latest ${fmt(log.rows.length)} of ${fmt(log.total)} entries.`] : [] })}
      ${table(["When (UTC)", "User", "Action", "Detail"], log.rows.map((r) => [esc(r.at), esc(r.username), esc(r.action), esc(r.detail)]))}</section>`;
  return html;
}

async function previewImport(file) {
  const form = new FormData();
  form.append("file", file);
  const p = await api("/api/import/preview", { method: "POST", body: form });
  $("#mapping").innerHTML = `<h3>${p.rows} rows found. Check how your columns match.</h3>${table(["PayLens field", "Your column"], p.fields.map((f) => [
    `${f.name}${f.required ? ' <span class="muted">required</span>' : ""}`,
    `<select data-field="${f.name}"><option value="">Not provided</option>${p.headers.map((h) => `<option value="${esc(h)}" ${p.mapping[f.name] === h ? "selected" : ""}>${esc(h)}</option>`).join("")}</select>`]), 99, "nosort")}
    <div class="toolbar"><select id="mode" aria-label="Import mode"><option value="upsert">Add or update by employee ID</option><option value="replace">Replace all employees</option></select>
    <button type="button" class="btn primary" id="commit">Import employees</button></div><div id="import-result"></div>`;
  $("#commit").onclick = async () => {
    const mapping = {};
    $$("[data-field]").forEach((s) => { if (s.value) mapping[s.dataset.field] = s.value; });
    const body = new FormData();
    body.append("file", file);
    body.append("mapping", JSON.stringify(mapping));
    body.append("mode", $("#mode").value);
    try {
      const r = await api("/api/import/commit", { method: "POST", body });
      $("#import-result").innerHTML = `<p>${r.imported} imported. ${r.rejected} rejected${r.rejected && !r.imported ? ", so nothing was replaced. Fix these rows and import again" : ""}.</p>${r.errors.length ? table(["Line", "Problem"], r.errors.map((e) => [e.line, esc(e.problems.join("; "))])) : ""}
        ${r.imported ? `<p><a class="btn primary" href="#/readiness">Next: check what PayLens still needs</a></p>` : ""}`;
    } catch (err) { $("#import-result").innerHTML = `<p class="error">${esc(err.message)}</p>`; }
  };
}

const signinPanel = $("#signin-panel"), signinToggle = $("#signin-toggle");
const DEFAULT_ROLE_DESC = "Or type any demo user name below.";

function pickRole(user) {
  const field = $("#login-form [name=username]");
  if (user != null && field.value !== user) field.value = user;
  const chip = $$(".role-chip").find((c) => c.dataset.user === field.value.trim());
  $$(".role-chip").forEach((c) => c.setAttribute("aria-pressed", String(c === chip)));
  $("#role-desc").textContent = chip ? chip.dataset.desc : DEFAULT_ROLE_DESC;
}

function openSignin(user) {
  signinPanel.hidden = false;
  signinToggle.setAttribute("aria-expanded", "true");
  if (user) pickRole(user);
  const target = $(`#login-form [name=${user ? "password" : "username"}]`);
  requestAnimationFrame(() => target.focus());
}

function closeSignin(returnFocus) {
  if (signinPanel.hidden) return;
  signinPanel.hidden = true;
  signinToggle.setAttribute("aria-expanded", "false");
  if (returnFocus) signinToggle.focus();
}

signinToggle.addEventListener("click", () => (signinPanel.hidden ? openSignin() : closeSignin(true)));
$("#login-form [name=username]").addEventListener("input", () => pickRole());
$("#login").addEventListener("click", (e) => {
  const opener = e.target.closest("[data-signin]");
  if (opener) { openSignin(opener.dataset.signin); return; }
  const chip = e.target.closest(".role-chip");
  if (chip) { pickRole(chip.dataset.user); $("#login-form [name=password]").focus(); return; }
  if (!e.target.closest(".signin")) closeSignin(false);
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !signinPanel.hidden) closeSignin(true); });

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#login-error").textContent = "";
  try {
    await send("/api/login", "POST", Object.fromEntries(new FormData(e.target)));
    e.target.reset();
    pickRole("");
    closeSignin(false);
    if (location.hash && !VIEWS[location.hash.replace(/^#\/?/, "").split("/")[0]]) history.replaceState(null, "", location.pathname);
    window.scrollTo(0, 0);
    start();
  } catch (err) { $("#login-error").textContent = err.message; }
});

window.addEventListener("hashchange", () => { if (meta) render(); });

document.addEventListener("click", async (e) => {
  const opener = e.target.closest("[data-opencycle]");
  if (opener) { state.cycleId = Number(opener.dataset.opencycle); state.newCycle = false; }
  const row = e.target.closest("tr[data-href]");
  if (row && !e.target.closest("a,button,input,select,summary,details")) { location.hash = row.dataset.href; return; }
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.tsort !== undefined) { sortTable(t); return; }
  if (t.dataset.clear) { CLEARERS[t.dataset.clear](); if (t.dataset.clear === "ws") drawSheet(); else render(); return; }
  if (t.dataset.xsort) { state.xdesc = state.xsort === t.dataset.xsort ? !state.xdesc : ["actual", "required"].includes(t.dataset.xsort); state.xsort = t.dataset.xsort; state.page = 1; render(); return; }
  if (t.dataset.csort) { const c = state.cases; c.desc = c.sort === t.dataset.csort ? !c.desc : t.dataset.csort === "cost"; c.sort = t.dataset.csort; c.page = 1; render(); return; }
  if (t.dataset.wssort) { const w = state.ws; w.desc = w.sort === t.dataset.wssort ? !w.desc : !["name", "grade", "gender", "comment"].includes(t.dataset.wssort); w.sort = t.dataset.wssort; drawSheet(); return; }
  if (t.dataset.pmc) { state.pmCountry = t.dataset.pmc; render(); return; }
  if (t.dataset.rstatus !== undefined) { state.req.status = t.dataset.rstatus; render(); return; }
  if (t.dataset.rdecide) {
    const note = $(`[data-rnote="${t.dataset.rid}"]`)?.value || "";
    try { await send(`/api/requests/${t.dataset.rid}/decide`, "POST", { decision: t.dataset.rdecide, note }); toast(t.dataset.rdecide === "approve" ? "Approved and written to pay history" : "Rejected"); render(); } catch (err) { toast(err.message); }
    return;
  }
  if (t.dataset.rshow !== undefined) { state.roles.show = t.dataset.rshow; render(); return; }
  if (t.id === "logout") { await api("/api/logout", { method: "POST" }); location.hash = ""; location.reload(); }
  if (t.dataset.kind !== undefined) { state.kind = t.dataset.kind; state.page = 1; render(); }
  if (t.dataset.page) { state.page += Number(t.dataset.page); render(); }
  if (t.dataset.sort) { state.emp.desc = state.emp.sort === t.dataset.sort ? !state.emp.desc : ["fixed", "compa", "cases", "months_since_increase", "rating", "peer_pct", "model_gap"].includes(t.dataset.sort); state.emp.sort = t.dataset.sort; state.emp.page = 1; refreshEmployees(); }
  if (t.dataset.epage) { state.emp.page += Number(t.dataset.epage); refreshEmployees(); }
  if (t.dataset.ccat !== undefined) { state.cases.category = t.dataset.ccat; state.cases.type = ""; state.cases.page = 1; render(); }
  if (t.dataset.csev !== undefined) { state.cases.severity = t.dataset.csev; state.cases.page = 1; render(); }
  if (t.dataset.ctype !== undefined) { state.cases.type = state.cases.type === t.dataset.ctype ? "" : t.dataset.ctype; state.cases.page = 1; render(); }
  if (t.dataset.fn) { state.poolFunction = t.dataset.fn; render(); }
  if (t.dataset.cycle) { state.cycleId = Number(t.dataset.cycle); state.newCycle = false; render(); }
  if (t.dataset.ncmode) { state.nc.mode = t.dataset.ncmode; render(); }
  if (t.dataset.nckind) { state.nc.kind = t.dataset.nckind; state.nc.preview = null; state.nc.total = null; render(); }
  if (t.id === "nc-cancel") { state.newCycle = false; render(); }
  if (t.id === "nc-go") {
    const nc = state.nc;
    if ($("#nc-error").textContent) return;
    try {
      const pcts = ncPercents();
      const kind = nc.kind || "salary_review";
      const settings = kind === "bonus" ? { company_factor: Number(nc.factor ?? 1), period_start: nc.pstart || "", period_end: nc.pend || "" } : {};
      const r = await send("/api/cycles", "POST", { name: nc.name, effective_date: nc.eff, eligibility_cutoff: nc.cutoff, kind, settings,
        stages: { propose_by: nc.propose_by || "", approve_by: nc.approve_by || "" },
        country_budgets: Object.fromEntries(Object.entries(pcts).map(([k, v]) => [k, Math.round(v * 100) / 100])) });
      state.cycleId = r.id; state.newCycle = false; state.nc = { ...nc, name: "", eff: "", total: null, preview: null };
      toast("Cycle created as a draft. Open it when budgets look right."); render();
    } catch (err) { $("#nc-error").textContent = err.message; }
  }
  if (t.dataset.delcycle) {
    const applied = t.dataset.status === "applied";
    const typed = window.prompt(`Delete ${t.dataset.name}? Its budgets and proposals will be removed.${applied ? " Pay changes it already applied stay in employee pay and history." : ""} Type DELETE to continue.`);
    if (typed !== "DELETE") return toast("Not deleted");
    try {
      await send(`/api/cycles/${t.dataset.delcycle}/delete`, "POST", { confirm: "DELETE" });
      if (state.cycleId === Number(t.dataset.delcycle)) state.cycleId = null;
      toast(`${t.dataset.name} deleted`); render();
    } catch (err) { toast(err.message); }
  }
  if (t.dataset.cpage) { state.cases.page += Number(t.dataset.cpage); render(); }
  if (t.dataset.cstatus) {
    try { await send(`/api/cycles/${state.cycleId}`, "PUT", { status: t.dataset.cstatus }); toast(`Cycle ${t.dataset.cstatus === "open" ? "opened" : "closed"}`); render(); } catch (err) { toast(err.message); }
  }
  if (t.dataset.pact) {
    const [country, fn] = t.dataset.pool.split("|");
    const note = t.dataset.pact === "return" ? window.prompt("Note for the function head (optional)") ?? "" : "";
    const cid = route().view === "worksheet" ? route().args[0] : state.cycleId;
    try { await send(`/api/cycles/${cid}/pools/action`, "POST", { country, function: fn, action: t.dataset.pact, note }); toast(t.dataset.pact === "approve" ? "Budget approved" : "Budget returned"); render(); } catch (err) { toast(err.message); }
  }
});

function sheetInput(t) {
  const r = sheet.rows[Number(t.dataset.i)];
  r[t.dataset.f] = t.type === "checkbox" ? t.checked : t.value;
  if (t.dataset.f === "promotion") {
    const p = $(`[data-i="${t.dataset.i}"][data-f="promotion_pct"]`);
    if (p) { p.disabled = !t.checked; if (t.checked && !Number(p.value)) { p.value = 10; r.promotion_pct = 10; } }
  }
  sheet.changed.add(Number(t.dataset.i));
  refreshSheet();
}

let searchTimer;
document.addEventListener("input", (e) => {
  const el = e.target;
  if (el.dataset.i !== undefined && sheet && route().view === "worksheet") sheetInput(el);
  if (el.id === "ws-q" && state.ws) { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.ws.q = el.value; drawSheet(); }, 200); }
  const ncKey = { "nc-name": "name", "nc-eff": "eff", "nc-total": "total", "nc-flat": "flat", "nc-propose": "propose_by", "nc-approve": "approve_by", "nc-factor": "factor", "nc-pstart": "pstart", "nc-pend": "pend" }[el.id];
  if (ncKey) {
    state.nc[ncKey] = el.id === "nc-total" ? parseAmount(el.value) : el.value;
    if (el.id === "nc-total") amountHint(el, "#nc-total-hint");
    if (el.id === "nc-total" || el.id === "nc-flat") updateNc();
  }
  if (el.id === "total-budget") amountHint(el, "#total-hint");
  if (el.dataset.ncpct) { state.nc.pcts[el.dataset.ncpct] = el.value; updateNc(); }
  if (e.target.id === "emp-q") { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.emp.q = e.target.value; state.emp.page = 1; refreshEmployees(); }, 250); }
});

document.addEventListener("change", async (e) => {
  const t = e.target;
  if (t.dataset.key) { state[t.dataset.key] = t.value; if (GLOBAL_FILTERS.includes(t.dataset.key)) { fillParents(t.dataset.key); reconcileFilters(); } state.page = 1; state.emp.page = 1; state.cases.page = 1; render(); }
  if (t.id === "emp-flagged") { state.emp.flagged = t.checked; state.emp.page = 1; refreshEmployees(); }
  if (t.id === "dimension") { state.dimension = t.value; render(); }
  if (t.dataset.wsf && state.ws) { state.ws[t.dataset.wsf] = t.value; drawSheet(); }
  if (t.id === "nc-cut" || t.id === "nc-factor") { if (t.id === "nc-cut") state.nc.cutoff = t.value; loadNcPreview().catch((err) => toast(err.message)); }
  try {
    if (t.id === "emp-file" && t.files[0]) await previewImport(t.files[0]);
    for (const [id, path, out, word] of [["range-file", "/api/import/ranges", "#range-result", "pay ranges"], ["history-file", "/api/import/history", "#history-result", "history rows"]]) {
      if (t.id === id && t.files[0]) {
        const body = new FormData();
        body.append("file", t.files[0]);
        const r = await api(path, { method: "POST", body });
        $(out).textContent = `${r.imported} ${word} imported.`;
      }
    }
  } catch (err) { const box = t.id === "emp-file" ? $("#mapping") : t.id === "range-file" ? $("#range-result") : $("#history-result"); if (box) box.textContent = err.message; }
});

const tip = $("#tip");
document.addEventListener("mousemove", (e) => {
  const el = e.target.closest?.("[data-tip]");
  if (!el) { tip.hidden = true; return; }
  tip.textContent = el.getAttribute("data-tip");
  tip.hidden = false;
  const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = `${Math.min(window.innerWidth - w - 8, e.clientX + pad)}px`;
  tip.style.top = `${Math.max(8, e.clientY - h - pad)}px`;
});
document.addEventListener("scroll", () => { tip.hidden = true; }, true);

start();

const READY = { done: { cls: "ok", icon: "✓", label: "Done" }, attention: { cls: "warning", icon: "!", label: "Needs attention" }, missing: { cls: "breach", icon: "✕", label: "Missing" } };

async function readinessView() {
  const d = await api("/api/readiness");
  const done = d.items.filter((i) => i.status === "done").length;
  const areas = [...new Set(d.items.map((i) => i.area))];
  const rowList = (rows) => rows.length ? `<dl class="readyrows">${rows.map((r) => `<dt>${r.link ? `<a href="${esc(r.link)}">${esc(r.label)}</a>` : esc(r.label)}</dt><dd>${esc(r.value)}${r.people ? ` <span class="muted">${fmt(r.people)} people</span>` : ""}</dd>`).join("")}</dl>` : "";
  return `<section class="lede"><p class="lede-text"><strong>${done} of ${d.items.length}</strong> checks are complete. Analysis runs on what is here now. Anything estimated is labelled on screen.</p></section>
    ${areas.map((a) => `<section class="block"><h2>${esc(a)}</h2><ul class="ready">${d.items.filter((i) => i.area === a).map((i) => `<li>
      <span class="sw ${READY[i.status].cls}" aria-hidden="true">${READY[i.status].icon}</span>
      <div><div class="toolbar"><div><b>${esc(i.title)}</b> <span class="cat">${READY[i.status].label}</span></div>${i.action && i.status !== "done" ? `<a class="btn small" href="${esc(i.action[1])}">${esc(i.action[0])}</a>` : ""}</div>
      <p class="muted">${esc(i.detail)}</p>${rowList(i.rows)}</div></li>`).join("")}</ul></section>`).join("")}`;
}

function levelOptions(f, chosen, disabled) {
  return `<select data-factor="${f.key}" ${disabled ? "disabled" : ""} aria-label="${esc(f.name)}"><option value="">Not scored</option>${f.levels.map((l, i) =>
    `<option value="${i + 1}" ${chosen === i + 1 ? "selected" : ""}>${i + 1}. ${esc(l)} (${f.points[i]} pts)</option>`).join("")}</select>`;
}

function scoreFromForm(fw) {
  let total = 0, complete = true;
  fw.factors.forEach((f) => { const v = Number($(`[data-factor="${f.key}"]`)?.value); if (v) total += f.points[v - 1]; else complete = false; });
  return complete ? total : null;
}

const gradeFor = (pts, fw) => (pts == null ? null : (fw.grades.find((g) => pts >= g.min && pts <= g.max) || fw.grades[fw.grades.length - 1]).grade);

async function rolesView() {
  const d = await api("/api/roles");
  const s = state.roles, fw = d.framework;
  const fns = [...new Set(d.rows.map((r) => r.function))].sort();
  const q = s.q.trim().toLowerCase();
  const rows = d.rows.filter((r) => (!q || r.role.toLowerCase().includes(q)) && (!s.fn || r.function === s.fn)
    && (!s.show || (s.show === "missing" ? r.missing.length : s.show === "mismatch" ? r.mismatch : r.status === "evaluated")));
  const mism = d.rows.filter((r) => r.mismatch).length;
  const figures = [["Roles in your data", fmt(d.rows.length)], ["Scored", `${d.evaluated} <small>${Math.round((100 * d.headcount_covered) / Math.max(1, d.headcount))}% of people</small>`],
    ["Grade differs from points", fmt(mism)], ["Missing a job description", fmt(d.rows.filter((r) => r.missing.includes("Job description")).length)]];
  const showLabel = { missing: "Needs input", mismatch: "Grade differs", evaluated: "Scored" };
  const bar = countBar({ noun: "role", total: rows.length, all: d.rows.length, clear: "roles",
    filters: [...(s.q.trim() ? [`Search: “${s.q.trim()}”`] : []), ...(s.fn ? [`Function: ${s.fn}`] : []), ...(s.show ? [`Show: ${showLabel[s.show]}`] : [])],
    notes: rows.length ? [`They cover ${plural(rows.reduce((t, r) => t + r.headcount, 0), "person", "people")}.`] : [] });
  const list = rows.length ? table(["Role", "Function", "People", "Countries", "Grade now", "Points", "Points suggest", "Still needed"], rows.map((r) => [
    `<a href="#/role/${encodeURIComponent(r.role)}">${esc(r.role)}</a>`, esc(r.function), fmt(r.headcount), `<span data-v="${r.countries.length}" title="${esc(r.countries.join(", "))}">${r.countries.length}</span>`,
    esc(r.grades.join(", ")), r.points ?? "–",
    r.suggested_grade ? (r.mismatch ? `<span class="row"><span class="sw warning" aria-hidden="true">!</span>${esc(r.suggested_grade)}</span>` : esc(r.suggested_grade)) : "–",
    r.missing.length ? `<span class="muted">${esc(r.missing.join(", "))}</span>` : "Complete"]), [2, 3, 5], "", (i) => `class="click" data-href="#/role/${encodeURIComponent(rows[i].role)}"`)
    : empty("No roles match. Clear the search or filters.");
  const shows = [["", "All"], ["missing", "Needs input"], ["mismatch", "Grade differs"], ["evaluated", "Scored"]];
  const method = `<details class="method"><summary>How role worth is scored</summary>
    <p class="sub">Each factor has six levels. A role's worth is the sum of its points. Grade bands widen as points rise, so each grade is about 40% more points than the one below, in line with how pay steps up.</p>
    ${table(["Factor", ...[1, 2, 3, 4, 5, 6].map((l) => `Level ${l}`)], fw.factors.map((f) => [esc(f.name), ...f.points.map(String)]), 1, "nosort")}
    ${table(["Grade", "Points from", "Points to", "Range width around the midpoint"], fw.grades.map((g) => [esc(g.grade), g.min, g.max >= 10000 ? "and above" : g.max, `±${Math.round(g.spread * 100)}%`]), 1, "nosort")}</details>`;
  const importer = d.can_edit ? `<section class="block"><h2>Score roles in bulk</h2><p class="sub">One row per role: role, function, jd, overview, then a level from 1 to 6 for each factor (${fw.factors.map((f) => f.key).join(", ")}). Rows replace what is stored for that role. <a href="/api/roles/template.csv">Download the template</a> or <a href="/api/download/role_profiles.csv">download current scores</a> to edit.</p>
    <input type="file" id="roles-file" accept=".csv"><p id="roles-result" class="note"></p></section>` : "";
  return `<dl class="figures">${figures.map(([t, v]) => `<div><dt>${t}</dt><dd>${v}</dd></div>`).join("")}</dl>
    <section class="block"><div class="toolbar"><div class="controls"><label>Search<input type="search" id="roles-q" value="${esc(s.q)}" placeholder="Role title"></label>
      <label>Function<select id="roles-fn"><option value="">All</option>${fns.map((f) => `<option ${s.fn === f ? "selected" : ""}>${esc(f)}</option>`).join("")}</select></label></div>
      <div class="seg" role="group" aria-label="Show">${shows.map(([k, l]) => `<button type="button" data-rshow="${k}" class="${s.show === k ? "on" : ""}" aria-pressed="${s.show === k}">${l}</button>`).join("")}</div></div>
      <p class="sub">A role is a job title in your employee data. Scoring it tells PayLens what the job is worth, independent of what the person in it is paid. Unscored roles use the midpoint of their current grade.</p>${bar}${list}${method}</section>${importer}`;
}

after.roles = () => {
  let timer;
  $("#roles-q")?.addEventListener("input", (e) => { clearTimeout(timer); timer = setTimeout(async () => { state.roles.q = e.target.value; await render(); const el = $("#roles-q"); el?.focus(); el?.setSelectionRange(el.value.length, el.value.length); }, 250); });
  $("#roles-fn")?.addEventListener("change", (e) => { state.roles.fn = e.target.value; render(); });
  $("#roles-file")?.addEventListener("change", async (e) => {
    const form = new FormData();
    form.append("file", e.target.files[0]);
    try { const r = await api("/api/import/roles", { method: "POST", body: form }); $("#roles-result").textContent = `${r.imported} roles saved.`; setTimeout(render, 900); }
    catch (err) { $("#roles-result").innerHTML = `<span class="error">${esc(err.message)}</span>`; }
  });
};

async function roleView(name) {
  const d = await api(`/api/role?name=${encodeURIComponent(name)}`);
  const p = d.profile, fw = d.framework, ed = d.can_edit;
  state.roleData = d;
  $("#title").textContent = name;
  $("#subtitle").textContent = `${p.function || ""}. ${fmt(d.headcount)} ${d.headcount === 1 ? "person" : "people"} in ${d.grades.join(", ")}.`;
  const factors = fw.factors.map((f) => `<label class="factor"><span>${esc(f.name)}</span>${levelOptions(f, (p.scores || {})[f.key], !ed)}</label>`).join("");
  const spread = table(["Country", "Grade", "People", "Median fixed pay", "Pay line at these points"], d.spread.map((s) => [
    esc(s.country), esc(s.grade), s.n, s.median == null ? '<span class="muted">Too few</span>' : money(s.median, s.currency), s.model_pay == null ? "–" : money(s.model_pay, s.currency)]), 2);
  return `<p><a href="#/roles">Back to roles</a></p>
    <div class="grid2 wide-left"><section class="block"><h2>Role worth</h2><p class="sub">Pick the level that best describes the job, not the person doing it.${ed ? "" : " Only the rewards team can change scores."}</p>
      <div class="factors">${factors}</div>
      <div class="scorebox" id="scorebox" aria-live="polite"></div></section>
    <section class="block"><h2>Evidence</h2><p class="sub">Kept with the score so anyone reviewing it can see why.</p>
      <label class="stack">Job description<textarea id="role-jd" rows="7" maxlength="8000" ${ed ? "" : "readonly"}>${esc(p.jd || "")}</textarea></label>
      <label class="stack">Profile overview<textarea id="role-ov" rows="4" maxlength="4000" ${ed ? "" : "readonly"} placeholder="Typical background, qualifications, reporting line">${esc(p.overview || "")}</textarea></label>
      ${ed ? `<div class="toolbar"><span class="muted" id="role-saved">${p.evaluated_by ? `Last saved by ${esc(p.evaluated_by)}, ${esc(p.updated_at || "")} UTC` : "Not saved yet"}</span><button type="button" class="btn primary" id="save-role">Save role</button></div>` : ""}</section></div>
    <section class="block"><h2>Who holds this role</h2><p class="sub">The pay line column shows what PayLens predicts for this role's points in each country, using the average mix of function and location there.</p>
      ${countBar({ noun: "person", nouns: "people", total: d.headcount, filterable: false, notes: [`Split into ${plural(d.spread.length, "country and grade group")} below.`] })}${spread}</section>`;
}

after.role = (name) => {
  const d = state.roleData, fw = d.framework, grades = d.grades;
  {
    const show = () => {
      const pts = scoreFromForm(fw), g = gradeFor(pts, fw);
      const box = $("#scorebox");
      if (!box) return;
      box.innerHTML = pts == null ? `<p class="muted">Score all six factors to see the points and the grade they suggest.</p>`
        : `<div class="figures compact"><div><dt>Points</dt><dd>${pts}</dd></div><div><dt>Grade the points suggest</dt><dd>${esc(g)}</dd></div><div><dt>Grade today</dt><dd>${esc(grades.join(", "))}</dd></div></div>
          ${grades.length === 1 && grades[0] === g ? `<p class="note">The current grade matches the role's worth.</p>` : `<p class="note warn">The points suggest ${esc(g)}. Check whether the role is graded wrongly or the scores need another look.</p>`}`;
    };
    $$("[data-factor]").forEach((s) => s.addEventListener("change", show));
    show();
    $("#save-role")?.addEventListener("click", async () => {
      const scores = {};
      $$("[data-factor]").forEach((s) => { if (s.value) scores[s.dataset.factor] = Number(s.value); });
      try {
        const r = await api(`/api/role?name=${encodeURIComponent(name)}`, { method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ function: d.profile.function || "", jd: $("#role-jd").value, overview: $("#role-ov").value, scores }) });
        $("#role-saved").textContent = r.points == null ? "Saved. Score every factor to give the role a worth." : `Saved: ${r.points} points, ${r.suggested_grade}.`;
      } catch (err) { $("#role-saved").innerHTML = `<span class="error">${esc(err.message)}</span>`; }
    });
  }
};

function payChart(d) {
  const W = 1080, H = 400, L = 64, R = 1064, T = 18, B = 352, cur = d.currency;
  const xs = [90, 900], pays = [...d.dots.map((p) => p.fixed), ...d.structure.flatMap((s) => [s.model.min, s.model.max, s.uploaded?.max || s.model.max, s.uploaded?.min || s.model.min])];
  const lo = Math.min(...pays) * 0.88, hi = Math.max(...pays) * 1.08;
  const x = (v) => L + ((Math.log(v) - Math.log(xs[0])) / (Math.log(xs[1]) - Math.log(xs[0]))) * (R - L);
  const y = (v) => B - ((Math.log(v) - Math.log(lo)) / (Math.log(hi) - Math.log(lo))) * (B - T);
  let s = "";
  const ticks = [];
  for (let k = Math.floor(Math.log10(lo)); k <= Math.ceil(Math.log10(hi)); k++) [1, 2, 5].forEach((m) => { const v = m * 10 ** k; if (v >= lo && v <= hi) ticks.push(v); });
  ticks.forEach((v) => { s += `<line x1="${L}" x2="${R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="#E7EBF0"/><text x="${L - 8}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${esc(compact(v, cur))}</text>`; });
  d.grades.forEach((g) => {
    const st = d.structure.find((r) => r.grade === g.grade), x0 = x(Math.max(xs[0], g.min || xs[0])), x1 = x(Math.min(xs[1], g.max));
    s += `<rect x="${(x0 + 1).toFixed(1)}" y="${y(st.model.max).toFixed(1)}" width="${(x1 - x0 - 2).toFixed(1)}" height="${(y(st.model.min) - y(st.model.max)).toFixed(1)}" fill="#E8EBFA" data-tip="${esc(`${g.grade} modelled range: ${compact(st.model.min, cur)} to ${compact(st.model.max, cur)}, mid ${compact(st.model.mid, cur)}`)}"/>`;
    s += `<text x="${((x0 + x1) / 2).toFixed(1)}" y="${B + 34}" text-anchor="middle" class="strong">${esc(g.grade)}</text>`;
    if (st.uploaded) s += `<line x1="${(x0 + 6).toFixed(1)}" x2="${(x1 - 6).toFixed(1)}" y1="${y(st.uploaded.mid).toFixed(1)}" y2="${y(st.uploaded.mid).toFixed(1)}" stroke="#F47230" stroke-width="2.5" stroke-dasharray="6 4" data-tip="${esc(`${g.grade} uploaded midpoint ${compact(st.uploaded.mid, cur)}, ${st.gap > 0 ? "+" : ""}${st.gap}% vs the pay line`)}"/>`;
  });
  [100, 150, 200, 300, 400, 600, 800].forEach((v) => { s += `<text x="${x(v).toFixed(1)}" y="${B + 16}" text-anchor="middle">${v}</text>`; });
  d.dots.forEach((p, i) => {
    const jitter = p.evaluated ? 1 : 1 + (((i * 37) % 21) - 10) / 250;
    const cx = x(Math.min(xs[1], Math.max(xs[0], p.points * jitter))), cy = y(p.fixed);
    const tip = `${p.emp_id ? p.emp_id + ", " : ""}${p.grade} ${p.function}: ${p.points} points${p.evaluated ? "" : " (estimated from grade)"}, pays ${compact(p.fixed, cur)}${p.z != null ? `, ${p.z > 0 ? "+" : ""}${p.z} standard errors from the line` : ""}`;
    s += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="3.5" fill="${p.evaluated ? "#257DE0" : "#A9B2BE"}" fill-opacity="0.65" data-tip="${esc(tip)}"/>`;
  });
  s += `<polyline points="${d.line.filter((l) => l.points >= xs[0] && l.points <= xs[1]).map((l) => `${x(l.points).toFixed(1)},${y(l.pay).toFixed(1)}`).join(" ")}" fill="none" stroke="#2D3FBF" stroke-width="2.5"/>`;
  s += `<text x="${(L + R) / 2}" y="${H - 2}" text-anchor="middle">Role worth, points</text>`;
  const legend = [["dot", "#257DE0", "Person in a scored role"], ["dot", "#A9B2BE", "Points estimated from grade"], ["line", "#2D3FBF", "Pay line"], ["box", "#E8EBFA", "Modelled range"], ["dash", "#F47230", "Uploaded midpoint"]];
  return `<div class="legend">${legend.map(([k, c, l]) => `<span><svg width="18" height="10" aria-hidden="true">${k === "dot" ? `<circle cx="9" cy="5" r="4" fill="${c}"/>` : k === "box" ? `<rect width="18" height="10" fill="${c}"/>` : `<line x1="0" x2="18" y1="5" y2="5" stroke="${c}" stroke-width="2.5" ${k === "dash" ? 'stroke-dasharray="5 3"' : ""}/>`}</svg>${l}</span>`).join("")}</div>
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Fixed pay against role points for ${esc(d.country)}, with the fitted pay line and grade ranges">${s}</svg>`;
}

async function payModelView() {
  const d = await api(`/api/paymodel?country=${encodeURIComponent(state.pmCountry)}`);
  state.pmCountry = d.country;
  const countries = table(["Country", "People", "Fit, R²", "Typical error", "Pay for +10% points", "Ranges in use", "Uploaded mids off the line", "Warnings"], d.countries.map((c) => c.fitted ? [
    `<button type="button" class="btn ghost small" data-pmc="${esc(c.country)}" aria-pressed="${c.country === d.country}">${c.country === d.country ? "✓ " : ""}${esc(c.country)}</button>`,
    fmt(c.n), c.r2.toFixed(2), `±${Math.round(100 * (Math.exp(c.sd) - 1))}%`, `+${c.per_10pct_points}%`, c.ranges === "uploaded" ? "Uploaded" : "Modelled",
    c.ranges === "uploaded" ? (c.disagreements ? `<span class="row"><span class="sw warning" aria-hidden="true">!</span>${c.disagreements}</span>` : "0") : "–",
    c.warnings.length ? `<span class="muted">${esc(c.warnings.join("; "))}</span>` : "None"] : [esc(c.country), fmt(c.n), "–", "–", "–", "None", "–", "Not fitted: too few people"]), 1);
  const fitted = d.countries.filter((c) => c.fitted).length;
  const cbar = countBar({ noun: "country", nouns: "countries", total: d.countries.length, filterable: false,
    notes: [`${fmt(fitted)} ${fitted === 1 ? "has" : "have"} a fitted pay line. ${fmt(d.countries.reduce((s, c) => s + c.n, 0))} people in total.`] });
  if (!d.detail) return `<section class="block">${cbar}${countries}</section>`;
  const x = d.detail, cur = x.currency, s = x.summary;
  const prem = (rows, label) => table([label, "Pay difference"], rows.map((r) => [esc(r.name), r.base ? '<span class="muted">Reference</span>' : `${r.premium > 0 ? "+" : ""}${r.premium.toFixed(1)}%`]), 1);
  const structure = table(["Grade", "Points mid", "People", `Modelled min, ${esc(cur)}`, "Modelled mid", "Modelled max", "Uploaded mid", "Uploaded vs line", "Range used"], x.structure.map((r) => [
    esc(r.grade), r.points, r.people, nf(cur).format(r.model.min), nf(cur).format(r.model.mid), nf(cur).format(r.model.max),
    r.uploaded ? nf(cur).format(r.uploaded.mid) : "–",
    r.gap == null ? "–" : Math.abs(r.gap) > x.gap_limit ? `<span class="row"><span class="sw warning" aria-hidden="true">!</span>${r.gap > 0 ? "+" : ""}${r.gap}%</span>` : `${r.gap > 0 ? "+" : ""}${r.gap}%`,
    r.uploaded ? "Uploaded" : "Modelled"]), 1);
  return `<section class="block"><h2>Pay line by country</h2><p class="sub">For each country PayLens fits log fixed pay against log role points, function and location, after trimming people more than 2.5 typical errors off the line. R² is the share of pay differences the line explains. Pick a country to see its detail.</p>${cbar}${countries}</section>
    <section class="block"><div class="toolbar"><h2>${esc(x.country)}</h2><span class="muted">${s.used} of ${s.n} people used${s.outliers ? `, ${s.outliers} trimmed as outliers` : ""}. ${s.estimated_points} have points estimated from their grade.</span></div>
      <p class="sentence">The line explains <strong>${Math.round(s.r2 * 100)}%</strong> of pay differences. A role worth 10% more points pays about <strong>${s.per_10pct_points}%</strong> more. Most people sit within <strong>±${Math.round(100 * (Math.exp(s.sd) - 1))}%</strong> of the line.</p>
      ${payChart(x)}<p class="note">Both axes use a log scale, so equal distances are equal percentages. Hover a dot or a range for detail.</p></section>
    <section class="block"><h2>Grade structure</h2><p class="sub">Modelled ranges put the midpoint on the pay line at each grade's points midpoint, with the range width set by the grade band. Uploaded ranges are your policy and always win. Differences over ${x.gap_limit}% are marked.</p>${structure}</section>
    <div class="grid2"><section class="block"><h2>Function differences</h2><p class="sub">Pay for the same points, against ${esc(s.function_premiums[0].name)}.</p>${prem(s.function_premiums, "Function")}</section>
      <section class="block"><h2>Location differences</h2><p class="sub">Pay for the same points, against ${esc(s.location_premiums[0].name)}.</p>${prem(s.location_premiums, "Location")}</section></div>`;
}

const STAGE_STEPS = [["Plan", null], ["Propose", "propose_by"], ["Review and approve", "approve_by"], ["Apply", null], ["Done", "effective"]];
const KIND_LABEL = { salary_review: "Salary review", bonus: "Bonus", lti: "Long-term incentive" };

function stageTrack(c) {
  const at = STAGE_STEPS.findIndex(([s]) => s === c.stage);
  return `<ol class="stages" aria-label="Cycle stage: ${esc(c.stage)}">${STAGE_STEPS.map(([s, key], i) => {
    const when = key === "effective" ? c.effective_date : key ? c.stages?.[key] : null;
    const label = key === "effective" ? (c.kind === "salary_review" ? "Takes effect" : c.kind === "bonus" ? "Paid" : "Granted") : key ? "Due" : "";
    return `<li class="${i < at ? "done" : i === at ? "now" : ""}"${i === at ? ' aria-current="step"' : ""}><span class="dot" aria-hidden="true"></span><b>${esc(s)}</b>${when ? `<small>${label} ${dateText(when)}</small>` : ""}</li>`;
  }).join("")}</ol>`;
}

const kindBadge = (k) => `<span class="kind ${esc(k)}">${esc(KIND_LABEL[k] || k)}</span>`;

async function homeView() {
  const d = await api(`/api/home?currency=${encodeURIComponent(state.currency)}`);
  const cur = d.currency, admin = role() === "admin";
  $("#subtitle").textContent = admin ? "Your pay cycles, what is waiting for a decision, and whether pay stays compliant." : "Whether pay in your scope is compliant and healthy.";
  const cycles = admin ? (d.cycles.length ? d.cycles.map((c) => {
    const s = c.by_status, stat = c.statutory;
    const lines = [];
    if (c.status !== "draft") lines.push(`${fmt(s.submitted)} of ${fmt(c.pools)} budgets submitted, ${fmt(s.approved)} approved.`);
    if (c.overdue.length) lines.push(`<span class="error">${plural(c.overdue.length, "budget")} past the proposal deadline: ${esc([...new Set(c.overdue.map((o) => o.owner || "unassigned"))].join(", "))}.</span>`);
    if (stat && stat.people) lines.push(`<span class="${stat.state === "approved" ? "" : "warn-text"}">${plural(stat.people, "person", "people")} need a statutory top-up, ${compact(stat.total, cur)} in total. Compliance budget ${stat.state === "approved" ? "approved" : stat.state === "changed" ? "needs re-approval" : "waiting for approval"}.</span>`);
    return `<article class="cycle-card"><div class="toolbar"><div class="row"><h3>${esc(c.name)}</h3>${kindBadge(c.kind)}</div><a class="btn small" href="#/merit" data-opencycle="${c.id}">Open cycle</a></div>
      ${stageTrack(c)}<dl class="figures compact"><div><dt>Budget, ${esc(cur)}</dt><dd>${compact(c.budget, cur)}</dd></div><div><dt>Proposed</dt><dd>${compact(c.spent, cur)} <small>${c.used_pct}%</small></dd></div></dl>
      ${budgetBar(c.spent, c.budget)}${lines.length ? `<p class="note">${lines.join(" ")}</p>` : ""}</article>`;
  }).join("") : empty("No cycle in progress. Start one from Pay cycles.")) : "";
  const groups = Object.values(d.approvals.reduce((m, a) => { const k = `${a.cycle_id}|${a.function}`; (m[k] ||= []).push(a); return m; }, {}));
  const approvalLine = (g) => {
    const a = g[0], link = (x) => `<a href="#/worksheet/${x.cycle_id}/${encodeURIComponent(x.country)}/${encodeURIComponent(x.function)}">${esc(x.country)}</a>`;
    if (g.length === 1) return `<a href="#/worksheet/${a.cycle_id}/${encodeURIComponent(a.country)}/${encodeURIComponent(a.function)}">${esc(a.function)}, ${esc(a.country)}</a> submitted by ${esc(a.owner || "–")} for ${esc(a.cycle)}. ${money(a.spent, a.currency)} proposed, ${a.used_pct}% of budget.`;
    return `${esc(a.owner || "–")} submitted ${g.length} ${esc(a.function)} budgets for ${esc(a.cycle)}, using ${Math.min(...g.map((x) => x.used_pct))}% to ${Math.max(...g.map((x) => x.used_pct))}% of budget: ${g.map(link).join(", ")}.`;
  };
  const waiting = admin ? [...groups.map((g) => `<li><span class="sw warning" aria-hidden="true">!</span><div>${approvalLine(g)}</div></li>`),
    ...(d.requests_pending ? [`<li><span class="sw warning" aria-hidden="true">!</span><div><a href="#/requests">${plural(d.requests_pending, "off-cycle request")}</a> waiting for a decision.</div></li>`] : [])] : [];
  const comp = d.compliance;
  const upcoming = comp.upcoming.length ? table(["Country", "Rule", "From", "New rate", "People it would affect"], comp.upcoming.map((u) => [esc(u.country), esc(u.rule), dateText(u.from), `${plain(u.amount)} ${esc(u.unit)}`, u.affected ? `<strong>${fmt(u.affected)}</strong>` : "0"]), 4)
    : empty("No announced rate changes in the next 12 months.");
  const h = d.health;
  return `${admin ? `<section class="block"><h2>Cycles in progress</h2><p class="sub">Salary reviews, bonuses and long-term incentives that have not been applied yet.</p><div class="cycle-cards">${cycles}</div></section>
    <section class="block"><h2>Waiting for you</h2>${waiting.length ? `<ul class="checks">${waiting.join("")}</ul>` : empty("Nothing needs a decision right now.")}</section>` : ""}
    <section class="block"><div class="toolbar"><h2>Guardrails</h2><a class="btn small" href="#/compliance">Open compliance</a></div>
      <p class="sentence"><strong>${fmt(comp.today)}</strong> ${comp.today === 1 ? "person is" : "people are"} below a minimum wage today.${comp.next_effective ? ` At current pay, <strong>${fmt(comp.at_next)}</strong> would be on ${dateText(comp.next_effective)}, when the next salary review takes effect. The review tops them up from the compliance budget.` : ""}</p>
      <h3 class="note">Announced minimum wage changes</h3>${upcoming}</section>
    <section class="block"><h2>Pay health</h2><dl class="figures"><div><dt>People</dt><dd>${fmt(h.people)}</dd></div><div><dt>Average compa-ratio</dt><dd>${h.avg_compa == null ? "–" : ratio(h.avg_compa)}</dd></div>
      <div><dt>Below range minimum</dt><dd>${fmt(h.below_min)}</dd></div><div><dt>Above range maximum</dt><dd>${fmt(h.above_max)}</dd></div><div><dt>People with cases</dt><dd><a href="#/cases">${fmt(h.with_cases)}</a></dd></div></dl></section>
    ${admin && d.recent?.length ? `<section class="block"><h2>Recently applied</h2>${table(["Cycle", "Type", "Effective"], d.recent.map((c) => [`<a href="#/merit" data-opencycle="${c.id}">${esc(c.name)}</a>`, esc(KIND_LABEL[c.kind]), dateText(c.effective_date)]))}</section>` : ""}`;
}

async function calibrationView() {
  const list = (await api("/api/cycles")).filter((c) => c.status !== "draft");
  if (!list.length) return `<section class="block">${empty("Calibration needs a cycle that is open or done. Open a cycle first.")}</section>`;
  if (!list.some((c) => c.id === state.cycleId)) state.cycleId = (list.find((c) => c.status === "open") || list[0]).id;
  const d = await api(`/api/cycles/${state.cycleId}/calibration`);
  const award = d.cycle.kind !== "salary_review", unit = d.unit;
  $("#subtitle").textContent = "Check that proposals treat people consistently across functions before you approve them.";
  const cell = (c) => c.n ? `<span class="cal"><strong>${pct(c.avg, award ? 0 : 2)}</strong><small>guide ${pct(c.guide, award ? 0 : 2)}, ${plural(c.n, "person", "people")}</small></span>` : `<span class="muted">–</span>`;
  const grid = table(["Rating", ...d.labels.map((l) => award ? "All" : `Compa ${esc(l)}`)], d.grid.map((r) => [`<strong>${r.rating}</strong>`, ...r.cells.map(cell)]), 1, "matrix");
  const maxAvg = Math.max(...d.functions.map((f) => f.avg), 1);
  const funcs = d.functions.length ? table(["Function", "People", `Average, ${unit}`, "Rating 5", "Rating 4", "Rating 3", "Rating 2", "Rating 1"],
    d.functions.map((f) => [esc(f.function), fmt(f.n), `<span class="minicell">${miniBar(f.avg, maxAvg * 1.1)}${pct(f.avg, award ? 0 : 2)}</span>`,
      ...["5", "4", "3", "2", "1"].map((r) => f.by_rating[r] == null ? `<span class="muted">–</span>` : pct(f.by_rating[r], award ? 0 : 2))]), 2) : empty("No proposals yet.");
  const out = d.outliers.length ? table(["Employee", "Function", "Country", "Grade", "Rating", "Proposed", "Guideline", "Difference", "Comment"],
    d.outliers.map((o) => [empLink(o.emp_id, o.name), esc(o.function), esc(o.country), esc(o.grade), o.rating ?? "–", pct(o.pct, award ? 0 : 2), pct(o.guideline, award ? 0 : 2),
      `<span class="${o.diff > 0 ? "warn-text" : "error"}">${o.diff > 0 ? "+" : ""}${o.diff.toFixed(award ? 0 : 2)} pts</span>`, o.comment ? esc(o.comment) : `<span class="muted">No comment</span>`]), 6)
    : empty(`Every proposal is within ${d.limit} points of its guideline.`);
  return `<section class="block"><div class="toolbar"><div class="row"><h2>${esc(d.cycle.name)}</h2>${kindBadge(d.cycle.kind)}</div>${list.length > 1 ? cycleSelect(list) : ""}</div>
      <p class="sub">Average proposed ${award ? "payout" : "increase"} against the guideline, by rating${award ? "" : " and position in range"}. Higher ratings should get more. ${award ? "" : "People low in their range should get more than people high in it."}</p>${grid}</section>
    <section class="block"><h2>By function</h2><p class="sub">Two functions giving very different amounts to the same rating is worth a conversation.</p>${funcs}</section>
    <section class="block"><h2>Outliers</h2><p class="sub">Proposals more than ${d.limit} points from their guideline. Check that each has a reason.</p>
      ${d.outliers.length ? countBar({ noun: "outlier", total: d.outliers.length, filterable: false, notes: [`${fmt(d.outliers.filter((o) => o.comment).length)} have a comment.`] }) : ""}${out}</section>`;
}
after.calibration = () => $("#cycle-pick")?.addEventListener("change", (e) => { state.cycleId = Number(e.target.value); render(); });

const REQ_STATUS = [["pending", "Waiting"], ["approved", "Approved"], ["rejected", "Rejected"], ["", "All"]];

async function requestsView(...args) {
  state.req ||= { status: "pending", open: null };
  const prefill = args[0] === "new" ? decodeURIComponent(args[1] || "") : null;
  const d = await api(`/api/requests?status=${state.req.status}`);
  const admin = d.can_decide;
  $("#subtitle").textContent = admin ? "Promotions, market adjustments and retention raises outside the annual review. Each one is checked against statutory minimums before you can approve it."
    : "Ask the rewards team for a promotion, market adjustment or retention raise outside the annual review.";
  const seg = `<div class="seg" role="group" aria-label="Status">${REQ_STATUS.map(([k, l]) => `<button type="button" data-rstatus="${k}" class="${state.req.status === k ? "on" : ""}" aria-pressed="${state.req.status === k}">${l}${k ? ` <span class="muted">${d.counts[k]}</span>` : ""}</button>`).join("")}</div>`;
  const rows = d.rows.map((r) => {
    const issues = r.issues.length ? `<ul class="issues">${r.issues.map((i) => `<li class="${i.blocking ? "error" : "warn-text"}">${i.blocking ? "Blocked. " : ""}${esc(i.text)}</li>`).join("")}</ul>` : "";
    const decide = admin && r.status === "pending" ? `<div class="decide" data-req="${r.id}"><label>Note<input type="text" data-rnote="${r.id}" placeholder="Required to reject" maxlength="300"></label>
        <span class="row"><button type="button" class="btn small primary" data-rdecide="approve" data-rid="${r.id}" ${r.blocked ? "disabled" : ""}>Approve</button><button type="button" class="btn small" data-rdecide="reject" data-rid="${r.id}">Reject</button></span></div>` : "";
    const decided = r.status !== "pending" ? `<p class="muted">${r.status === "approved" ? "Approved" : "Rejected"} by ${esc(r.decided_by || "–")} on ${esc((r.decided_at || "").slice(0, 10))}.${r.decision_note ? ` ${esc(r.decision_note)}` : ""}</p>` : "";
    return `<article class="req ${r.status}"><div class="toolbar"><div class="row">${empLink(r.emp_id, r.name)}<span class="kind">${esc(r.type)}</span><span class="badge ${{ pending: "submitted", approved: "approved", rejected: "returned" }[r.status]}">${{ pending: "Waiting", approved: "Approved", rejected: "Rejected" }[r.status]}</span></div>
        <span class="muted">Raised by ${esc(r.requested_by)} on ${esc((r.requested_at || "").slice(0, 10))}</span></div>
      <dl class="figures compact"><div><dt>Role</dt><dd>${esc(r.function)}, ${esc(r.country)}</dd></div><div><dt>Grade</dt><dd>${esc(r.grade)}${r.new_grade ? ` to ${esc(r.new_grade)}` : ""}</dd></div>
        <div><dt>Increase</dt><dd>${pct(r.pct, 1)}</dd></div><div><dt>Fixed pay</dt><dd>${money(r.fixed, r.currency)} to ${money(r.new_fixed, r.currency)}</dd></div>
        <div><dt>Compa-ratio</dt><dd>${r.compa == null ? "–" : ratio(r.compa)} to ${r.new_compa == null ? "–" : ratio(r.new_compa)}</dd></div><div><dt>From</dt><dd>${dateText(r.effective_date)}</dd></div></dl>
      <p>${esc(r.reason)}</p>${issues}${decided}${decide}</article>`;
  }).join("");
  const form = d.can_raise ? `<section class="block" id="req-new"><h2>Raise a request</h2>
      <div class="form-row"><label>Employee ID or name<input id="rq-emp" value="${esc(prefill || "")}" autocomplete="off" list="rq-list"></label><datalist id="rq-list"></datalist>
        <label>Type<select id="rq-type">${d.types.map((t) => `<option>${esc(t)}</option>`).join("")}</select></label>
        <label>Increase, %<input type="number" id="rq-pct" min="0.1" max="50" step="0.1" value="8"></label><label>Effective<input type="date" id="rq-eff" value="${new Date().toISOString().slice(0, 10)}"></label></div>
      <label class="wide">Reason<textarea id="rq-reason" rows="2" maxlength="600" placeholder="For example: counter-offer from a competitor at 18% more"></textarea></label>
      <p class="note">Promotions move the person up one grade. The rewards team sees whether the new pay meets every statutory minimum and where it lands in the range.</p>
      <p class="error" id="rq-error"></p><button type="button" class="btn primary" id="rq-go">Raise request</button></section>` : "";
  return `${prefill !== null ? form : ""}<section class="block"><div class="toolbar"><div><h2>Requests</h2>${admin ? `<p class="sub">Approved this year: ${compact(d.spend_inr, "INR")} INR a year in added pay.</p>` : ""}</div>
      <div class="row">${seg}${d.can_raise && prefill === null ? `<a class="btn primary" href="#/requests/new/">New request</a>` : ""}</div></div>
      ${countBar({ noun: "request", total: d.total, all: d.all, filters: state.req.status ? [`Status: ${REQ_STATUS.find(([k]) => k === state.req.status)[1]}`] : [], clear: "req" })}
      <div class="reqs">${rows || empty(state.req.status === "pending" ? "Nothing is waiting for a decision." : "No requests here yet.")}</div></section>`;
}

after.requests = () => {
  const emp = $("#rq-emp");
  if (!emp) return;
  let t;
  emp.addEventListener("input", () => { clearTimeout(t); t = setTimeout(async () => {
    if (emp.value.trim().length < 2) return;
    const r = await api(`/api/employees?q=${encodeURIComponent(emp.value.trim())}`);
    $("#rq-list").innerHTML = r.rows.slice(0, 12).map((p) => `<option value="${esc(p.emp_id)}">${esc(p.name)}, ${esc(p.grade)}, ${esc(p.function)}, ${esc(p.country)}</option>`).join("");
  }, 200); });
  $("#rq-go").addEventListener("click", async () => {
    try {
      await send("/api/requests", "POST", { emp_id: emp.value.trim().toUpperCase(), type: $("#rq-type").value, pct: Number($("#rq-pct").value),
        effective_date: $("#rq-eff").value, reason: $("#rq-reason").value });
      toast("Request raised"); state.req.status = "pending"; location.hash = "#/requests";
    } catch (err) { $("#rq-error").textContent = err.message; }
  });
};
