"use strict";
// Reads the latest samples: who causes what right now

/** One column of the latest samples. */
const col = k => ring.map(p => p[k]),
  T = () => ring.map(p => p.t);
/** Fastest network port in bytes per second. */
const cap = () => Math.max(...Object.values(S.host.nics).map(n => n.speed), 100) * 125000;
/** The busiest part of the GPU. */
const gpuMax = g => (g ? Math.max(g.sm, g.enc, g.dec, g.vid) : 0);
/** How busy a whole card is. */
const cardLoad = g => Math.max(g.util, g.enc, g.dec, g.vid);
/** What the GPU is used for. */
const gpuText = g =>
  !g
    ? ""
    : g.vid
      ? say("Video")
      : g.enc && g.dec
        ? say("Transcoding")
        : g.enc
          ? say("Encoder")
          : g.dec
            ? say("Decoder")
            : g.sm
              ? say("Compute")
              : say("memory only");
/** A button that opens the details. */
const linkTo = (id, name) => `<button class="link" data-open="${esc(id)}">${esc(name)}</button>`;
/** The name of a group with its main process. */
const who = g => linkTo(g.id, g.main ? `${g.main} · ${g.name}` : g.name);
/** Where a group mostly sends its data. */
function where(g) {
  const s = g.scopes || {},
    k = Object.keys(s);
  if (!k.length) return "";
  if (k.length === 1 && k[0] === "internal") return "internal";
  return ["Internet", "LAN", "internal"].filter(x => s[x]).join(" + ");
}

/** The origins of connections in words. */
const scoped = s => (s || "").replace("internal", say("internal"));
/** What is left at the network ports and belongs to no process, mostly UDP. */
const hostNet = k => Math.max(0, S.host[k] - S.groups.reduce((n, g) => n + (where(g) === "internal" ? 0 : g[k] || 0), 0));

/** Sentences for the current activity: only what clearly exceeds the background noise. */
function happenings() {
  const out = [],
    h = S.host,
    ext = {rx: h.rx, tx: h.tx};
  for (const g of S.groups) {
    if (g.kind !== "kernel") {
      const k = (g.rx || 0) >= (g.tx || 0) ? "rx" : "tx",
        lo = Math.min(g.rx || 0, g.tx || 0),
        top = g[k] || 0;
      if (top >= 625000) {
        const w = where(g),
          inside = w === "internal" || top > ext[k] * 1.3 + 250000,
          both = lo >= 625000;
        // Call it a download only if the data certainly comes from the internet
        const net = /Internet/.test(w) && !/LAN/.test(w) && !inside,
          text = both
            ? inside
              ? say("{0} receives and sends inside the server", who(g))
              : say("{0} receives and sends", who(g))
            : net
              ? k === "rx"
                ? say("{0} downloads", who(g))
                : say("{0} uploads", who(g))
              : k === "rx"
                ? inside
                  ? say("{0} receives inside the server", who(g))
                  : say("{0} receives", who(g))
                : inside
                  ? say("{0} sends inside the server", who(g))
                  : say("{0} sends", who(g));
        const peer = top === g.tx ? say("to {0}", g.peer) : say("from {0}", g.peer);
        out.push([
          (top / cap()) * (inside ? 40 : 100),
          "info",
          text,
          both ? `↓ ${mbit(g.rx)} &nbsp;↑ ${mbit(g.tx)}` : mbit(top),
          g.peer ? peer + (g.kind === "system" && g.netuser !== "root" ? say(", user {0}", g.netuser) : "") : scoped(w),
        ]);
      }
    }
    if (g.gpu && (g.gpu.enc || Math.max(g.gpu.sm, g.gpu.dec, g.gpu.vid) >= 10))
      out.push([gpuMax(g.gpu), "info", say("{0} uses the graphics card", who(g)), pct(gpuMax(g.gpu)), gpuText(g.gpu)]);
    if (g.cpu >= 8)
      out.push([
        g.cpu,
        g.cpu > 50 ? "warn" : "info",
        say("{0} causes high CPU load", who(g)),
        pct(g.cpu),
        say("{0} cores", de((g.cpu * S.ncpu) / 100, 1)),
      ]);
    if (g.rd + g.wr > 20e6)
      out.push([
        (g.rd + g.wr) / 4e6,
        "info",
        g.rd > g.wr ? say("{0} reads a lot from disk", who(g)) : say("{0} writes a lot to disk", who(g)),
        rate(g.rd + g.wr),
        "",
        "disk",
      ]);
  }
  for (const a of S.alerts)
    out.push([a.sev === "bad" ? 2000 : 1500, a.sev, `<a class="link" href="#health">${esc(a.title)}</a>`, since(a.since), a.text]);
  for (const s of S.services) {
    if (s.state === "error" && !S.alerts.some(a => a.id === "service:" + s.id))
      out.push([998, s.lost ? "bad" : "warn", esc(`${s.name}: ${s.error}`), "", attempts(s)]);
    for (const i of s.items) if (i.tone === "bad") out.push([997, "bad", esc(`${s.name}: ${i.title}`), i.right, i.sub]);
  }
  for (const t of S.tasks) {
    if (t.since && S.t - t.since >= 20)
      out.push([
        5,
        "info",
        say("Task {0} is running", `<a class="link" href="#tasks">${esc(t.name)}</a>`),
        `${say("for {0}", secs(S.t - t.since))}`,
        t.note,
      ]);
  }
  for (const [k, word] of [
    ["rx", say("Receive")],
    ["tx", say("Send")],
  ])
    if (hostNet(k) > 1.25e6)
      out.push([
        (hostNet(k) / cap()) * 100,
        "info",
        say("Traffic not assigned to a process ({0})", word),
        mbit(hostNet(k)),
        say("for example UDP or short connections"),
      ]);
  const busy = h.busy >= 25 || h.rd + h.wr > 60e6;
  if (busy) for (let i = out.length; i--;) if (out[i][5] === "disk") out.splice(i, 1);
  if (busy || h.rd + h.wr > 60e6) {
    const d = S.groups.reduce((a, b) => (val(b, "disk") > val(a, "disk") ? b : a));
    out.push([
      h.busy,
      h.busy > 80 || h.iowait > 15 ? "warn" : "info",
      val(d, "disk") > 2e5 ? say("Increased disk activity, mostly from {0}", who(d)) : say("Increased disk activity"),
      pct(h.busy),
      say("read {0} · write {1}", rate(h.rd), rate(h.wr)),
    ]);
  }
  return out.sort((a, b) => b[0] - a[0]).slice(0, 9);
}
