"use strict";
// Shared by the sign-in and the settings
/** Makes text safe for HTML. */
const safe = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
/** Sends a request. Returns the answer, an error has a text and sometimes the name of the field. */
async function call(method, path, body) {
  let r;
  try {
    r = await fetch(path, {
      method,
      headers: {"X-GiggleScope": "1", ...(body ? {"Content-Type": "application/json"} : {})},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw {error: say("No connection to GiggleScope.")};
  }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw {error: d.error || `${say("GiggleScope answers with HTTP {0}", r.status)}`, field: d.field, code: r.status};
  return d;
}
/** Waits until GiggleScope runs again after a restart. */
async function restarted() {
  await new Promise(f => setTimeout(f, 1800));
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch("/api/gate");
      if (r.ok) return true;
    } catch {
      /* still starting */
    }
    await new Promise(f => setTimeout(f, 700));
  }
  return false;
}
const PART_TEXT = {
  services: [say("Services"), say("Playbacks and downloads from connected programs")],
  gpu: [say("Graphics card"), say("Usage, video and memory of NVIDIA, AMD and Intel graphics")],
  storage: [say("File systems"), say("State, errors, last scrub, age of snapshots")],
  "storage.zfs": ["ZFS"],
  "storage.btrfs": ["Btrfs"],
  "storage.mdraid": [say("Software RAID (mdraid)")],
  backups: [say("Backups"), say("Tasks and repositories: Borg, restic, Kopia, Duplicati, Proxmox Backup or any other folder")],
  websites: [say("Websites"), say("Availability and certificates")],
  tasks: [say("Tasks"), say("Cron jobs and systemd timers")],
  alerts: [say("Alerts"), say("Rules and messages to your phone")],
  logs: [say("Logs"), say("Last lines of containers and system services. May contain confidential details. Needs the second factor")],
  protection: [say("Attack protection"), say("Bans and detected attacks")],
  "protection.crowdsec": ["CrowdSec"],
  "protection.fail2ban": ["Fail2ban"],
  updates: [say("Updates"), say("Pending packages and needed restart")],
  "updates.apt": ["apt"],
  "updates.report": [say("Report of updates-report.sh")],
  visits: [say("Visits"), say("Visitors, sign-ins and devices. Stores addresses")],
  "visits.proxy": [say("Reverse proxy")],
  "visits.login": [say("Login service")],
  "visits.ssh": ["SSH"],
  "visits.direct": [say("Direct connections")],
  "visits.samba": ["Samba"],
  terminal: [say("Terminal"), say("Shell on the server. Needs the second factor")],
};
/** The list of parts with a checkbox each. more, a function, returns the settings of a part and also lists its sources. */
function partList(mods, more) {
  const full = !!more,
    hint = m => (full && m.hint && !m.on ? `<small>${safe(m.hint)}</small>` : "");
  const by = Object.fromEntries(mods.map(m => [m.id, m]));
  return Object.keys(PART_TEXT)
    .filter(id => !id.includes("."))
    .map(id => {
      const m = by[id],
        src = mods.filter(x => x.id.startsWith(id + ".")),
        there = src.filter(x => x.found).map(x => PART_TEXT[x.id][0]);
      const found = src.length
        ? there.slice(0, 2).join(", ") + (there.length > 2 ? " " + say("and more") : "") || say("not found")
        : m.found
          ? m.ask
            ? say("available")
            : say("found")
          : {services: say("none connected"), websites: say("none entered"), terminal: say("Container missing")}[id] || say("not found");
      const off = m.locked || (!m.found && !m.on);
      return (
        (full ? `<div class="part" id="part-${id}">` : "") +
        `<label class="opt${m.on ? "" : " off"}${full && src.length ? " has" : ""}"><input type="checkbox" data-part="${id}" ${m.on ? "checked" : ""} ${off ? "disabled" : ""}><b>${PART_TEXT[id][0]}</b><span class="found">${found}</span><small>${PART_TEXT[id][1]}${
          m.locked ? `${say(". Set by {0} in the environment", m.locked)}` : ""
        }</small>${src.length ? "" : hint(m)}</label>` +
        (full && src.length
          ? `<div class="src">${src
              .map(
                x =>
                  `<label><input type="checkbox" data-part="${x.id}" ${x.on || (!m.on && x.found) ? "checked" : ""} ${
                    x.locked || !m.on || (!x.found && !x.on) ? "disabled" : ""
                  } ${x.locked || (!x.found && !x.on) ? "data-stay" : ""}><span>${PART_TEXT[x.id][0]}</span><span class="found">${
                    x.locked ? say("Environment") : x.found ? say("found") : say("not found")
                  }</span>${hint(x)}</label>`,
              )
              .join("")}</div>`
          : "") +
        (full ? more(id) + "</div>" : "")
      );
    })
    .join("");
}
/** The parts chosen in a list. Sources that are not listed follow their part. */
function chosenParts(root, mods) {
  const on = [...root.querySelectorAll("[data-part]:checked")].map(e => e.dataset.part),
    listed = new Set([...root.querySelectorAll("[data-part]")].map(e => e.dataset.part));
  return [...on, ...mods.filter(m => !listed.has(m.id) && m.found && on.includes(m.id.split(".")[0])).map(m => m.id)].filter(
    id => !id.includes(".") || on.includes(id.split(".")[0]),
  );
}
/** The picture and seed for an authenticator app. The picture is made by GiggleScope itself. */
const seedBox = d =>
  `<div class="side"><img class="qr" alt="${say(
    "QR code for the authenticator app",
  )}" src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(d.qr)}"><div class="f"><span>${say("Scan with an authenticator app")}</span><small>${say("Or enter it by hand:")}</small><code>${safe(d.seed)}</code></div></div>`;
/** The recovery codes, shown exactly once. */
const recoveryBox = codes =>
  `<p>${say(
    "These codes replace your phone if it gets lost. Each works once. They are shown only now.",
  )}</p><pre class="codes">${codes.map(safe).join("\n")}</pre>`;
