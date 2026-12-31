"use strict";
// Services

/** The device in an address. */
const hostOf = u => {
  try {
    return new URL(u).hostname;
  } catch {
    return "";
  }
};
/** What happens next with a service that does not answer. */
function attempts(s) {
  const left = Math.max(0, Math.round(s.next - S.t)),
    when =
      left < 1
        ? say("running right now")
        : `in ${left < 90 ? `${say("{0} seconds", left)}` : `${say("{0} minutes", Math.round(left / 60))}`}`;
  if (s.lost)
    return s.refused
      ? say("No further attempts, so that the program does not lock out the server. Please check the credentials.")
      : `${say("Offline for {0}. Next attempt {1}.", span(S.t - s.since), when)}`;
  return `${say("Attempt {0} of 5 {1}.", s.tries, when)}`;
}
VIEWS.services = () => {
  const cont = Object.fromEntries(S.groups.map(g => [g.name, g]));
  const rank = {error: 0, ok: 1, wait: 1, setup: 2};
  return `<div class="pad"><div class="svc">${[...S.services]
    .sort((a, b) => rank[a.state] - rank[b.state])
    .map(s => {
      const g = cont[s.container],
        tone = s.state === "ok" ? "good" : s.state === "error" ? (s.lost ? "bad" : "warn") : "";
      return `<section class="card"><h2><span class="dot ${tone}"></span>${g ? linkTo(g.id, s.name) : esc(s.name)}<span class="muted num">${
        g
          ? `${pct(g.cpu)} · ${bytes(g.mem)}${g.rx != null ? ` · ↓ ${mbit(g.rx)}` : ""}`
          : {
              container: say("Container is not running"),
              other: `${say("Other device: {0}", esc(hostOf(s.url)))}`,
              server: say("Without a container"),
            }[s.place] || ""
      }</span></h2>
    ${
      s.state === "setup"
        ? `<p class="empty">${say(
            "Not connected yet. Enter the credentials in {0}. Missing:",
            `<a href="#settings/services">${say("Settings, Services")}</a>`,
          )}<br>${s.missing.map(m => `<code>${esc(m)}</code>`).join("<br>")}</p>`
        : s.state === "error"
          ? `<p class="empty">${esc(s.error)}<br>${attempts(s)}</p>${
              ADMIN ? `<div class="acts"><button type="button" data-retry="${esc(s.id)}">${say("Try now")}</button></div>` : ""
            }`
          : s.state === "wait"
            ? `<p class="empty">${say("Being queried …")}</p>`
            : `<div class="kpis">${s.kpis
                .map(([k, v]) => `<div><b class="num">${esc(v)}</b><span>${esc(k)}</span></div>`)
                .join("")}</div><div class="rows" data-keep="${s.id}">${s.items.map(i => row(i)).join("")}</div>`
    }</section>`;
    })
    .join("")}</div></div>`;
};
