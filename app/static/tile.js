"use strict";
// Small view for embedding into a dashboard. The settings decide what it shows, ?only=disks reduces it to the fill levels.
const $ = s => document.querySelector(s);
/** Makes text safe for HTML. */
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
/** A number in the notation of the language. */
const de = (n, d = 0) => (n ?? 0).toLocaleString(LOCALE, {minimumFractionDigits: d, maximumFractionDigits: d});
/** A percentage. */
const pct = n => de(n, n < 10 ? 1 : 0) + " %";
/** An amount of data. */
const bytes = b => {
  let i = 0;
  while (b >= 1000 && i < 4) {
    b /= 1000;
    i++;
  }
  return de(b, i && b < 100 ? 1 : 0) + " " + ["B", "KB", "MB", "GB", "TB"][i];
};
/** Bytes per second as a data rate in bits. */
const mbit = b => {
  const m = (b * 8) / 1e6;
  return m >= 1000 ? de(m / 1000, 2) + " Gbit/s" : de(m, m < 10 ? 1 : 0) + " Mbit/s";
};
const SET = document.body.dataset,
  asked = new URLSearchParams(location.search),
  // ?nur=speicher is the address from before 0.2.0
  // Behind the # it stays out of the logs of every server
  KEY = new URLSearchParams(location.hash.slice(1)).get("key") || "",
  shown = asked.get("only") === "disks" || asked.get("nur") === "speicher" ? ["disks"] : SET.show.split(" ");
const onlyDisks = !["cpu", "mem", "gpu", "rx", "tx"].some(k => shown.includes(k));
$("#load").hidden = onlyDisks;
$("#disks").hidden = !shown.includes("disks");
/** Shows name and target. With a key they only arrive together with the values. */
function head(title, link) {
  $("#name").textContent = title || "";
  $("#name").hidden = !title;
  if (title) document.title = title;
  if (link) {
    $("#all").href = link;
    $("#all").removeAttribute("aria-label");
  }
}
head(SET.title, SET.link);
// Chosen colors win over those of the style sheet, light and dark
for (const x of SET.colors.split(",").filter(Boolean)) document.body.style.setProperty("--" + x.split("=")[0], x.split("=")[1]);

/** A small chart without axes. */
function line(points, i, color, max) {
  if (points.length < 2) return "<svg></svg>";
  const t0 = points[0][0],
    span = points.at(-1)[0] - t0 || 1,
    top = max || Math.max(...points.map(p => p[i]), 1) * 1.15;
  const d =
    "M" + points.map(p => `${(((p[0] - t0) / span) * 100).toFixed(1)} ${(100 - Math.min(1, p[i] / top) * 100).toFixed(1)}`).join("L");
  return `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="${d}L100 100L0 100Z" fill="${color}" fill-opacity=".14"/><path d="${d}" fill="none" stroke="${color}" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>`;
}
/** Shows a hint below the tile. */
function note(html) {
  $("#note").hidden = !html;
  $("#note").innerHTML = html;
}
/** Draws the tile. */
function draw(d) {
  head(d.title, d.link);
  const p = d.points,
    s = d.spec,
    tile = (name, val, subs, svg) =>
      `<div class="t"><span>${name}</span><b>${val}</b>${subs.map(x => `<small title="${esc(x)}">${esc(x)}</small>`).join("")}${svg}</div>`,
    cpu = s.cpu.replace(/\(R\)|\(TM\)|^AMD |^Intel |\s*(CPU|\d+-Core Processor).*$/g, "").trim(),
    link =
      s.link > 0
        ? `${say("Port {0}", s.link >= 1000 ? de(s.link / 1000, s.link % 1000 ? 1 : 0) + " Gbit/s" : s.link + " Mbit/s")}`
        : say("Port unknown"),
    g = d.gpu,
    since =
      s.uptime >= 172800 ? say("in {0} days", Math.floor(s.uptime / 86400)) : say("in {0} h", Math.max(1, Math.floor(s.uptime / 3600)));
  const tiles = {
    cpu: () =>
      tile(
        "CPU" + (d.temp ? ` · ${d.temp} °C` : ""),
        pct(d.cpu),
        [cpu, `${s.threads} × ${de(s.mhz / 1000, 1)} GHz`],
        line(p, 1, "var(--cpu)", 100),
      ),
    mem: () =>
      tile(
        "RAM",
        pct(d.mem),
        [
          `${say("{0} of {1}", de(((d.mem / 100) * s.ram) / 1e9, 1), bytes(s.ram))}`,
          s.swap_total ? `Swap ${bytes(s.swap)}` : say("no swap"),
        ],
        line(p, 2, "var(--mem)", 100),
      ),
    gpu: () =>
      tile(
        "GPU" + (g.name && g.temp != null ? ` · ${g.temp} °C` : ""),
        g.name ? pct(Math.max(g.util, g.enc, g.dec, g.vid)) : "–",
        g.name
          ? [
              g.name.replace(/^(NVIDIA|Intel|AMD) |GeForce |Radeon /g, ""),
              `VRAM ${g.mem_total ? de((g.mem * 1048576) / 1e9, 1) + "/" + bytes(g.mem_total * 1048576) : bytes(g.mem * 1048576)}`,
            ]
          : [say("not readable")],
        line(p, 5, "var(--gpu)", 100),
      ),
    rx: () => tile(say("Receive"), mbit(d.rx), [link, `${bytes(s.rx_total)} ${since}`], line(p, 3, "var(--rx)")),
    tx: () => tile(say("Send"), mbit(d.tx), [link, `${bytes(s.tx_total)} ${since}`], line(p, 4, "var(--tx)")),
  };
  const now = Object.keys(tiles).filter(k => shown.includes(k) && (k !== "gpu" || g)); // a server without a graphics card has no such field
  $("#load").className = "n" + now.length;
  $("#load").innerHTML = now.map(k => tiles[k]()).join("");
  $("#disks").innerHTML = d.fs
    .map(
      f =>
        `<div class="d"><b title="${say("{0} free of {1}", bytes(f.free), bytes(f.total))}">${esc(f.name)}</b><span>${say(
          "{0} free of {1} · {2}",
          bytes(f.free),
          bytes(f.total),
          pct(f.pct),
        )}</span><i><u class="${f.pct > 90 ? "bad" : f.pct > 80 ? "warn" : ""}" style="width:${f.pct}%"></u></i></div>`,
    )
    .join("");
  const warn = shown.includes("alerts") && d.alerts;
  if (!d.link) $("#all").href = warn ? "/#health" : "/";
  note(warn ? (d.alerts === 1 ? say("1 alert in GiggleScope") : say("{0} alerts in GiggleScope", d.alerts)) : "");
}
/** Shows only a message instead of values. */
function only(text) {
  $("#all").hidden = true;
  note(text);
}
/** Fetches new values and plans the next pass. */
async function tick() {
  let wait = onlyDisks ? 30000 : 2000;
  if (!document.hidden)
    try {
      const r = await fetch("/api/tile", {redirect: "manual", headers: KEY ? {Authorization: "Bearer " + KEY} : {}});
      const refused = r.type === "opaqueredirect" || r.status === 401;
      // Expired: reload, then the reverse proxy can answer with its sign-in page
      if (refused && !KEY) return location.reload();
      if (refused) {
        only(say("The key was not accepted. Either it is outdated, or the reverse proxy asks for a sign-in."));
        wait = 60000; // some proxies ban addresses after many refused requests
      } else if (r.status === 403) note(say("No access with this account"));
      else {
        const d = await r.json();
        $("#all").hidden = false;
        if (d.fs) draw(d);
      }
    } catch {
      note(say("No connection to GiggleScope"));
    }
  setTimeout(tick, wait);
}
if (SET.guest && !KEY) only(`${say("Not signed in")}. <a href="/" target="_blank" rel="noopener">${say("Open GiggleScope")}</a>`);
else tick();
