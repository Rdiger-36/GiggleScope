"use strict";
// Shared by all views: state, formatting, small building blocks and the request to GiggleScope

const $ = (s, r = document) => r.querySelector(s);
// Parts that are switched on. The menu already leaves out the entries of all others
const PARTS = new Set(document.body.dataset.modules.split(" ")),
  has = p => PARTS.has(p);
// Chosen colors of the charts win over those of the style sheet, light and dark
for (const x of document.body.dataset.colors.split(",").filter(Boolean))
  document.body.style.setProperty("--" + x.split("=")[0], x.split("=")[1]);
const main = $("#main"),
  drawer = $("#drawer"),
  tip = $("#tip"),
  search = $("#q");
/** Makes text safe for HTML. */
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
/** A number in the notation of the language. */
const de = (n, d = 0) => (n ?? 0).toLocaleString(LOCALE, {minimumFractionDigits: d, maximumFractionDigits: d});
/** A percentage. */
const pct = n => (n > 0 && n < 0.1 ? "<" + de(0.1, 1) + " %" : de(n, n < 10 ? 1 : 0) + " %");
/** An amount of data. */
const bytes = b => {
  let i = 0;
  b = b || 0;
  while (b >= 1000 && i < 4) {
    b /= 1000;
    i++;
  }
  return de(b, i && b < 100 ? 1 : 0) + " " + ["B", "KB", "MB", "GB", "TB"][i];
};
/** Bytes per second as a data rate in bits. */
const mbit = b => {
  const m = ((b || 0) * 8) / 1e6;
  return m >= 1000 ? de(m / 1000, 2) + " Gbit/s" : de(m, m < 10 ? 1 : 0) + " Mbit/s";
};
/** Bytes per second. */
const rate = b => bytes(b) + "/s";
/** A long duration. */
const dur = s =>
  s >= 86400
    ? `${say("{0} d {1} h", Math.floor(s / 86400), Math.floor((s % 86400) / 3600))}`
    : s >= 3600
      ? `${say("{0} h {1} min", Math.floor(s / 3600), Math.floor((s % 3600) / 60))}`
      : s >= 60
        ? `${say("{0} min", Math.floor(s / 60))}`
        : `${Math.round(s)} s`;
/** The status text of Docker, which is English to begin with. */
const dockerStatus = s =>
  LANG === "en"
    ? s || ""
    : [
        [/^Up /, say("running for") + " "],
        [/^Restarting.*/, say("keeps restarting")],
        ["Less than a second", say("less than a second")],
        ["About a minute", say("about a minute")],
        ["About an hour", say("about an hour")],
        [/seconds?/, say("seconds")],
        [/minutes?/, say("minutes")],
        [/hours?/, say("hours")],
        [/days?/, say("days")],
        [/weeks?/, say("weeks")],
        [/months?/, say("months")],
        ["(unhealthy)", say("(health check failed)")],
        ["(healthy)", say("(healthy)")],
        ["(health: starting)", say("(health check starting)")],
      ].reduce((t, [a, b]) => t.replace(a, b), s || "");
/** A time of day. */
const clock = (t, sec) =>
  new Date(t * 1000).toLocaleTimeString(LOCALE, {hour: "2-digit", minute: "2-digit", ...(sec ? {second: "2-digit"} : {})});
/** Reads or writes a value in the browser storage. */
const store = (k, v) => {
  try {
    if (v === undefined) return JSON.parse(localStorage.getItem("ls_" + k));
    localStorage.setItem("ls_" + k, JSON.stringify(v));
  } catch {
    return null;
  }
};

let S = null,
  ring = [],
  paused = false,
  lastOk = 0;
let view = "overview",
  sel = null,
  detail = null,
  res = "cpu";
let sort = store("sort") || ["cpu", -1];
if (sort[0] === "gpu" && !has("gpu")) sort = ["cpu", -1];
/** A stored choice, or the first one if there is none or it no longer exists. */
const kept = (key, ...choices) => (choices.includes(store(key)) ? store(key) : choices[0]);
let kind = kept("kind", "all", "container", "system", "kernel"),
  cpuView = kept("cpu", "total", "cores"),
  netView = kept("net", "ports", "docker"),
  nets = null,
  spaceView = kept("space", "chosen", "all"),
  drives = null,
  busyOnly = false,
  hours = 24,
  hist = null,
  pinned = null;
const open = new Set();
/** Fetches from GiggleScope. An expired sign-in causes a redirect, then the page reloads so that the login appears. */
async function api(path) {
  const r = await fetch(path, {redirect: "manual"});
  if (r.type === "opaqueredirect" || r.status === 401) {
    location.reload();
    return new Promise(() => {});
  }
  return r;
}
const VIEWS = {};
const phone = matchMedia("(max-width:760px)");
/** On phones long lists show only their beginning. Returns the rows and the button that belongs below the list. */
function brief(key, rows, n, all) {
  if (!phone.matches || all || rows.length <= n + 2) return [rows.join(""), ""];
  const on = open.has(key);
  return [
    (on ? rows : rows.slice(0, n)).join(""),
    `<button class="all" data-exp="${key}" aria-expanded="${on}">${on ? say("Show less") : `${say("Show all {0}", rows.length)}`}</button>`,
  ];
}
/** One entry of a list. */
const row = (i, extra = "") =>
  `<div class="row"><span class="cut" title="${esc(i.title)}">${
    i.tone ? `<span class="dot ${i.tone}" style="display:inline-block;margin-right:7px"></span>` : ""
  }${esc(i.title)} ${extra}</span><span class="num">${esc(i.right || "")}</span>${
    i.sub ? `<span class="sub cut">${esc(i.sub)}</span>` : ""
  }${i.pct != null ? `<span class="bar" title="${de(i.pct, 1)} %"><i style="width:${Math.min(100, i.pct)}%"></i></span>` : ""}</div>`;
/** A short duration. */
const secs = s =>
  s < 1
    ? "< 1 s"
    : s < 60
      ? `${Math.round(s)} s`
      : s < 3600
        ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`
        : `${say("{0} h {1} min|short", Math.floor(s / 3600), Math.floor((s % 3600) / 60))}`;
/** A date with time, close days in words. */
const when = t => {
  if (!t) return "–";
  const d = new Date(t * 1000),
    n = new Date(S.t * 1000),
    days = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date(n).setHours(0, 0, 0, 0)) / 864e5),
    hm = d.toLocaleTimeString(LOCALE, {hour: "2-digit", minute: "2-digit"});
  return days === 0
    ? hm
    : days === 1
      ? `${say("tomorrow {0}", hm)}`
      : days === -1
        ? `${say("yesterday {0}", hm)}`
        : `${d.toLocaleDateString(LOCALE, {weekday: "short", day: "numeric", month: "numeric"})} ${hm}`;
};
/** A rough duration. */
const span = s =>
  s < 90
    ? say("just now")
    : s < 5400
      ? `${Math.round(s / 60)} min`
      : s < 172800
        ? `${say("{0} h", Math.round(s / 3600))}`
        : `${say("{0} days", Math.round(s / 86400))}`;
/** How long ago something was. */
const since = t => (t ? (S.t - t < 90 ? say("just now") : `${say("{0} ago", span(S.t - t))}`) : "–");
/** The button that opens a log. */
const logBtn = (id, name) =>
  !has("logs") ? "" : `<button class="mini" data-log="${esc(id)}" data-name="${esc(name)}">${say("Log")}</button>`;
/** A line with a colored dot for the state. */
const stateLine = (tone, name, text, right = "", extra = "") =>
  `<div class="row"><span><span class="dot ${tone}" style="display:inline-block;margin-right:7px"></span>${name} ${extra}</span><span class="num">${right}</span>${
    text ? `<span class="sub">${text}</span>` : ""
  }</div>`;
/** A list of properties. */
const facts = l =>
  `<dl class="facts">${l
    .filter(Boolean)
    .map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`)
    .join("")}</dl>`;
/** The caption of a chart. */
const capt = (l, r) => `<div class="cap"><span>${l}</span><span>${r}</span></div>`;
/** The groups with the highest usage of one kind. */
function topList(key, fmt, n = 6, value = x => val(x, key)) {
  const g = S.groups
    .filter(x => value(x) > 0)
    .sort((a, b) => value(b) - value(a))
    .slice(0, n);
  return `<section><h2>${say("Top consumers")}</h2>${
    g.map(x => `<div class="row"><span class="cut">${linkTo(x.id, x.name)}</span><span class="num">${fmt(x)}</span></div>`).join("") ||
    `<p class="empty">${say("None.")}</p>`
  }</section>`;
}
