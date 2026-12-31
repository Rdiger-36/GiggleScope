"use strict";
// Health

let H = null;
const DEV = {
  ONLINE: say("healthy"),
  DEGRADED: say("degraded"),
  FAULTED: say("failed|unit"),
  OFFLINE: say("switched off"),
  UNAVAIL: say("not available"),
  REMOVED: say("removed"),
  SUSPENDED: say("stopped|torrent"),
};
const CSTATE = {
  exited: say("stopped"),
  dead: say("dead"),
  created: say("never started"),
  paused: say("paused"),
  restarting: say("restarting"),
};
/** Fetches the health view. */
async function loadHealth() {
  try {
    H = await (await api("/api/health")).json();
    if (view === "health") render();
  } catch {
    /* next pass */
  }
}
VIEWS.health = () => {
  if (!H) return `<p class="empty pad">${say("Loading …")}</p>`;
  const line = stateLine;
  const broken = H.errors
    .map(
      e =>
        ({
          _zfs: "ZFS",
          _btrfs: "Btrfs",
          _mdraid: say("Software RAID"),
          _containers: say("Container"),
          _units: say("System services"),
          _sites: say("Websites"),
        })[e],
    )
    .filter(Boolean);
  const pool = p => {
    const errs = p.devs.filter(d => d.state !== "ONLINE" || d.err.some(Boolean)),
      s = p.scrub;
    return (
      line(
        p.state !== "ONLINE" || p.data_errors || errs.length ? "bad" : "good",
        `${esc(p.label)} ${esc(p.name)}`,
        [
          p.scan,
          s
            ? `${say(
                "{0} {1}, {2}, repaired {3}",
                s.kind,
                since(s.t),
                s.errors ? `${say("{0} errors", s.errors)}` : say("no errors"),
                esc(s.repaired),
              )}`
            : p.id.startsWith("mdraid:")
              ? ""
              : say("no scrub yet"),
          p.frag != null ? `${say("Fragmentation {0} %", p.frag)}` : "",
        ]
          .filter(Boolean)
          .map(esc)
          .join(" · "),
        p.size ? (p.used != null ? `${say("{0} of", bytes(p.used))} ` : "") + bytes(p.size) : "",
        `<span class="muted">${DEV[p.state] || esc(p.state)}</span>`,
      ) +
      errs
        .map(d =>
          line(
            "bad",
            esc(d.name),
            `${say("Read errors {0}, write errors {1}, checksum errors {2} {3}", d.err[0], d.err[1], d.err[2], esc(d.note))}`,
            DEV[d.state] || esc(d.state),
          ),
        )
        .join("") +
      (p.data_errors ? line("bad", say("Damaged data"), esc(p.data_errors)) : "")
    );
  };
  const conts = [...H.stopped].sort((a, b) => b.loop - a.loop || b.unhealthy - a.unhealthy || (b.end || 0) - (a.end || 0));
  const down = H.sites.filter(s => !s.ok),
    upS = H.sites.filter(s => s.ok),
    lost = down.filter(s => s.known),
    never = down.filter(s => !s.known);
  const [cRows, cMore] = brief(
    "h:container",
    conts.map(c =>
      line(
        c.loop || c.unhealthy || c.oom ? "bad" : c.state === "running" ? "warn" : c.intended ? "" : "warn",
        c.state === "running" ? linkTo(c.id, c.name) : esc(c.name),
        [
          c.unhealthy ? say("Health check fails") : "",
          c.crashes ? `${say("{0} {1} in 24 hours", c.crashes, c.crashes === 1 ? say("crash") : say("crashes"))}` : "",
          c.oom ? say("ended because memory ran out") : "",
          c.exit != null ? `${say("Exit code {0}", c.exit)}` : "",
        ]
          .filter(Boolean)
          .join(" · "),
        c.state === "running" ? say("running") : `${CSTATE[c.state] || esc(c.state)}${c.end ? " " + since(c.end) : ""}`,
        logBtn(c.id, c.name),
      ),
    ),
    6,
  );
  const [sRows, sMore] = brief(
    "h:sites",
    [
      ...upS.map(
        s =>
          `<a href="https://${esc(s.name)}" target="_blank" rel="noopener"><span class="dot ${s.ms > 3000 ? "warn" : "good"}"></span><span class="cut">${esc(s.name)}</span><span class="num muted">${s.ms} ms</span></a>`,
      ),
      ...never.map(
        s =>
          `<a href="https://${esc(s.name)}" target="_blank" rel="noopener"><span class="dot"></span><span class="cut">${esc(s.name)}</span><span class="muted">${esc(s.why)}</span></a>`,
      ),
    ],
    6,
  );
  return `<div class="pad">
  ${
    !has("alerts")
      ? ""
      : `<section><h2>${say("Alerts")}${S.alerts.length ? ` (${S.alerts.length})` : ""}</h2>${
          S.alerts
            .map(a => line(a.sev, esc(a.title), esc(a.text), since(a.since), a.sent ? `<span class="tag">${say("reported")}</span>` : ""))
            .join("") || line("good", say("No alerts"), "")
        }
   <p class="empty">${
     !S.push.length
       ? say("Messages to your phone are still off. Set them up in Settings, Alerts.")
       : S.push_error
         ? `${say("Not all messages arrive ({0}).", esc(S.push_error))}`
         : `${say("New alerts and all-clears arrive through {0}.", esc(S.push.join(", ")))}`
   }${muting()}${broken.length ? ` ${say("Cannot be queried right now: {0}.", broken.join(", "))}` : ""}</p></section>`
  }
  <div class="cols">
   ${
     !has("storage")
       ? ""
       : `<section><h2>${say("Storage and snapshots")}</h2>${
           H.pools.map(pool).join("") || `<p class="empty">${say("No data.")}</p>`
         }${H.snaps
           .map(s =>
             line(
               S.t - s.last > H.snap_age ? "warn" : "good",
               `${say("Snapshots {0}", esc(s.name))}`,
               `${say("{0} available", s.n)}`,
               since(s.last),
             ),
           )
           .join("")}</section>`
   }
   ${
     !has("backups")
       ? ""
       : `<section><h2>${say("Backups")}</h2>${H.repos
           .map(b =>
             line(
               !b.t || S.t - b.t > 129600 ? "warn" : "good",
               esc(b.name),
               `${say("{0} · last changed", esc(b.kind))}`,
               b.t ? since(b.t) : say("not readable"),
             ),
           )
           .join("")}${H.backups
           .map(b =>
             line(
               b.since ? "info" : b.failed ? "bad" : b.last ? (b.kind === "timer" ? "good" : "") : "warn",
               esc(b.note || b.name),
               [
                 b.note ? esc(b.name) : "",
                 b.took != null && !b.since ? `${say("Duration {0}", secs(b.took))}` : "",
                 `${say("next run {0}", when(b.next))}`,
               ]
                 .filter(Boolean)
                 .join(" · "),
               b.since ? `${say("running for {0}", secs(S.t - b.since))}` : b.failed ? say("failed") : since(b.last),
             ),
           )
           .join("")}${
           !H.repos.length && !H.backups.length
             ? `<p class="empty">${say("No backup task found.")}</p>`
             : H.backups.some(b => b.kind === "cron")
               ? `<p class="empty">${say("Gray dot: the job ran, but cron does not report whether it succeeded.")}</p>`
               : ""
         }</section>`
   }
   <section><h2>${say(
     "Containers ({0} running{1})",
     H.running,
     conts.length ? `${say(", {0} conspicuous or stopped", conts.length)}` : "",
   )}</h2>${cRows || line("good", say("All containers are running"), "")}${cMore}${H.ooms
     .map(o => line("bad", o.name ? esc(o.name) : say("Process"), say("ended because memory ran out"), since(o.t)))
     .join("")}</section>
   <section><h2>${say("System services")}</h2>${
     H.failed_units.map(u => line("bad", esc(u), "", say("failed|unit"), logBtn(u, u))).join("") ||
     line("good", say("No service has failed"), "")
   }</section>
  </div>
  ${
    !has("websites")
      ? ""
      : `<section><h2>${say("Websites ({0} of {1} reachable)", upS.length, H.sites.length)}</h2>${
          H.internet
            ? line(H.internet.ok ? "good" : "bad", say("Internet connection"), "", H.internet.ok ? `${H.internet.ms} ms` : say("none"))
            : ""
        }${lost.map(s => line("bad", esc(s.name), esc(s.why), since(s.since))).join("")}
   <div class="sites">${sRows}</div>${sMore}
   <p class="empty">${say(
     "Checked {0}, every 5 minutes by the server itself. GiggleScope does not notice when the whole server is down.",
     since(H.sites_t),
   )}${never.length ? " " + say("Gray: has never been reachable since checking began and raises no alert.") : ""}</p></section>`
  }</div>`;
};

/** Pausing the messages, for example while something is rebuilt. */
const muting = () =>
  document.body.dataset.role !== "admin" || !S.push.length
    ? ""
    : S.muted
      ? ` <b>${say(
          "Messages are muted until {0}.",
          new Date(S.muted * 1000).toLocaleString(LOCALE, {weekday: "short", hour: "2-digit", minute: "2-digit"}),
        )}</b> <button type="button" class="mini" data-mute="0">${say("Send again")}</button>`
      : ` ${say("Mute for maintenance:")} ${[
          [1, say("1 h")],
          [4, say("4 h")],
          [24, say("1 day")],
        ]
          .map(([h, t]) => `<button type="button" class="mini" data-mute="${h}">${t}</button>`)
          .join(" ")}`;
main.addEventListener("click", async e => {
  const b = e.target.closest("[data-mute], [data-dismiss]");
  if (!b) return;
  b.disabled = true;
  try {
    if (b.dataset.dismiss) TODO = await call("DELETE", "/api/settings/todo/" + b.dataset.dismiss);
    else Object.assign(S, await call("POST", "/api/alerts/mute", {hours: +b.dataset.mute}));
    render();
  } catch (x) {
    b.textContent = x.error;
  }
});
