"use strict";
// Scheduled tasks

VIEWS.tasks = () => {
  const q = search.value.trim().toLowerCase(),
    list = S.tasks.filter(t => !q || `${t.name} ${t.note} ${t.cmd} ${t.user}`.toLowerCase().includes(q));
  const line = t =>
    `<tr><td title="${esc(`${t.cmd}\n${t.source}`)}"><div>${
      t.since ? '<span class="dot info"></span> ' : t.failed ? '<span class="dot bad"></span> ' : ""
    }${esc(t.note || t.name)} <span class="tag">${t.kind === "cron" ? "cron" : say("Timer")}</span></div><small class="muted">${esc(
      [t.note ? t.name : "", t.user].filter(Boolean).join(" · "),
    )}<span class="phone"> · ${esc(t.plan)}</span></small></td><td>${esc(t.plan)}</td><td class="num">${
      t.since ? `${say("running for {0}", secs(S.t - t.since))}` : t.failed ? `${say("{0}, failed", when(t.last))}` : when(t.last)
    }</td><td class="num">${t.since || t.took == null ? "" : secs(t.took)}</td><td class="num">${when(t.next)}</td></tr>`;
  const block = (name, l) => {
    const [rows, more] = brief("t:" + name, l.map(line), 8, q);
    return l.length
      ? `<section><h2>${name} (${l.length})</h2><div class="scroll"><table class="tasks"><thead><tr><th>${say("Task")}</th><th>${say("Schedule")}</th><th>${say("Last run")}</th><th>${say("Duration")}</th><th>${say("Next run")}</th></tr></thead><tbody>${rows}</tbody></table></div>${more}</section>`
      : "";
  };
  const run = list.filter(t => t.since),
    rest = list.filter(t => !t.since);
  return `<div class="pad">${
    S.tasks_error.length
      ? `<p class="empty">${
          S.tasks_error.includes("timers")
            ? say("The systemd timers cannot be queried right now. The list may be incomplete.")
            : say("The cron jobs cannot be queried right now. The list may be incomplete.")
        }</p>`
      : ""
  }
  ${
    block(say("Running now"), run) ||
    (q ? "" : `<section><h2>${say("Running now")}</h2><p class="empty">${say("No task is running.")}</p></section>`)
  }
  ${block(
    say("Your tasks"),
    rest.filter(t => t.own),
  )}${block(
    say("Tasks of the system"),
    rest.filter(t => !t.own),
  )}${q && !list.length ? `<p class="empty">${say("No matches.")}</p>` : ""}
  <p class="empty">${say("cron does not report whether a run succeeded. Failures are therefore visible for timers only.")}</p></div>`;
};
