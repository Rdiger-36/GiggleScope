"use strict";
// Overview

/** Names the services that could not be queried. */
const noData = names => {
  const m = S.services.filter(s => names.includes(s.kind) && s.state !== "ok").map(s => s.name);
  return m.length ? `<p class="empty">${say("No data from {0}. Details under “Services”.", esc(m.join(", ")))}</p>` : "";
};
/** Fill levels of the file systems. */
const space = h =>
  h.fs
    .map(f =>
      row({
        title: f.name,
        sub: `${say("{0} · {1} of {2} used", f.path, bytes(f.used), bytes(f.total))}`,
        pct: f.pct,
        right: `${say("{0} free · {1}", bytes(f.free), pct(f.pct))}`,
      }),
    )
    .join("");
const FSKIND = {
  zfs: "ZFS",
  btrfs: "Btrfs",
  nfs: "NFS",
  nfs4: "NFS",
  cifs: "SMB",
  smb3: "SMB",
  vfat: "FAT",
  xfs: "XFS",
  "fuse.mergerfs": "mergerfs",
};
/** Every file system with its details. Those that share their space with others stand below each other. */
function driveList() {
  if (!drives) return `<p class="empty">${say("Loading …")}</p>`;
  if (drives.error) return `<p class="empty">${say("The file systems cannot be read.")}</p>`;
  const groups = new Map();
  for (const m of drives.mounts) groups.set(m.volume, [...(groups.get(m.volume) || []), m]);
  const deep = m => (m.kind === "zfs" ? m.source.split("/").length - 1 : 0),
    zfs = drives.mounts.some(m => m.snaps != null);
  const line = (m, sub) =>
    `<tr><td><span style="display:block;padding-left:${Math.min(4, sub) * 16}px"><b>${esc(
      sub ? m.source?.split("/").pop() || m.path : m.name || m.title,
    )}</b><br><span class="muted">${esc(m.path)}</span></span></td><td class="wide">${esc(
      FSKIND[m.kind] || m.kind || say("Folder"),
    )}</td><td class="num">${m.used == null ? (m.remote ? say("not queried") : "–") : bytes(m.used)}</td>${
      zfs ? `<td class="num wide">${m.snaps == null ? "" : bytes(m.snaps)}</td>` : ""
    }<td class="num">${m.free == null ? "" : bytes(m.free)}</td><td class="wide">${
      m.pct == null ? "" : `<div class="bar" title="${pct(m.pct)}"><i style="width:${m.pct}%"></i></div>`
    }</td></tr>`;
  const rows = [...groups.values()].flatMap(g => {
    const all = [...g].sort((a, b) => (deep(a) - deep(b) && (a.source < b.source ? -1 : 1)) || a.path.localeCompare(b.path)),
      base = Math.min(...all.map(deep));
    return all.map((m, i) => line(m, m.kind === "zfs" ? deep(m) - base : i ? 1 : 0));
  });
  return `<table class="t drives"><thead><tr><th>${say("File system")}</th><th class="wide">${say("Type")}</th><th>${say("Used")}</th>${
    zfs ? `<th class="wide">${say("Own snapshots")}</th>` : ""
  }<th>${say("Free")}</th><th class="wide">${say("Fill level")}</th></tr></thead><tbody>${rows.join("")}${drives.hidden
    .map(
      v =>
        `<tr><td><b>${esc(v.name)}</b><br><span class="muted">${say("not mounted")}</span></td><td class="wide">ZFS</td><td class="num">${bytes(v.used)}</td>${
          zfs ? `<td class="num wide">${bytes(v.snaps)}</td>` : ""
        }<td class="num">${bytes(v.free)}</td><td class="wide"></td></tr>`,
    )
    .join("")}</tbody></table>${
    drives.mounts.some(m => m.kind === "zfs")
      ? `<p class="empty">${say(
          "With ZFS, “Used” includes everything below, snapshots as well. All datasets of a pool share the free space.",
        )}</p>`
      : ""
  }`;
}
/** Fetches all file systems, only while they are on screen. */
async function loadDrives() {
  if (view !== "performance" || res !== "disk" || spaceView !== "all") return;
  try {
    const r = await api("/api/mounts");
    if (!r.ok) throw 0;
    drives = await r.json();
  } catch {
    drives = {error: 1};
  }
}
let TODO = [];
/** Asks what is still open after the setup, only admins can do something about it. */
async function loadTodo() {
  if (document.body.dataset.role !== "admin") return;
  try {
    const r = await api("/api/settings/todo");
    if (r.ok) TODO = await r.json();
  } catch {
    /* not important */
  }
}
/** What a new installation still lacks. */
const todoList = () =>
  !TODO.length
    ? ""
    : `<section class="todo"><h2>${say("Still open")}</h2>${TODO.map(
        t =>
          `<div><span><a class="link" href="#settings/${esc(t.at)}">${esc(t.title)}</a><small>${esc(t.text)}</small></span><button type="button" class="mini" data-dismiss="${esc(t.id)}">${say("Hide")}</button></div>`,
      ).join("")}</section>`;
VIEWS.overview = () => {
  const h = S.host,
    g = S.gpu,
    now = happenings();
  const tile = (r, name, val, sub, ser, o) =>
    `<a class="tile" href="#performance" data-res="${r}"><small>${name}</small><b class="num">${val}</b><small class="cut">${sub}</small>${chart(T(), ser, {mini: true, ...o})}</a>`;
  const tr = S.streams.filter(s => s.transcode).length;
  const most = k => {
    const c = S.groups.filter(x => x[k] > 6000 && where(x) !== "internal").sort((a, b) => b[k] - a[k])[0];
    return hostNet(k) > Math.max(12500, c?.[k] || 0)
      ? say("mostly not assigned")
      : c
        ? say("mostly") + " " + esc(c.main || c.name)
        : say("hardly any traffic");
  };
  return `<div class="pad">
  <section class="tiles${has("gpu") ? "" : " five"}">
   ${tile(
     "cpu",
     say("Processor"),
     pct(h.cpu),
     `${say("Load {0} · {1} °C", de(h.load[0], 1), h.temps.CPU ?? "?")}`,
     [[col("cpu"), "var(--cpu)", ""]],
     {max: 100},
   )}
   ${tile(
     "mem",
     say("Memory"),
     pct((100 * h.mem.used) / h.mem.total),
     `${say("{0} of {1}", bytes(h.mem.used), bytes(h.mem.total))}`,
     [[col("mem"), "var(--mem)", ""]],
     {max: 100},
   )}
   ${
     !has("gpu")
       ? ""
       : tile(
           "gpu",
           say("Graphics card"),
           g.name ? pct(cardLoad(g)) : "–",
           !g.name
             ? say("not readable")
             : S.gpus.length > 1
               ? esc(g.name)
               : g.video
                 ? say("Video {0} · 3D {1}", pct(g.vid), pct(g.util))
                 : say("Encoder {0} · Decoder {1}", pct(g.enc), pct(g.dec)),
           [[ring.map(p => Math.max(p.gpu, p.enc, p.dec, p.vid)), "var(--gpu)", ""]],
           {max: 100},
         )
   }
   ${tile("net", say("Network: receive"), mbit(h.rx), most("rx"), [[col("rx"), "var(--rx)", ""]])}
   ${tile("net", say("Network: send"), mbit(h.tx), most("tx"), [[col("tx"), "var(--tx)", ""]])}
   ${tile("disk", say("Disks"), pct(h.busy), `${say("read {0} · write {1}", rate(h.rd), rate(h.wr))}`, [[col("busy"), "var(--c1)", ""]], {
     max: 100,
   })}
  </section>
  ${todoList()}
  <div class="cols">
   ${
     !has("services")
       ? ""
       : `<section><h2>${say("Playback")}${S.streams.length ? ` ${say("({0} active, {1} transcoding)", S.streams.length, tr)}` : ""}</h2>${
           S.streams
             .map(s =>
               row(
                 {
                   title: `${s.user}: ${s.title}`,
                   sub: [s.app, s.device, s.note, s.remote ? say("from outside") : "", s.paused ? say("paused") : ""]
                     .filter(Boolean)
                     .join(" · "),
                   pct: s.pct,
                   right: s.kbps ? de(s.kbps / 1000, 1) + " Mbit/s" : "",
                 },
                 `<span class="tag ${s.transcode ? "on" : ""}">${s.transcode ? say("Transcoding") : say("Direct")}</span>`,
               ),
             )
             .join("") || `<p class="empty">${say("No active playback.")}</p>`
         }${noData(["plex", "jellyfin", "emby"])}</section>
   <section><h2>${say("Downloads and conversions")}</h2>${
     [
       ...S.downloads.map(d => ({title: d.title, sub: `${d.app} · ${d.sub}`, pct: d.pct, right: d.bps ? mbit(d.bps) : ""})),
       ...S.jobs.map(j => ({...j, sub: "Tdarr · " + j.sub})),
     ]
       .map(i => row(i))
       .join("") || `<p class="empty">${say("Nothing in progress.")}</p>`
   }${noData(["sabnzbd", "nzbget", "qbittorrent", "transmission", "tdarr"])}</section>`
   }
   <section><h2>${say("Disk space")}<a class="link more" href="#performance" data-res="disk" data-space="all">${say("All file systems")}</a></h2>${space(h)}</section>
   <section><h2>${say("Current activity")}</h2>${
     now.length
       ? `<ul class="now">${now
           .map(
             ([, t, txt, v, note]) =>
               `<li><span class="dot ${t}"></span><span>${txt} ${
                 note ? `<span class="tag">${esc(note)}</span>` : ""
               }</span><b class="r num">${v}</b></li>`,
           )
           .join("")}</ul>`
       : `<p class="empty">${say("No notable load right now.")}</p>`
   }</section>
  </div></div>`;
};
