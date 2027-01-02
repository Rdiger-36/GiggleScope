"use strict";
// The settings. Unlike the other views they are not redrawn every two seconds, so nobody loses what was typed.
// This file has the building blocks and the settings that belong to a single view

const ADMIN = document.body.dataset.role === "admin",
  MFA = "mfa" in document.body.dataset,
  WAY = document.body.dataset.way;
const TABS = {
  views: say("Views"),
  services: say("Services"),
  signin: say("Sign-in"),
  accounts: say("Accounts"),
  alerts: say("Alerts"),
  tile: say("Tile"),
  colors: say("Colors"),
  general: say("General"),
  changes: say("Changes"),
  info: say("Info"),
  account: say("My account"),
};
const SAVED = say("Saved, enter again to replace");
// The sections in the list on the left
const SECTIONS = [
  [say("Display"), ["views", "services", "tile", "colors"]],
  [say("Messages"), ["alerts"]],
  [say("Access"), ["signin", "accounts", "account"]],
  [say("System"), ["general", "changes", "info"]],
];
let D = null,
  ME = null,
  LIVE = null,
  INFO = null,
  UPDATE = null,
  FS = null,
  tab = "",
  dirty = new Map(),
  openRow = "",
  note = null,
  every = false; // every: draw fields that are hidden at the moment too, for the search
const unfolded = new Set(); // views whose settings are open

/** A line with a label, any control and a hint. */
const line = (label, control, hint = "") =>
  `<label class="line"><span>${label}</span>${control}${hint ? `<small>${hint}</small>` : ""}</label>`;
/** A line for a setting of the server. Values from the environment are shown but locked. */
function field(name, label, hint = "", options) {
  const s = D.fields[name],
    v = dirty.has(name) ? dirty.get(name) : s.value || (options ? s.default : ""),
    lock = s.locked ? `${say("Set by {0} in the environment", name)}` : hint;
  if (options && !options.some(o => o[0] === v)) options = [[v, v], ...options];
  return line(
    label,
    options
      ? `<select class="in" name="${name}" ${s.locked ? "disabled" : ""}>${options
          .map(([k, t]) => `<option value="${safe(k)}" ${k === v ? "selected" : ""}>${safe(t)}</option>`)
          .join("")}</select>`
      : `<input class="in" name="${name}" value="${safe(v)}" placeholder="${safe(s.default)}" ${s.locked ? "disabled" : ""} autocomplete="off" autocapitalize="none" spellcheck="false">`,
    lock,
  );
}
/** A line for a credential. Its value never comes back from the server. */
const hidden = (name, label, hint = "") => {
  const s = D.secrets[name];
  return line(
    label,
    `<input class="in" type="password" name="${name}" value="${safe(dirty.get(name) || "")}" placeholder="${s.set ? SAVED : ""}" ${s.locked ? "disabled" : ""} autocomplete="new-password">`,
    s.locked ? `${say("Set by {0} in the environment", name)}` : hint,
  );
};
/** A checkbox with an explanation. */
const tick1 = (attr, name, text, on, off) =>
  `<label class="opt${on ? "" : " off"}"><input type="checkbox" ${attr} ${on ? "checked" : ""} ${off ? "disabled" : ""}><b>${name}</b><span></span><small>${text}</small></label>`;
/** The choice of the language, which only this browser remembers. */
const tongue = () =>
  `<section><h2>${say("Language")}</h2>${line(
    say("Language of the page"),
    `<select class="in" data-speak>${Object.entries(LANGUAGES)
      .map(([k, n]) => `<option value="${k}" lang="${k}" ${k === LANG ? "selected" : ""}>${n}</option>`)
      .join("")}</select>`,
    say("Applies to this browser only."),
  )}</section>`;
/** State with a colored dot. */
const dot = (tone, text) => `<span class="dot ${tone}"></span>${text}`;
/** A point in time in words. */
const ago = t => {
  if (!t) return say("never");
  const s = Date.now() / 1000 - t;
  return s < 120 ? say("just now|settings") : say("{0} ago", dur(s));
};
/** Browser and system from the identification of a browser. */
const device = a =>
  [
    [/iPhone/, "iPhone"],
    [/iPad/, "iPad"],
    [/Android/, "Android"],
    [/Mac OS X/, "Mac"],
    [/Windows/, "Windows"],
    [/Linux/, "Linux"],
  ].find(x => x[0].test(a))?.[1] || say("Unknown device");
const browser = a =>
  [
    [/Edg\//, "Edge"],
    [/OPR\//, "Opera"],
    [/Firefox|FxiOS/, "Firefox"],
    [/Chrome|CriOS/, "Chrome"],
    [/Safari/, "Safari"],
  ].find(x => x[0].test(a))?.[1] || "";
/** A list setting as it applies now or was changed. */
const listOf = name => {
  const s = D.fields[name],
    v = dirty.has(name) ? dirty.get(name) || s.default : s.value || s.default;
  return v === "none"
    ? []
    : v
        .split(",")
        .map(x => x.trim())
        .filter(Boolean);
};
const OPT = {
  days: [
    ["1", say("1 day")],
    ["7", say("7 days")],
    ["14", say("14 days")],
    ["30", say("30 days")],
    ["90", say("90 days")],
  ],
  hours: [
    ["1", say("1 hour")],
    ["12", say("12 hours")],
    ["168", say("7 days")],
    ["720", say("30 days")],
  ],
  factor: [
    ["admins", say("Required for admins")],
    ["all", say("Required for everybody")],
    ["optional", say("Optional")],
  ],
  disk: ["80", "85", "90", "95"].map(x => [x, x + " %"]),
  age: ["1", "3", "6", "12", "24", "48"].map(x => [x, x === "1" ? say("1 hour") : say("{0} hours", x)]),
  every: ["60", "300", "900", "3600"].map(x => [x, x === "60" ? say("minute") : x === "3600" ? say("hour") : say("{0} minutes", x / 60)]),
  idle: ["600", "1800", "3600", "14400"].map(x => [
    x,
    x === "3600" ? say("1 hour") : x === "14400" ? say("{0} hours", 4) : say("{0} minutes", x / 60),
  ]),
  cert: [
    ["7", say("7 days|in")],
    ["14", say("14 days|in")],
    ["21", say("21 days|in")],
  ],
  role: [
    ["admin", say("Admin")],
    ["read", say("View only")],
  ],
};
const needMfa = () =>
  D.mfa
    ? ""
    : `<p class="err">${say(
        "Changes here need a sign-in with a second factor. {0}",
        WAY === "local"
          ? say("Set it up in {0}.", `<a href="#settings/account">${say("My account")}</a>`)
          : say("TRUSTED_SECOND_FACTOR in the environment can approve this way of signing in."),
      )}</p>`;
// Channel: [target, fields of the form]
const CHANNEL = {
  "E-Mail": [
    "MAIL_TO",
    () =>
      field("SMTP_SERVER", say("Server"), say("For example smtp.example.com:587, always encrypted.")) +
      field("MAIL_FROM", say("Sender")) +
      field("MAIL_TO", say("Recipient"), say("Several separated by commas.")) +
      hidden("SMTP_USER", say("User name")) +
      hidden("SMTP_PASSWORD", say("Password")),
  ],
  Gotify: ["GOTIFY_URL", () => field("GOTIFY_URL", say("Address")) + hidden("GOTIFY_TOKEN", say("Token of the app"))],
  ntfy: [
    "NTFY_URL",
    () =>
      field("NTFY_URL", say("Address with topic"), say("For example https://ntfy.example.com/server")) +
      hidden("NTFY_TOKEN", say("Token"), say("Only needed for protected topics.")),
  ],
  Telegram: ["TELEGRAM_CHAT", () => field("TELEGRAM_CHAT", say("Chat ID")) + hidden("TELEGRAM_TOKEN", say("Token of the bot"))],
  Webhook: ["", () => hidden("WEBHOOK_URL", say("Address"), say("Discord, Slack, Mattermost or any address that takes JSON."))],
  Apprise: ["APPRISE_URL", () => field("APPRISE_URL", say("Address"), say("Ends with /notify/ and the name of a configuration."))],
};

/** A text to copy with its button. */
const copyBox = text =>
  `<div class="copy"><pre class="codes">${safe(text)}</pre><button type="button" class="mini" data-copy>${say("Copy")}</button></div>`;
/** [address, HTML] of the tile, with a key behind the # if there is one. */
function tileLinks(key = "") {
  const url =
    (D.fields.PUBLIC_URL.value || location.origin).replace(/\/$/, "") +
    "/" +
    (D.fields.TILE_PATH.value || D.fields.TILE_PATH.default) +
    (key && "#key=" + key);
  return [
    url,
    `<iframe src="${url}" title="${safe(D.fields.TILE_TITLE.value || "GiggleScope")}" style="width:100%;height:420px;border:0"></iframe>`,
  ];
}
/** The new key for the tile, shown exactly once. */
const tileKeyBox = key => {
  const [address, frame] = tileLinks(key);
  return `<p>${say("This key is shown only now.")}</p><h3>${say("Key")}</h3>${copyBox(key)}<h3>${say("Address")}</h3>${copyBox(address)}<h3>${say("As HTML")}</h3>${copyBox(frame)}<p>${say("Whoever can open the dashboard can also read a key in the address of the tile.")}</p>`;
};
/** How to get the container of the terminal. GiggleScope cannot start it, it only reads. */
const TERMINAL = `<section><h2>${say("Set up the terminal")}</h2><p class="muted">${say(
  "The terminal runs in a container of its own and signs in to the server through SSH. GiggleScope itself may not start anything, so you add it once on the server.",
)}</p>
<details class="help"><summary>${say("Guide")}</summary><ol class="guide">
<li>${say(
  "Set up with {0}? Then run this on the server, in the folder {1} of GiggleScope:",
  "<code>setup.sh</code>",
  "<code>docker</code>",
)}${copyBox("./setup.sh terminal")}${say(
  "As a stack, for example in Portainer? Then uncomment the block {0} in {1}, enter the user and redeploy the stack.",
  "<code>terminal</code>",
  "<code>stack.yml</code>",
)}</li>
<li>${say("Reload this page, switch on “Terminal” under Views and save.")}</li>
<li>${say(
  "Open the terminal. The first time you choose the passphrase and get a command that allows the key on the server.",
)}</li></ol></details></section>`;
const TILE = {
  cpu: [say("Processor"), say("Usage, temperature, model")],
  mem: [say("Memory"), say("Usage and swap")],
  gpu: [say("Graphics card"), say("Appears only if one was found")],
  rx: [say("Receive"), say("Data rate at the network port")],
  tx: [say("Send"), say("Data rate at the network port")],
  disks: [say("Disk space"), say("The same file systems as in the overview")],
  alerts: [say("Alerts"), say("A line at the bottom as soon as there are any")],
};

// Name: [dark, light, label, hint], the same colors as in tile.css and style.css
const COLORS = {
  accent: ["#338ced", "#257de0", say("Accent color"), say("Buttons, links, selection and bars on every page")],
  cpu: ["#338ced", "#257de0", say("Processor"), ""],
  mem: ["#d95fa0", "#b03083", say("Memory"), ""],
  gpu: ["#008f74", "#00a588", say("Graphics card"), ""],
  rx: ["#9a6ee8", "#7a4fd0", say("Receive"), ""],
  tx: ["#e76624", "#c8500f", say("Send"), ""],
  disk: ["#1f9fb8", "#0e8aa5", say("Disks"), say("Usage and reading")],
  write: ["#e76624", "#c8500f", say("Disks: write"), say("In Performance and History")],
};
const COLORED = {
  tile: [say("Tile"), say("The small page for dashboards")],
  overview: [say("Overview"), say("The charts at the top")],
  performance: [say("Performance"), say("All charts of this view")],
  history: [say("History"), say("All charts of this view")],
};
/** The default of a color, as this device shows it. */
const defaultColor = k => COLORS[k][+matchMedia("(prefers-color-scheme: light)").matches];
/** The chosen colors as {name: color}, without those at their default. */
const chosenColors = () => Object.fromEntries(listOf("COLORS").map(x => x.split("=").map(y => y.trim())));
/** Notes one color, an empty one goes back to the default. */
function setColor(k, color) {
  const now = {...chosenColors(), [k]: color};
  change(
    "COLORS",
    Object.keys(COLORS)
      .filter(x => now[x])
      .map(x => x + "=" + now[x])
      .join(","),
  );
}
/** A line to choose one color. */
function colorField(k) {
  const now = chosenColors()[k],
    lock = D.fields.COLORS.locked;
  return line(
    COLORS[k][2],
    `<span class="color"><input type="color" data-color="${k}" value="${safe(now || defaultColor(k))}" ${lock ? "disabled" : ""}><button type="button" class="mini" data-uncolor="${k}" ${now && !lock ? "" : "hidden"}>${say("Default color")}</button></span>`,
    lock ? say("Set by {0} in the environment", "COLORS") : COLORS[k][3],
  );
}

/** Settings that belong to a single view, shown below it. */
const MORE = {
  services: () => jump("services", say("Connect and change services")),
  storage: () =>
    field("SNAPSHOT_HOURS", say("Alert without a new snapshot after"), "", OPT.age) +
    field(
      "SNAPSHOT_NAMES",
      say("Beginning of the snapshot names"),
      say("Only automatic snapshots count. The default fits sanoid and zfs-auto-snapshot."),
    ) +
    jump("general", say("Choose the file systems of the overview")),
  backups: () =>
    field(
      "BACKUP_REPOS",
      say("Folders with backups"),
      say("As name=path, separated by commas, for example Borg=/mnt/backup/borg. Shows when something last changed there."),
    ) +
    field(
      "BACKUP_TASKS",
      say("Further backup tasks"),
      say("Names of tasks as shown under Tasks, separated by commas. Known backup programs are recognized."),
    ) +
    field("BACKUP_PATHS", say("Commands that count as a backup"), say("A task is a backup if its command contains one of these.")),
  websites: () =>
    field("SITE_DOMAIN", say("Domain"), say("All names of the proxy below this domain are checked.")) +
    field("SITES", say("Further addresses"), say("Separated by commas.")) +
    field("RETIRED_SITES", say("Websites without alerts"), say("Stay visible but raise no alert. Separated by commas.")) +
    field("SITES_EVERY", say("Check every"), "", OPT.every) +
    field("SITES_IP", say("Address of the reverse proxy"), say("The checks connect to it directly, independent of DNS.")),
  alerts: () => jump("alerts", say("Channels, limits and choice of messages")),
  updates: () =>
    field(
      "CVE_LOOKUP",
      say("Look up vulnerabilities"),
      say(
        "Shows the CVE numbers of pending security updates and which of them are being exploited. For this the changelogs of these packages are read from the server of the distribution and a list is downloaded from CISA.",
      ),
      [
        ["on", say("On")],
        ["off", say("Off")],
      ],
    ),
  visits: () =>
    field("AUTH_CONTAINER", say("Container of the login service"), say("Authelia, authentik or Keycloak, for sign-ins with names.")) +
    field("VISIT_DAYS", say("Retention"), "", OPT.days),
  terminal: () => field("TERMINAL_IDLE", say("Disconnect after"), say("Without input or output."), OPT.idle),
};
/** A link to another section of the settings. */
const jump = (to, text) => `<p class="empty"><a href="#settings/${to}">${text}</a></p>`;
/** The settings below a view, folded until somebody needs them. */
const more = id =>
  !MORE[id]
    ? ""
    : id === "services" || id === "alerts"
      ? `<div class="more">${MORE[id]()}</div>`
      : `<details class="more" data-fold="${id}" ${unfolded.has(id) ? "open" : ""}><summary>${say("Settings")}</summary>${MORE[id]()}</details>`;
