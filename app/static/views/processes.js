"use strict";
// Processes

const COLS = [
  ["name", say("Name")],
  ["cpu", "CPU"],
  ["mem", say("Memory|short")],
  ["disk", say("Disk")],
  ["rx", say("Receive")],
  ["tx", say("Send")],
  ["gpu", "GPU"],
].filter(c => c[0] !== "gpu" || has("gpu"));
/** The value a process list is sorted by. */
const val = (o, k) =>
  k === "disk" ? o.rd + o.wr : k === "gpu" ? gpuMax(o.gpu) + (o.gpu ? 0.01 : 0) : k === "name" ? o.name.toLowerCase() : o[k] || 0;
/** Order of the process list. */
const by = (a, b) => {
  const x = val(a, sort[0]),
    y = val(b, sort[0]);
  return (x < y ? -1 : x > y ? 1 : 0) * sort[1] || (a.name < b.name ? -1 : 1);
};
/** The cells of a process or group. */
function cells(o, isGroup) {
  const heat = (f, txt) =>
    /^0([.,]0)? /.test(txt)
      ? `<td class="muted">${txt}</td>`
      : `<td style="${
          f > 0.001
            ? `background-image:linear-gradient(rgb(var(--heat) / ${Math.min(0.6, 0.06 + 0.54 * Math.sqrt(Math.min(1, f))).toFixed(
                2,
              )}) 0 0)`
            : ""
        }">${txt}</td>`;
  const net = k =>
    o[k] != null
      ? heat(o[k] / cap(), mbit(o[k]))
      : `<td class="muted">${isGroup && o.kind === "container" && k === "rx" ? esc(o.netnote || "") : ""}</td>`;
  const gm = gpuMax(o.gpu);
  return (
    heat(o.cpu / 100, pct(o.cpu)) +
    heat(o.mem / S.host.mem.total, bytes(o.mem)) +
    heat((o.rd + o.wr) / 2e8, o.rd + o.wr ? rate(o.rd + o.wr) : "0 B/s") +
    net("rx") +
    net("tx") +
    (o.gpu ? heat(Math.max(0.01, gm / 100), `${pct(gm)} ${gpuText(o.gpu)}`) : `<td></td>`)
  );
}
VIEWS.processes = () => {
  const q = search.value.trim().toLowerCase(),
    kids = {};
  for (const p of S.procs) (kids[p.group] ||= []).push(p);
  const hit = p => !q || p.name.toLowerCase().includes(q) || p.cmd.toLowerCase().includes(q) || String(p.pid) === q;
  const active = o => o.cpu >= 0.5 || o.rd + o.wr > 1e5 || (o.rx || 0) + (o.tx || 0) > 25000 || gpuMax(o.gpu) > 0;
  let html = "",
    shown = 0;
  for (const [k, title] of [
    ["container", say("Containers")],
    ["system", say("System")],
    ["kernel", say("Kernel")],
  ]) {
    if (kind !== "all" && kind !== k) continue;
    const gs = S.groups
      .filter(g => g.kind === k && (!busyOnly || active(g)))
      .map(g => {
        const self = !q || g.name.toLowerCase().includes(q) || (g.stack || "").toLowerCase().includes(q);
        return [g, (kids[g.id] || []).filter(p => self || hit(p)), self];
      })
      .filter(([, ps, self]) => self || ps.length)
      .sort((a, b) => by(a[0], b[0]));
    if (!gs.length) continue;
    html += `<tr class="sec"><td colspan="7">${title} (${gs.length})</td></tr>`;
    for (const [g, ps, self] of gs) {
      const o = open.has(g.id) || (q && !self);
      shown++;
      html += `<tr data-g="${esc(g.id)}" class="${sel === "g" + g.id ? "sel" : ""}"><td><div class="name"><button class="exp" data-exp="${esc(g.id)}" aria-expanded="${!!o}" aria-label="${say("Processes of {0}", esc(g.name))}"><svg viewBox="0 0 12 12"><path d="M4 2l4 4-4 4"/></svg></button><span class="cut">${esc(g.name)}</span><span class="muted">(${g.n})</span>${
        /unhealthy|Restarting/.test(g.status || "") ? `<span class="tag trouble">${say("⚠ Problem")}</span>` : ""
      }${where(g) ? `<span class="tag">${scoped(where(g))}</span>` : ""}</div></td>${cells(g, true)}</tr>`;
      if (o)
        for (const p of ps.sort(by))
          html += `<tr data-p="${p.pid}" class="${sel === "p" + p.pid ? "sel" : ""}"><td><div class="name kid"><span class="cut" title="${esc(p.cmd)}">${esc(p.name)} <span class="muted">${esc(p.cmd)}</span></span></div></td>${cells(p)}</tr>`;
    }
  }
  const h = S.host,
    head = {
      cpu: pct(h.cpu),
      mem: pct((100 * h.mem.used) / h.mem.total),
      disk: pct(h.busy),
      rx: mbit(h.rx),
      tx: mbit(h.tx),
      gpu: S.gpu.name ? pct(cardLoad(S.gpu)) : "–",
    };
  return `<div class="tools" data-keep>${[
    ["all", say("All")],
    ["container", say("Containers")],
    ["system", say("System")],
    ["kernel", say("Kernel")],
  ]
    .map(([k, n]) => `<button data-kind="${k}" aria-pressed="${kind === k}">${n}</button>`)
    .join(
      "",
    )}<button data-busy aria-pressed="${busyOnly}">${say("Active only")}</button><span class="muted">${say("{0} processes", S.nprocs)}</span></div>
  <div class="tools sorts" data-keep role="group" aria-label="${say("Sort by")}">${COLS.slice(1)
    .map(
      ([k, n]) =>
        `<button data-sort="${k}" aria-pressed="${sort[0] === k}">${n}${sort[0] === k ? (sort[1] > 0 ? " ↑" : " ↓") : ""}</button>`,
    )
    .join("")}</div>
  <table class="procs only${Math.max(3, COLS.findIndex(c => c[0] === sort[0]) + 1)}"><thead><tr>${COLS.map(
    ([k, n]) =>
      `<th aria-sort="${
        sort[0] === k ? (sort[1] > 0 ? "ascending" : "descending") : "none"
      }"><button data-sort="${k}"><b class="num">${head[k] || ""}</b>${n}${sort[0] === k ? (sort[1] > 0 ? " ↑" : " ↓") : ""}</button></th>`,
  ).join("")}</tr></thead><tbody>${
    html || `<tr class="sec"><td colspan="7" class="muted">${say("No matches.")}</td></tr>`
  }</tbody></table>`;
};
