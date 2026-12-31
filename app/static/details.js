"use strict";
// The details of a process or group at the side

/** Fetches the details of the selection. */
async function loadDetail() {
  if (!sel) return;
  const want = sel,
    q = sel[0] === "p" ? "pid=" + sel.slice(1) : "group=" + encodeURIComponent(sel.slice(1));
  try {
    const r = await (await api("/api/detail?" + q)).json();
    if (want === sel) {
      detail = r;
      renderDrawer();
    }
  } catch {
    /* next pass */
  }
}
/** The user of a Samba connection. */
const smbUser = (u, forced) =>
  !u ? say("User not known yet") : forced ? `${say("File access as {0} (fixed)", esc(u))}` : `${say("User {0}", esc(u))}`;
/** Samba connections open right now. */
const smbLive = l =>
  `<section><h3>${say("File shares ({0})", l.length)}</h3>${
    l
      .map(
        s => `<div class="smb"><b>${esc(s.share)}</b> <span class="muted">${esc(s.path)}</span><div>${esc(s.name || s.ip)} · ${smbUser(s.user, s.forced)}</div>
  ${
    s.files.length
      ? `<ul>${s.files
          .map(
            ([n, k, wr]) =>
              `<li><code>${esc(n)}</code>${k > 1 ? ` <span class="muted">${say("{0} parts", k)}</span>` : ""}${
                wr ? ` <span class="tag">${say("Write access")}</span>` : ""
              }</li>`,
          )
          .join("")}</ul>${s.n > s.files.length ? `<p class="empty">${say("and {0} more", s.n - s.files.length)}</p>` : ""}`
      : `<div class="muted">${say("No file open")}${
          s.folders.filter(Boolean).length ? `${say(", open: {0}", s.folders.filter(Boolean).map(esc).join(", "))}` : ""
        }</div>`
  }</div>`,
      )
      .join("") || `<p class="empty">${say("Nobody is connected right now.")}</p>`
  }</section>`;
/** Draws the details. */
function renderDrawer() {
  drawer.hidden = !sel;
  if (!sel || !detail) return;
  const {proc: p, group: g, container: c, conns = [], error} = detail,
    o = p || g,
    keep = drawer.scrollTop;
  const top = `<div class="top"><h2>${esc(o ? o.name : say("Process"))}</h2><button data-close aria-label="${say("Close details")}">✕</button></div>`;
  if (error) {
    drawer.innerHTML = top + `<p class="empty">${say("The process is no longer running.")}</p>`;
    return;
  }
  const list = (t, l) => (l?.length ? `<section><h3>${t}</h3>${l.map(x => `<div><code>${esc(x)}</code></div>`).join("")}</section>` : "");
  drawer.innerHTML =
    top +
    (p && g ? `<div>${say("in the container {0}", linkTo(g.id, g.name))}</div>` : "") +
    facts([
      ["CPU", pct(o.cpu)],
      [say("Cores"), de((o.cpu * S.ncpu) / 100, 2)],
      [say("Memory"), bytes(o.mem)],
      p ? [say("Threads"), p.threads] : [say("Processes"), o.n],
      [say("Read"), rate(o.rd)],
      [say("Write"), rate(o.wr)],
      ...(g && g.rx != null && p?.rx == null
        ? [
            [p ? say("Receive (container)") : say("Receive"), mbit(g.rx)],
            [p ? say("Send (container)") : say("Send"), mbit(g.tx)],
          ]
        : []),
      ...(o.gpu
        ? [
            ["GPU", `${gpuText(o.gpu)} ${pct(gpuMax(o.gpu))}`],
            [say("Graphics memory"), bytes(o.gpu.mem * 1048576)],
          ]
        : []),
      ...(p
        ? [
            ["PID", p.pid],
            [say("Parent PID"), p.ppid],
            [say("User"), p.user],
            ...(p.rx != null
              ? [
                  [say("Receive (process)"), mbit(p.rx)],
                  [say("Send (process)"), mbit(p.tx)],
                  [say("Remote end"), p.peer],
                ]
              : []),
            [say("Uptime"), dur(p.up)],
          ]
        : []),
      ...(c
        ? [
            [say("Stack"), c.stack || "–"],
            [say("Status"), dockerStatus(c.status)],
          ]
        : []),
    ]) +
    (g && !p && (g.kind === "container" || g.id.endsWith(".service")) ? `<div>${logBtn(g.id, g.name)}</div>` : "") +
    (detail.smb ? smbLive(detail.smb) : "") +
    (p?.cmd ? list(say("Command"), [p.cmd]) : "") +
    (c ? list(say("Image"), [c.image]) + list("Ports", c.ports) + list(say("Addresses"), c.ips) : "") +
    `<section><h3>${say("TCP connections")}</h3>${
      conns
        .map(
          x =>
            `<div class="row"><span class="cut">${esc(x.name || x.ip)} <span class="tag">${scoped(x.scope)}</span></span><span class="num muted">${say(
              "{0}× port {1}",
              x.n,
              x.ports.join(", "),
            )}</span></div>`,
        )
        .join("") || `<p class="empty">${say("No open connections.")}</p>`
    }</section>` +
    (c ? list(say("Folder"), c.mounts) : "");
  drawer.scrollTop = keep;
}
/** Selects a process or group. */
function select(id) {
  // On phones the details cover everything, so the back gesture should close them
  if (id && phone.matches && !history.state?.detail) history.pushState({detail: 1}, "");
  if (!id && history.state?.detail) history.back();
  sel = id;
  detail = null;
  drawer.hidden = !id;
  if (id) {
    drawer.innerHTML = `<div class="top"><h2 class="muted">${say("Loading …")}</h2><button data-close aria-label="${say("Close details")}">✕</button></div>`;
    loadDetail();
  }
  render();
}
