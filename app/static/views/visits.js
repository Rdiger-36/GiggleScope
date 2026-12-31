"use strict";
// Visits

let A = null,
  visitHours = store("vh") || 24,
  visitScope = kept("vs", "all", "Internet", "LAN");
/** Fetches the visits view. */
async function loadVisits() {
  const h = visitHours;
  try {
    const r = await api("/api/visits?hours=" + h);
    if (!r.ok) return;
    const d = await r.json();
    if (h !== visitHours) return;
    A = d;
    if (view === "visits" && tip.hidden && !String(getSelection())) render();
  } catch {
    /* next pass */
  }
}
/** Where a visitor comes from. */
const place = v =>
  v.scope === "LAN"
    ? say("Own network")
    : v.home
      ? say("Own internet connection")
      : [v.city, v.country && country(v.country)].filter(Boolean).join(", ") || say("Location unknown");
/** The best known name of a visitor. */
const visitorName = v => {
  const u = [...new Set(v.users.map(x => x[0]))];
  return (
    [v.name || u[0], v.name ? u[0] : "", v.name && v.name.toLowerCase().includes(v.device.toLowerCase()) ? "" : v.device]
      .filter(Boolean)
      .join(" · ") || say("Unknown")
  );
};
/** The unfolded details of a visitor. */
const visitMore = v => {
  const list = (t, l) => (l.length ? `<li><span>${t}</span><span>${l.join("<br>")}</span></li>` : ""),
    num = n => n.toLocaleString(LOCALE);
  return `<tr class="more"><td colspan="${phone.matches ? 2 : 5}"><ul class="pairs">
  ${list(
    say("Signed in as"),
    v.users.map(([u, a]) => `${esc(u)} <span class="muted">(${esc(a)})</span>`),
  )}
  ${list(
    say("Addresses"),
    v.ips
      .slice(0, 6)
      .map(esc)
      .concat(v.ips.length > 6 ? [`${say("and {0} more", v.ips.length - 6)}`] : []),
  )}
  ${list(say("Network|operator"), v.net ? [esc(v.net)] : [])}
  ${list(
    say("File shares"),
    v.smb.map(
      s =>
        `<b>${esc(s.share)}</b> <span class="muted">${esc(s.path)}</span>${
          s.live ? ` <span class="tag on">${say("connected")}</span>` : ""
        }<br>${smbUser(s.users.join(", "), s.forced)}${s.folders
          .map(
            ([f, wr, t]) =>
              `<br><code>${f ? esc(f) : say("top level")}</code> <span class="muted">${since(t)}${wr ? say(", write access") : ""}</span>`,
          )
          .join("")}${s.more ? `<br><span class="muted">${say("and {0} more folders", s.more)}</span>` : ""}`,
    ),
  )}
  ${list(
    say("Websites"),
    v.sites.map(
      ([s, ok, bad]) =>
        `${s ? esc(s) : `<span class="muted">${say("not recorded")}</span>`}${
          ok + bad ? ` <span class="muted num">${say("{0} succeeded", num(ok))}${bad ? `${say(", {0} failed", num(bad))}` : ""}</span>` : ""
        }`,
    ),
  )}
  ${list(
    say("Direct connections"),
    v.direct.map(([s, n]) => `${esc(s)}${n ? ` <span class="muted num">${num(n)}×</span>` : ""}`),
  )}
  ${list(
    say("Answers"),
    [
      [v.ok, say("delivered")],
      [v.redir, say("redirected, for example to the sign-in")],
      [v.denied, say("refused")],
      [v.missing, say("not found or invalid")],
      [v.error, say("Server error")],
    ]
      .filter(x => x[0])
      .map(([n, t]) => `<span class="num">${num(n)}</span> ${t}`),
  )}
  ${list(
    say("Sign-ins"),
    v.logins[0] + v.logins[1]
      ? [`<span class="num">${num(v.logins[0])}</span> ${say("successful")}, <span class="num">${num(v.logins[1])}</span> ${say("failed")}`]
      : [],
  )}
  ${list(say("Amount of data"), v.bytes ? [bytes(v.bytes)] : [])}
  ${list(
    say("Program"),
    v.agents.map(a => `<span class="muted">${esc(a)}</span>`),
  )}
  ${list(say("Period"), [`${say("{0} to {1}|time", when(v.first), when(v.last))}`])}</ul></td></tr>`;
};
VIEWS.visits = () => {
  const btn = (k, v, now, n) => `<button data-${k}="${v}" aria-pressed="${now === v}">${n}</button>`;
  const tools = `<div class="tools" data-keep>${btn("vh", 24, visitHours, say("24 h"))}${btn(
    "vh",
    168,
    visitHours,
    say("7 days"),
  )}<span class="muted">|</span>${btn("vs", "all", visitScope, say("All"))}${btn("vs", "Internet", visitScope, "Internet")}${btn(
    "vs",
    "LAN",
    visitScope,
    say("Own network"),
  )}</div>`;
  if (!A || A.hours !== visitHours) return tools + `<div class="pad"><p class="empty">${say("Loading …")}</p></div>`;
  const t = A.total,
    line = stateLine,
    num = n => n.toLocaleString(LOCALE),
    q = search.value.trim().toLowerCase();
  const inScope = v => visitScope === "all" || v.scope === visitScope;
  const people = A.people.filter(
    v =>
      inScope(v) &&
      (!q ||
        [
          v.name,
          v.device,
          v.net,
          place(v),
          ...v.ips,
          ...v.users.flat(),
          ...v.sites.map(s => s[0]),
          ...v.direct.map(s => s[0]),
          ...v.smb.flatMap(s => [s.share, s.path, ...s.users]),
        ]
          .join(" ")
          .toLowerCase()
          .includes(q)),
  );
  const logins = A.logins.filter(l => inScope(l) && (!q || `${l.user} ${l.what} ${l.ip} ${l.name} ${place(l)}`.toLowerCase().includes(q))),
    P = A.line.length > 2 ? A.line.slice(0, -1) : A.line,
    x = P.map(p => p[0]),
    top = i => Math.max(1, ...P.map(p => p[i])) * 1.1;
  const smb = people.flatMap(v => v.smb.map(s => ({...s, v}))).sort((a, b) => b.live - a.live || b.last - a.last);
  const graph = (name, i, c) =>
    `<div>${capt(name, say("Peak") + " " + num(Math.max(0, ...P.map(p => p[i]))) + " " + say("per hour"))}${chart(
      x,
      [[P.map(p => p[i]), `var(--c${c})`, name]],
      {max: top(i), fmt: v => num(Math.round(v)), cls: "visit", gap: 9000},
    )}</div>`;
  const works = v => v.ok || v.direct.length || v.logins[0];
  const [pRows, pMore] = brief(
    "v:visitors",
    people.map(v => {
      const k = "v:" + v.id,
        on = open.has(k),
        bad = v.denied + v.missing + v.error + v.logins[1],
        good = v.ok + v.logins[0] + v.direct.reduce((n, d) => n + d[1], 0);
      return `<tr data-more="${esc(k)}"><td><button class="link" data-exp="${esc(k)}" aria-expanded="${on}">${on ? "▾" : "▸"} ${esc(visitorName(v))}</button>${
        works(v) ? "" : ` <span class="tag">${say("no access")}</span>`
      }${
        v.bot ? ` <span class="tag">${say("Program")}</span>` : ""
      }<span class="phone"><br><small class="muted">${esc(place(v))} · ${num(good)} / ${num(bad)}</small></span><small class="muted cut tried">${esc(
        [v.ips[0], ...v.sites.map(s => s[0]).filter(Boolean), ...v.direct.map(s => s[0])].slice(0, 6).join("  "),
      )}</small></td><td>${esc(place(v))}${
        v.net ? `<br><small class="muted">${esc(v.net)}</small>` : ""
      }</td><td class="num">${num(good)}</td><td class="num">${bad ? num(bad) : "–"}</td><td class="num">${since(v.last)}</td></tr>${on ? visitMore(v) : ""}`;
    }),
    10,
    q,
  );
  const [lRows, lMore] = brief(
    "v:logins",
    logins.map(
      l =>
        `<tr><td><span class="dot ${l.ok ? "good" : "warn"}" style="display:inline-block;margin-right:7px"></span>${
          l.user ? esc(l.user) : `<span class="muted">${say("unknown name")}</span>`
        }<span class="phone"><br><small class="muted">${esc(l.what)}, ${l.ok ? say("succeeded") : say("failed")}</small></span></td><td>${esc(l.name || place(l))}<br><small class="muted">${esc(l.ip)}</small></td><td>${esc(l.what)}</td><td>${l.ok ? say("succeeded") : say("failed")}${
          l.n > 1 ? ` <span class="muted num">${num(l.n)}×</span>` : ""
        }</td><td class="num">${since(l.t)}</td></tr>`,
    ),
    6,
    q,
  );
  return (
    tools +
    `<div class="pad">
  <div class="cols">
   <section><h2>${say("Summary")}</h2>${line("info", say("Devices in your own network"), "", num(t.lan))}${line(
     "info",
     say("From the internet, at least one page delivered"),
     "",
     num(t.in),
   )}${line("", say("From the internet, only refused or redirected"), "", num(t.out))}${line(
     t.login_bad ? "warn" : "good",
     say("Sign-ins"),
     say("Login service and SSH"),
     `${say("{0} succeeded, {1} failed", num(t.login_ok), num(t.login_bad))}`,
   )}${
     t.error ? line("warn", say("Server error"), say("The service behind it was not reachable or reported an error"), num(t.error)) : ""
   }</section>
   <section><h2>${say("Requests to websites")}</h2>${
     P.length > 1
       ? graph(say("Succeeded"), 1, 1) + graph(say("Refused or not found"), 2, 2)
       : `<p class="empty">${say("Not enough data yet.")}</p>`
   }</section>
  </div>
  <section><h2>${say(
    "Visitors ({0})",
    num(people.length),
  )}</h2><table class="tasks attacks"><thead><tr><th>${say("Who")}</th><th>${say("From where")}</th><th>${say("Succeeded")}</th><th>${say("Failed")}</th><th>${say("Last seen")}</th></tr></thead><tbody>${
    pRows || `<tr><td colspan="5" class="muted">${say("No matches.")}</td></tr>`
  }</tbody></table>${pMore}${A.more ? `<p class="empty">${say("and {0} more", num(A.more))}</p>` : ""}</section>
  ${
    smb.length
      ? `<section><h2>${say("File shares ({0} connected)", smb.filter(s => s.live).length)}</h2>${smb
          .map(s =>
            line(
              s.live ? "info" : "",
              `<button class="link" data-goto="v:${esc(s.v.id)}">${esc(s.share)}</button> <span class="muted">${esc(s.path)}</span>`,
              `${esc(visitorName(s.v))} · ${smbUser(s.users.join(", "), s.forced)}${
                s.folders[0]?.[0] ? ` ${say("· last in {0}", esc(s.folders[0][0]))}` : ""
              }`,
              s.live ? say("connected") : since(s.last),
            ),
          )
          .join("")}<p class="empty">${say(
          "A click shows the folders. GiggleScope does not store file names, open files are listed under “Processes” at “File sharing (Samba)”.",
        )}</p></section>`
      : ""
  }
  <section><h2>${say("Latest sign-ins")}</h2><table class="tasks attacks"><thead><tr><th>${say("User")}</th><th>${say("From where")}</th><th>${say("Kind")}</th><th>${say("Result")}</th><th>${say("Last seen")}</th></tr></thead><tbody>${
    lRows || `<tr><td colspan="5" class="muted">${say("None.")}</td></tr>`
  }</tbody></table>${lMore}</section>
  <p class="empty">${say(
    "Recorded {0}, deleted after {1} days. {2} requests from the server itself and its containers are hidden. Banned addresses never get this far. Locations are estimated from the address.",
    A.since ? say("since {0}", when(A.since)) : say("nothing yet"),
    A.days,
    num(t.internal),
  )}${A.errors.length ? " " + say("Some sources cannot be read right now, the details may be incomplete.") : ""}</p></div>`
  );
};
