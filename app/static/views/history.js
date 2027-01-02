"use strict";
// History

/** Fetches the history. */
async function loadHist() {
  try {
    hist = await (await api("/api/history?hours=" + hours)).json();
  } catch {
    hist = null;
  }
  pinned = null;
  if (view === "history") render();
}
VIEWS.history = () => {
  const bar = `<div class="tools">${[
    [1, say("1 h")],
    [6, say("6 h")],
    [24, say("24 h")],
    [72, say("3 days")],
    [168, say("7 days")],
    [336, say("14 days")],
  ]
    .map(([h, n]) => `<button data-hours="${h}" aria-pressed="${hours === h}">${n}</button>`)
    .join("")}</div>`;
  if (!hist) return bar + `<div class="pad"><p class="empty">${say("Loading …")}</p></div>`;
  const P = hist.points;
  if (P.length < 2)
    return bar + `<div class="pad"><p class="empty">${say("Not enough data yet. The history grows every minute.")}</p></div>`;
  const t = P.map(p => p.t),
    c = k => P.map(p => p[k] ?? 0),
    mx = (...k) => Math.max(...k.flatMap(c), 1) * 1.1,
    gap = hist.step * 2.5;
  const G = [
    [
      say("Network"),
      [
        ["rx", say("Receive")],
        ["tx", say("Send")],
      ],
      mbit,
      mx("rx", "tx"),
    ],
    [say("Processor"), [["cpu", say("Processor")]], pct, 100],
    [say("Memory"), [["mem", say("Memory")]], pct, 100],
    ...(has("gpu")
      ? [
          [
            say("Graphics card"),
            [
              ...(P.some(p => p.vid) && !P.some(p => p.enc || p.dec)
                ? []
                : [
                    ["enc", say("Encoder")],
                    ["dec", say("Decoder")],
                  ]),
              ...(P.some(p => p.vid) ? [["vid", say("Video")]] : []),
            ],
            pct,
            100,
          ],
        ]
      : []),
    [
      say("Disks"),
      [
        ["rd", say("Read")],
        ["wr", say("Write")],
      ],
      rate,
      mx("rd", "wr"),
    ],
  ];
  const own = {rx: "rx", tx: "tx", cpu: "cpu", mem: "mem", rd: "disk", wr: "write"};
  /** The color of a series. Only the first one of the graphics card has a color of its own. */
  const paint = (k, j) => (own[k] ? ink(own[k]) : j ? `var(--c${j + 1})` : ink("gpu"));
  const i = pinned ?? P.reduce((b, p, j) => (p.rx + p.tx > P[b].rx + P[b].tx ? j : b), 0),
    p = P[Math.min(i, P.length - 1)];
  const day = x =>
    new Date(x * 1000).toLocaleString(LOCALE, {weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
  const top = Object.entries(p.top)
    .sort((a, b) => b[1][1] + b[1][2] - a[1][1] - a[1][2] || b[1][0] - a[1][0])
    .slice(0, 14);
  return (
    bar +
    `<div class="pad hist"><div style="display:grid;gap:14px">${G.map(
      ([n, ks, f, m]) =>
        `<div>${capt(
          `<b style="color:var(--ink)">${n}</b> ${ks.length > 1 ? legend(ks.map(([k, l], j) => [paint(k, j), l])) : ""}`,
          say("Scale up to") + " " + f(m),
        )}${chart(
          t,
          ks.map(([k, l], j) => [c(k), paint(k, j), l]),
          {max: m, fmt: f, cls: "big", gap},
        )}</div>`,
    ).join("")}${capt(day(t[0]), day(t.at(-1)))}</div>
  <section class="who"><h2>${say("Caused by: {0}", day(p.t))}</h2><p class="empty">${
    pinned == null
      ? say("Highest network load of the period. Click into a chart for another time.")
      : `${say("Network ↓ {0} ↑ {1} · CPU {2}", mbit(p.rx), mbit(p.tx), pct(p.cpu))}`
  }${
    p.streams ? ` ${say("· {0} streams, {1} transcodes", p.streams, p.transcodes)}` : ""
  }</p><table><thead><tr><th>${say("Container / service")}</th><th>↓ Mbit/s</th><th>↑ Mbit/s</th><th>CPU</th>${has("gpu") ? "<th>GPU</th>" : ""}</tr></thead><tbody>${top
    .map(
      ([n, v]) =>
        `<tr><td class="cut">${esc(n)}</td><td>${de((v[1] * 8) / 1e6, 1)}</td><td>${de((v[2] * 8) / 1e6, 1)}</td><td>${pct(v[0])}</td>${has("gpu") ? `<td>${v[4] ? pct(v[4]) : ""}</td>` : ""}</tr>`,
    )
    .join("")}</tbody></table></section></div>`
  );
};
