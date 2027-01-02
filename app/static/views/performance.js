"use strict";
// Performance

/** Switches between the ports of the server and the virtual networks. */
const netSwitch = () =>
  `<div class="cap switch"><span>${
    netView === "docker" ? say("As seen by the containers, including traffic among them") : ""
  }</span><span role="group" aria-label="${say("Networks")}">${[
    ["ports", say("Ports")],
    ["docker", say("Container networks")],
  ]
    .map(([k, n]) => `<button type="button" class="mini" data-net="${k}" aria-pressed="${netView === k}">${n}</button>`)
    .join("")}</span></div>`;
/** The virtual networks, each with its course and the containers attached to it. */
function netList(span) {
  if (!nets) return `<p class="empty">${say("Loading …")}</p>`;
  if (nets.error) return `<p class="empty">${say("The networks cannot be read.")}</p>`;
  const t = nets.points.map(p => p.t),
    down = x => (x == null ? "–" : `↓ ${mbit(x.rx)} &nbsp; ↑ ${mbit(x.tx)}`);
  return `<div class="nets">${
    nets.networks
      .map(n => {
        const a = nets.points.map(p => p.nets[n.id]?.[0] ?? 0),
          b = nets.points.map(p => p.nets[n.id]?.[1] ?? 0),
          max = Math.max(...a, ...b, 12500) * 1.15;
        return `<section><h2>${esc(n.name || n.iface)}</h2><p class="muted">${
          n.kind === "direct"
            ? say("Own addresses in the network of the server (macvlan or ipvlan)")
            : [n.name && n.name !== n.iface ? esc(n.iface) : "", esc(n.subnet)].filter(Boolean).join(" · ")
        }</p>
      ${
        n.kind === "direct" || (!n.containers.length && !a.some(Boolean) && !b.some(Boolean)) || t.length < 2
          ? ""
          : `<div>${capt(
              legend([
                [ink("rx"), say("Receive") + " " + mbit(n.rx)],
                [ink("tx"), say("Send") + " " + mbit(n.tx)],
              ]),
              say("up to") + " " + mbit(max),
            )}${chart(
              t,
              [
                [a, ink("rx"), say("Receive")],
                [b, ink("tx"), say("Send")],
              ],
              {fmt: mbit, cls: "big half", max},
            )}${capt(span, say("now"))}</div>`
      }
      ${
        n.containers
          .map(
            c =>
              `<div class="row"><span class="cut">${linkTo(c.id, c.name)}</span><span class="num">${down(c.rx == null ? null : c)}</span><span class="sub">${[
                c.ip,
                c.iface,
                c.port,
              ]
                .filter(Boolean)
                .map(esc)
                .join(" · ")}${
                c.shared.length ? `<br>${say("Shares its network with {0}", c.shared.map(esc).join(", "))}` : ""
              }</span></div>`,
          )
          .join("") || `<p class="empty">${say("No running container.")}</p>`
      }</section>`;
      })
      .join("") || `<p class="empty">${say("No virtual networks found.")}</p>`
  }</div>
    ${
      nets.host.length
        ? `<section><h2>${say("Without a network of their own")}</h2><p class="muted">${say(
            "Use the ports of the server directly: {0}",
            nets.host.map(esc).join(", "),
          )}</p></section>`
        : ""
    }`;
}
/** Fetches the virtual networks, only while they are on screen. */
async function loadNets() {
  if (view !== "performance" || res !== "net" || netView !== "docker") return;
  try {
    const r = await api("/api/networks");
    if (!r.ok) throw 0;
    nets = await r.json();
  } catch {
    nets = {error: 1};
  }
}
/** One graphics card. Not every driver tells everything, what is missing is left out. */
function graphics(g, t, span) {
  const mb = v => bytes(v * 1048576),
    use = x => (S.gpus.length > 1 ? x.gpu?.cards?.[g.id] : x.gpu);
  return `<div class="head"><b>${say("Graphics card")}</b><span class="muted">${esc(g.name)}</span></div>
      ${[
        [0, say("Compute and 3D"), g.util],
        ...(g.video
          ? [[3, say("Video (encoding and decoding)"), g.vid]]
          : [
              [1, say("Encoder (video encoding)"), g.enc],
              [2, say("Decoder (video decoding)"), g.dec],
            ]),
      ]
        .map(
          ([i, n, v]) =>
            `<div>${capt(n, pct(v))}${chart(t, [[ring.map(p => p.gpus?.[g.id]?.[i] ?? 0), ink("gpu"), n]], {max: 100, fmt: pct, cls: "big half"})}</div>`,
        )
        .join("")}
      ${capt(span, say("now"))}
      ${facts([
        [say("Graphics memory"), g.mem_total ? say("{0} of {1}", mb(g.mem), mb(g.mem_total)) : mb(g.mem)],
        g.shared && [say("Shared memory"), mb(g.shared)],
        g.temp != null && [say("Temperature"), g.temp + " °C"],
        g.power != null && [say("Power"), de(g.power, g.power < 10 ? 1 : 0) + " W"],
        g.sessions != null && [say("Encoder sessions"), g.sessions],
      ])}${g.old ? `<p class="empty">${say("This kernel does not count the usage per process yet. That takes Linux 5.19, for the driver xe Linux 6.11.")}</p>` : ""}${topList(
        "gpu",
        x => `${gpuText(use(x))} ${pct(gpuMax(use(x)))} · ${mb(use(x).mem)}`,
        6,
        x => (use(x) ? gpuMax(use(x)) + 0.01 : 0),
      )}`;
}
VIEWS.performance = () => {
  const h = S.host,
    g = S.gpu,
    t = T(),
    m = h.mem,
    span = t.length > 1 ? dur(t.at(-1) - t[0]) : say("just started");
  const items = [
    ["cpu", say("Processor"), `${pct(h.cpu)} · ${de(h.mhz / 1000, 2)} GHz`, [[col("cpu"), ink("cpu"), ""]], 100],
    ["mem", say("Memory"), `${say("{0} of {1}", bytes(m.used), bytes(m.total))}`, [[col("mem"), ink("mem"), ""]], 100],
    ...(!has("gpu")
      ? []
      : !g.name
        ? [["gpu", say("Graphics card"), say("not readable"), [], 100]]
        : S.gpus.map(c => [
            "g:" + c.id,
            S.gpus.length > 1 ? c.name : say("Graphics card"),
            [pct(cardLoad(c)), c.temp != null && c.temp + " °C"].filter(Boolean).join(" · "),
            [[ring.map(p => Math.max(0, ...(p.gpus?.[c.id] || []))), ink("gpu"), ""]],
            100,
          ])),
    [
      "net",
      say("Network"),
      `↓ ${mbit(h.rx)}<br>↑ ${mbit(h.tx)}`,
      [
        [col("rx"), ink("rx"), ""],
        [col("tx"), ink("tx"), ""],
      ],
    ],
    ["disk", say("All disks"), `${say("read {0}", rate(h.rd))}<br>${say("write {0}", rate(h.wr))}`, [[col("busy"), ink("disk"), ""]], 100],
    ...Object.entries(h.disks).map(([n, d]) => [
      "d:" + n,
      n,
      `${esc(d.model)}<br>${pct(d.busy)}`,
      [[ring.map(p => p.disks[n]?.[0] ?? 0), ink("disk"), ""]],
      100,
    ]),
  ];
  const one = (key, name, max = 100, fmt = pct, cls = "big") =>
    chart(t, [[col(key), ink(key === "busy" ? "disk" : key), name]], {max, fmt, cls});
  // a and b are [values, name, color]
  const two = (a, b, fmt, cls = "big", max) =>
    chart(
      t,
      [
        [a[0], ink(a[2]), a[1]],
        [b[0], ink(b[2]), b[1]],
      ],
      {fmt, cls, max},
    );
  const peak = (...ks) => Math.max(...ks.flatMap(col), 1) * 1.15;
  // Both threads of a core sit next to each other, Linux numbers them separately
  const threads = h.cores.map((_, i) => i).sort((a, b) => h.core_of[a] - h.core_of[b] || a - b),
    smt = new Set(h.core_of).size < h.cores.length;
  const threadName = i =>
    `${say("Core {0}", h.core_of[i] + 1)}` + (smt ? "abcd"[h.core_of.slice(0, i).filter(c => c === h.core_of[i]).length] : "");
  const views = {
    cpu: () => `<div class="head"><b>${say("Processor")}</b><span class="muted">${esc(h.cpu_name)}</span></div><div><div class="cap switch"><span>${
      cpuView === "cores"
        ? say("Scale up to 100 %") + (smt ? " " + say("· a and b are the threads of one core") : "")
        : say("Usage in %, scale up to 100 %")
    }</span><span role="group" aria-label="${say("Chart")}">${[
      ["total", say("Total")],
      ["cores", say("Single cores")],
    ]
      .map(([k, n]) => `<button type="button" class="mini" data-cpu="${k}" aria-pressed="${cpuView === k}">${n}</button>`)
      .join("")}</span></div>
      ${
        cpuView === "cores"
          ? `<div class="threads">${threads
              .map(
                i =>
                  `<div>${capt(threadName(i), pct(h.cores[i]))}${chart(t, [[ring.map(p => p.cores?.[i] ?? 0), ink("cpu"), threadName(i)]], {
                    max: 100,
                    cls: "big",
                  })}</div>`,
              )
              .join("")}</div>`
          : one("cpu", say("Processor"))
      }${capt(span, say("now"))}</div>
      ${facts([
        [say("Usage"), pct(h.cpu)],
        [say("Clock"), de(h.mhz / 1000, 2) + " GHz"],
        [say("Temperature"), (h.temps.CPU ?? "?") + " °C"],
        [say("Load 1, 5, 15 min"), h.load.map(x => de(x, 1)).join(" / ")],
        [say("I/O wait"), pct(h.iowait)],
        [say("Processes"), S.nprocs],
        [say("Uptime"), dur(h.uptime)],
      ])}
      ${
        cpuView === "cores"
          ? ""
          : `<section><h2>${say("Cores")}</h2><div class="cores">${threads
              .map(
                i =>
                  `<div>${capt(threadName(i), pct(h.cores[i]))}<div class="bar" style="margin:0;height:6px"><i style="width:${h.cores[i]}%"></i></div></div>`,
              )
              .join("")}</div></section>`
      }${topList("cpu", x => pct(x.cpu))}`,
    mem: () => {
      const parts = [
        [say("Programs"), m.used, ink("mem")],
        ...(m.arc ? [[say("ZFS cache"), m.arc, "var(--c2)"]] : []),
        [say("File cache and free"), m.total - m.used - m.arc, "var(--line)"],
      ];
      return `<div class="head"><b>${say("Memory")}</b><span class="muted">${bytes(m.total)}</span></div><div>${capt(
        say("Used by programs") + (m.arc ? say(", without the ZFS cache") : ""),
        "100 %",
      )}${one("mem", say("Memory"))}${capt(span, say("now"))}</div>
      <section><h2>${say("Composition")}</h2><div class="stack">${parts
        .map(([n, v, c]) => `<i title="${n}" style="flex:${v};background:${c}"></i>`)
        .join("")}</div><div class="cap" style="margin-top:6px">${legend(parts.map(([n, v, c]) => [c, `${n} ${bytes(v)}`]))}</div></section>
      ${facts([
        [say("Programs"), bytes(m.used)],
        m.arc && [say("ZFS cache"), bytes(m.arc)],
        [say("File cache"), bytes(m.cache)],
        [say("Free"), bytes(m.free)],
        [say("Swap"), `${say("{0} of {1}", bytes(m.swap), bytes(m.swap_total))}`],
      ])}${topList("mem", x => bytes(x.mem), 10)}`;
    },
    gpu: () => `<p class="empty">${say("The graphics card returns no values. The log of the container has hints.")}</p>`,
    net: () =>
      netView === "docker"
        ? `<div class="head"><b>${say("Network")}</b><span class="muted">${say("Virtual networks of the containers")}</span></div>${netSwitch()}${netList(span)}`
        : `<div class="head"><b>${say("Network")}</b><span class="muted">${say("Network ports of the server")}</span></div><div>${netSwitch()}${capt(
            legend([
              [ink("rx"), say("Receive")],
              [ink("tx"), say("Send")],
            ]),
            say("Scale up to") + " " + mbit(peak("rx", "tx")),
          )}${two([col("rx"), say("Receive"), "rx"], [col("tx"), say("Send"), "tx"], mbit, "big", peak("rx", "tx"))}${capt(span, say("now"))}</div>
      ${facts(
        Object.entries(h.nics).flatMap(([n, v]) => [
          [n + " " + say("Receive"), mbit(v.rx)],
          [n + " " + say("Send"), mbit(v.tx)],
          [n + " " + say("Speed"), v.speed + " Mbit/s"],
          [n + " " + say("since start"), `↓ ${bytes(v.rx_total)} ↑ ${bytes(v.tx_total)}`],
        ]),
      )}
      <section><h2>${say("Containers and system services")}</h2>${S.groups
        .filter(x => (x.rx || 0) + (x.tx || 0) > 2500)
        .sort((a, b) => b.rx + b.tx - a.rx - a.tx)
        .slice(0, 15)
        .map(
          x =>
            `<div class="row"><span class="cut">${linkTo(x.id, x.name)} ${
              where(x) ? `<span class="tag">${scoped(where(x))}</span>` : ""
            } <span class="muted">${esc(x.peer || "")}</span></span><span class="num">↓ ${mbit(x.rx)} &nbsp; ↑ ${mbit(x.tx)}</span></div>`,
        )
        .join("")}
      <p class="empty">${say(
        "The values include traffic inside the server. Their sum can therefore be higher than the traffic at the network ports. The labels show where TCP connections currently lead.",
      )}</p></section>`,
    disk: () => `<div class="head"><b>${say("All disks")}</b><span class="muted">${say(
      "{0} drives",
      Object.keys(h.disks).length,
    )}</span></div><div>${capt(say("Usage of the busiest disk"), "100 %")}${one(
      "busy",
      say("Usage"),
      100,
      pct,
      "big half",
    )}</div><div>${capt(
      legend([
        [ink("disk"), say("Read")],
        [ink("write"), say("Write")],
      ]),
      say("Scale up to") + " " + rate(peak("rd", "wr")),
    )}${two([col("rd"), say("Read"), "disk"], [col("wr"), say("Write"), "write"], rate, "big half", peak("rd", "wr"))}${capt(span, say("now"))}</div>
      <section><h2>${say("Space")}</h2><div class="cap switch"><span>${
        spaceView === "all" ? say("Everything mounted on the server") : say("Chosen in Settings, General")
      }</span><span role="group" aria-label="${say("File systems")}">${[
        ["chosen", say("Selection")],
        ["all", say("All file systems")],
      ]
        .map(([k, n]) => `<button type="button" class="mini" data-space="${k}" aria-pressed="${spaceView === k}">${n}</button>`)
        .join("")}</span></div>${spaceView === "all" ? driveList() : space(h)}</section>${topList(
        "disk",
        x => `${say("read {0} · write {1}", rate(x.rd), rate(x.wr))}`,
      )}${
        has("storage.zfs")
          ? `<p class="empty">${say(
              "More is often written to the disks than the programs asked for: ZFS also stores parity and rewrites whole blocks for small changes.",
            )}</p>`
          : ""
      }`,
  };
  // The tile of the overview leads to the card with the most to do, from then on this one stays open
  if (res === "gpu" && g?.name) res = "g:" + g.id;
  const card = res.startsWith("g:") && S.gpus.find(c => "g:" + c.id === res);
  const dn = res.startsWith("d:") && res.slice(2),
    d = dn && h.disks[dn];
  const body = d
    ? (() => {
        const a = ring.map(p => p.disks[dn]?.[1] ?? 0),
          b = ring.map(p => p.disks[dn]?.[2] ?? 0),
          mx = Math.max(...a, ...b, 1) * 1.15;
        return `<div class="head"><b>${esc(dn)}</b><span class="muted">${esc(d.model)}</span></div><div>${capt(say("Active time in %"), "100 %")}${chart(
          t,
          [[ring.map(p => p.disks[dn]?.[0] ?? 0), ink("disk"), say("Active time")]],
          {max: 100, cls: "big half"},
        )}</div><div>${capt(
          legend([
            [ink("disk"), say("Read")],
            [ink("write"), say("Write")],
          ]),
          say("Scale up to") + " " + rate(mx),
        )}${two([a, say("Read"), "disk"], [b, say("Write"), "write"], rate, "big half", mx)}${capt(span, say("now"))}</div>${facts([
          [say("Active time"), pct(d.busy)],
          [say("Read"), rate(d.rd)],
          [say("Write"), rate(d.wr)],
        ])}`;
      })()
    : card
      ? graphics(card, t, span)
      : (views[res] || views.cpu)();
  return `<div class="perf"><div class="list">${items
    .map(
      ([k, n, s, ser, max]) =>
        `<button data-res="${k}" aria-pressed="${res === k}">${chart(t, ser, {max, mini: true})}<span class="cut">${esc(n)}<small class="cut num">${s}</small></span></button>`,
    )
    .join("")}</div><div class="view">${body}</div></div>`;
};
