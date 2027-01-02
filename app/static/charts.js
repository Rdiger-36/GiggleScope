"use strict";
// Charts and the note at the pointer

const charts = new Map();
let chartNo = 0;
const PAINTED = new Set(document.body.dataset.charts.split(" ")); // views whose charts have colors of their own
/** The color of a value in the charts of the current view. */
const ink = k => `var(--${PAINTED.has(view) ? k : k === "tx" || k === "write" ? "c2" : "c1"})`;
/** Draws a chart. Each series is [values, color, name], a value is null where a sample is missing. */
function chart(times, series, {max, fmt = pct, cls = "", fill = true, mini = false, gap = 45} = {}) {
  const id = "c" + ++chartNo,
    W = 1000,
    H = 100,
    t0 = times[0],
    span = times.at(-1) - t0 || 1;
  const top = max || Math.max(...series.flatMap(s => s[0]), 1e-9) * 1.15;
  const x = t => ((t - t0) / span) * W,
    y = v => H - Math.min(1, (v || 0) / top) * H;
  let g = mini
    ? ""
    : [25, 50, 75].map(v => `<path d="M0 ${v}H${W}" stroke="var(--line)" stroke-width="1" vector-effect="non-scaling-stroke"/>`).join("");
  for (const [vals, color] of series) {
    // Gaps stay gaps instead of being bridged by a line
    const parts = [];
    let cur = [];
    vals.forEach((v, i) => {
      if (i && times[i] - times[i - 1] > gap) {
        parts.push(cur);
        cur = [];
      }
      cur.push([x(times[i]).toFixed(1), y(v).toFixed(1)]);
    });
    parts.push(cur);
    for (const p of parts) {
      if (!p.length) continue;
      const line = "M" + p.map(q => q.join(" ")).join("L");
      if (fill) g += `<path d="${line}L${p.at(-1)[0]} ${H}L${p[0][0]} ${H}Z" fill="${color}" fill-opacity=".12" stroke="none"/>`;
      g += `<path d="${line}" stroke="${color}" stroke-width="${mini ? 1.5 : 2}" vector-effect="non-scaling-stroke"/>`;
    }
  }
  if (!mini) {
    charts.set(id, {times, series, fmt, t0, span, W});
    g += `<path class="x" stroke="var(--ink2)" vector-effect="non-scaling-stroke"/>`;
  }
  return `<svg class="chart ${cls}" ${
    mini
      ? 'aria-hidden="true"'
      : `data-chart="${id}" role="img" aria-label="${esc(say("History of {0}", series.map(s => s[2]).join(", ")))}"`
  } viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${g}</svg>`;
}
/** Index of the sample closest to the pointer. */
const nearest = (c, px, box) => {
  const t = c.t0 + ((px - box.left) / box.width) * c.span;
  let b = 0;
  c.times.forEach((v, i) => {
    if (Math.abs(v - t) < Math.abs(c.times[b] - t)) b = i;
  });
  return b;
};
/** The legend of a chart. */
const legend = s => `<span class="legend">${s.map(([c, n]) => `<span><i style="background:${c}"></i>${n}</span>`).join("")}</span>`;
main.addEventListener("pointermove", e => {
  const svg = e.target.closest("[data-chart]"),
    c = svg && charts.get(svg.dataset.chart);
  if (!c) {
    tip.hidden = true;
    return;
  }
  const box = svg.getBoundingClientRect(),
    i = nearest(c, e.clientX, box),
    xx = ((c.times[i] - c.t0) / c.span) * c.W;
  main
    .querySelectorAll("[data-chart] .x")
    .forEach(p => p.setAttribute("d", view === "history" || p.closest("svg") === svg ? `M${xx} 0V100` : ""));
  tip.textContent = [
    c.span > 90000
      ? new Date(c.times[i] * 1000).toLocaleString(LOCALE, {weekday: "short", hour: "2-digit", minute: "2-digit"})
      : clock(c.times[i], c.span < 3000),
    ...c.series.map(s => `${s[2]}: ${c.fmt(s[0][i])}`),
  ].join("\n");
  tip.hidden = false;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
  tip.style.top = Math.max(8, e.clientY - tip.offsetHeight - 12) + "px";
});
main.addEventListener("pointerleave", () => {
  tip.hidden = true;
});
