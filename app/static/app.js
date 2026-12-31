"use strict";
// The main loop: draws the view from the address and fetches new values. Comes last, because it starts everything

/** Draws the current view. */
function render() {
  if (view === "terminal" || view === "settings") return;
  if (!S?.host || !ring.length) {
    main.innerHTML = `<div class="pad"><p class="empty">${say("First measurement is running …")}</p></div>`;
    return;
  }
  const f = document.activeElement,
    key = main.contains(f) && Object.entries(f.dataset || {})[0];
  const scroll = [main.scrollTop, main.scrollLeft],
    inner = [...main.querySelectorAll(".list,.view,[data-keep]")].map(e => [e.scrollTop, e.scrollLeft]);
  charts.clear();
  tip.hidden = true;
  $("#badge").hidden = !S.alerts.length;
  $("#badge").textContent = S.alerts.length;
  main.innerHTML = VIEWS[view]();
  [main.scrollTop, main.scrollLeft] = scroll;
  [...main.querySelectorAll(".list,.view,[data-keep]")].forEach((e, i) => {
    if (inner[i]) [e.scrollTop, e.scrollLeft] = inner[i];
  });
  // The keyboard focus should survive a redraw
  if (key) main.querySelector(`[data-${key[0]}="${CSS.escape(key[1])}"]`)?.focus({preventScroll: true});
}
/** Shows how old the values are. */
function status() {
  const el = $("#state"),
    old = lastOk && Date.now() - lastOk > 12000;
  el.classList.toggle("bad", !!old);
  el.textContent = paused ? say("Paused") : old ? say("No connection to GiggleScope") : S?.t ? say("As of") + " " + clock(S.t, true) : "";
}
/** Fetches new values and plans the next pass. */
async function tick() {
  if (!paused && !document.hidden)
    try {
      const r = await api("/api/now");
      if (!r.ok) throw 0;
      const n = await r.json(),
        fresh = n.t !== S?.t;
      // Samples are missing after a pause, then fetch everything again
      if (!ring.length || n.t - ring.at(-1).t > 4) ring = await (await api("/api/ring")).json();
      else if (fresh) {
        const h = n.host,
          g = n.gpu;
        ring.push({
          t: n.t,
          cpu: h.cpu,
          mem: (100 * h.mem.used) / h.mem.total,
          rx: h.rx,
          tx: h.tx,
          rd: h.rd,
          wr: h.wr,
          busy: h.busy,
          cores: h.cores,
          gpu: g.util || 0,
          enc: g.enc || 0,
          dec: g.dec || 0,
          vid: g.vid || 0,
          gpus: Object.fromEntries((n.gpus || []).map(c => [c.id, [c.util, c.enc, c.dec, c.vid]])),
          disks: Object.fromEntries(Object.entries(h.disks).map(([k, d]) => [k, [d.busy, d.rd, d.wr]])),
        });
        if (ring.length > 150) ring.shift();
      }
      S = n;
      lastOk = Date.now();
      if (fresh) await Promise.all([loadNets(), loadDrives()]);
      // Do not interfere while somebody reads a chart or selects text
      if (fresh && tip.hidden && !String(getSelection()) && view !== "history") render();
      if (fresh && !String(getSelection())) loadDetail();
    } catch {
      /* status() reports the outage */
    }
  status();
  setTimeout(tick, 2000);
}
// Only these views can be searched, each with its own hint in the search field
const FIND = {
  processes: say("Search process, container or PID"),
  tasks: say("Search task"),
  visits: say("Search visitor, address or page"),
};
// Addresses from before 0.2.0, for bookmarks and links in old messages
const FORMER = {
  zustand: "health",
  sicherheit: "security",
  zugriffe: "visits",
  aufgaben: "tasks",
  prozesse: "processes",
  leistung: "performance",
  verlauf: "history",
  dienste: "services",
  einstellungen: "settings",
};
/** Switches to the view from the address. */
function route() {
  const before = view;
  const asked = location.hash.slice(1).split("/")[0],
    want = FORMER[asked] || asked;
  if (before === "settings" && want === before) return drawSettings();
  view = VIEWS[want] ? want : "overview";
  document
    .querySelectorAll("nav a")
    .forEach(a => (a.hash === "#" + view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  if (before !== view) search.value = "";
  $(".search").hidden = !FIND[view];
  search.placeholder = FIND[view] || "";
  search.setAttribute("aria-label", FIND[view] || say("Search"));
  // Pausing pays off only where values change every two seconds. Everything else keeps running.
  const live = ["overview", "performance", "processes", "services"].includes(view);
  $("#pause").hidden = !live;
  if (!live && paused) setPause(false);
  $("#more").toggleAttribute("aria-current", !$("nav [aria-current]").classList.contains("bar4"));
  $("#title").textContent = $("nav [aria-current] span").textContent;
  main.scrollTop = 0;
  tip.hidden = true;
  sel = detail = null;
  drawer.hidden = true;
  if (view === "history") loadHist();
  if (view === "overview") loadTodo();
  if (view === "health") loadHealth();
  if (view === "security") loadSecurity();
  if (view === "visits") loadVisits();
  if (view === "settings") {
    main.innerHTML = "";
    loadSettings();
  }
  showTerm();
  $("nav [aria-current]").scrollIntoView({block: "nearest", inline: "nearest"});
  render();
}
document.addEventListener("click", e => {
  const b = e.target.closest(
    "[data-goto],[data-open],[data-exp],[data-more],[data-sort],[data-kind],[data-busy],[data-res],[data-cpu],[data-net],[data-space],[data-hours],[data-vh],[data-vs],[data-close],[data-log],[data-chart],tr[data-g],tr[data-p]",
  );
  if (!b) return;
  const d = b.dataset;
  if (d.goto) {
    open.add(d.goto);
    if (phone.matches) open.add("v:visitors");
    render();
    return main.querySelector(`[data-exp="${CSS.escape(d.goto)}"]`)?.scrollIntoView({block: "center"});
  }
  if (d.open) return select("g" + d.open);
  if ("close" in d) return select(null);
  if (d.log) return openLogs(d.log, d.name);
  if (d.more) d.exp = d.more;
  if (d.exp) {
    open.has(d.exp) ? open.delete(d.exp) : open.add(d.exp);
    return render();
  }
  if (d.sort) {
    sort = [d.sort, sort[0] === d.sort ? -sort[1] : d.sort === "name" ? 1 : -1];
    store("sort", sort);
    return render();
  }
  if (d.kind) {
    kind = d.kind;
    store("kind", kind);
    return render();
  }
  if ("busy" in d) {
    busyOnly = !busyOnly;
    return render();
  }
  if (d.space) {
    spaceView = d.space;
    store("space", spaceView);
    if (!d.res) {
      render();
      return void loadDrives().then(render);
    }
  }
  if (d.res) {
    res = d.res;
    if (b.tagName === "A") return;
    render();
    return void Promise.all([loadNets(), loadDrives()]).then(
      () => ((netView === "docker" && res === "net") || (spaceView === "all" && res === "disk")) && render(),
    );
  }
  if (d.net) {
    netView = d.net;
    store("net", netView);
    render();
    return void loadNets().then(render);
  }
  if (d.cpu) {
    cpuView = d.cpu;
    store("cpu", cpuView);
    return render();
  }
  if (d.vh) {
    visitHours = +d.vh;
    store("vh", visitHours);
    render();
    return loadVisits();
  }
  if (d.vs) {
    visitScope = d.vs;
    store("vs", visitScope);
    return render();
  }
  if (d.hours) {
    hours = +d.hours;
    hist = null;
    render();
    return loadHist();
  }
  if (d.chart && view === "history") {
    pinned = nearest(charts.get(d.chart), e.clientX, b.getBoundingClientRect());
    return render();
  }
  if (d.g) return select(sel === "g" + d.g ? null : "g" + d.g);
  if (d.p) return select(sel === "p" + d.p ? null : "p" + d.p);
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && sel && !logs.open) select(null);
  if (e.key === "/" && FIND[view] && !logs.open && e.target !== search) {
    e.preventDefault();
    search.focus();
  }
});
search.addEventListener("input", () => render());
// A click on the menu entry that is already open closes the details as well
$("#nav").addEventListener("click", e => {
  const a = e.target.closest("a");
  if (!a) return;
  if (sel) select(null);
  if (a.hasAttribute("aria-current")) main.scrollTo({top: 0, behavior: "smooth"});
});
/** Pauses or resumes. */
const setPause = on => {
  paused = on;
  $("#pause").textContent = on ? say("Resume") : say("Pause");
  status();
};
$("#pause").addEventListener("click", () => setPause(!paused));
addEventListener("hashchange", route);
addEventListener("popstate", () => {
  if (sel && !history.state?.detail) select(null);
});
phone.addEventListener("change", () => render());
// Menu on phones: the same entries as in the side bar
const menu = $("#menu");
$("#more").addEventListener("click", () => {
  menu.innerHTML = [...document.querySelectorAll("#nav > :is(.group,a)")]
    .map(e => e.outerHTML.replace(/ id="badge"/, ' class="badge"'))
    .join("");
  menu.showModal();
});
menu.addEventListener("click", () => menu.close());
// The on-screen keyboard would cover the lower half of the terminal otherwise
visualViewport?.addEventListener("resize", () => {
  const typing = phone.matches && view === "terminal" && visualViewport.scale === 1 && visualViewport.height < screen.height * 0.65;
  document.body.classList.toggle("typing", typing);
  document.body.style.height = typing ? visualViewport.height + "px" : "";
  if (typing) scrollTo(0, 0);
});
setInterval(() => {
  if (document.hidden || paused) return;
  if (view === "health") loadHealth();
  if (view === "security") loadSecurity();
  if (view === "visits") loadVisits();
}, 10000);
setInterval(() => {
  if (view === "history" && pinned == null && !document.hidden && !paused) loadHist();
}, 60000);

for (const v in VIEWS) if (!$(`#nav a[href="#${v}"]`)) delete VIEWS[v];
route();
tick();
