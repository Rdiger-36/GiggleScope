"use strict";
// Security

let X = null;
const ATTACK = {
  "http-probing": say("Search for weak points"),
  "http-sensitive-files": say("Search for confidential files"),
  "http-open-proxy": say("Tried to abuse it as a proxy"),
  "http-technology-probing": say("Spying out the software in use"),
  "http-crawl-non_statics": say("Mass retrieval of pages"),
  "http-path-traversal-probing": say("Tried to reach other folders"),
  "http-cve-probing": say("Test for known vulnerabilities"),
  "http-wordpress-scan": say("Search for WordPress"),
  "http-backdoors-attempts": say("Search for backdoors"),
  "http-bad-user-agent": say("Known attack tool"),
  "http-admin-interface-probing": say("Search for admin pages"),
  "http-generic-403-bf": say("Many refused requests"),
  "http-generic-bf": say("Guessed passwords"),
  "http-sqli-probing": say("Tried to attack the database"),
  "http-xss-probing": say("Tried to inject scripts"),
  "authelia-bf": say("Guessed passwords at the sign-in"),
  "ssh-bf": say("Guessed SSH passwords"),
  "ssh-slow-bf": say("Guessed SSH passwords slowly"),
  "smb-bf": say("Guessed passwords of the file shares"),
};
const HOW = {
  "http-probing": say("A program opens many addresses in a short time, most of which do not exist here, to look for vulnerable software."),
  "http-sensitive-files": say(
    "A program guesses the names of files that often contain passwords or keys, for example .env or .git/config.",
  ),
  "http-open-proxy": say("The attacker tests whether the server forwards requests to other targets, to hide behind it."),
  "http-technology-probing": say("The attacker opens typical addresses to find out which software runs here."),
  "http-crawl-non_statics": say("A program retrieves very many different pages in a short time. It may be a search engine."),
  "http-path-traversal-probing": say(
    "With dots in the path (../) the attacker tries to break out of the folder of the website and read system files.",
  ),
  "http-cve-probing": say("The attacker opens addresses that belong to known vulnerabilities."),
  "http-wordpress-scan": say("The attacker looks for WordPress and its plugins."),
  "http-backdoors-attempts": say("The attacker looks for backdoors other attackers left on hacked servers."),
  "http-bad-user-agent": say("The program identifies itself with the name of a known scanner."),
  "http-admin-interface-probing": say("The attacker looks for sign-in pages of admin tools."),
  "http-generic-403-bf": say("The address was refused several times and kept trying."),
};
/** The kind of attack in words. */
const attack = k => {
  const cve = /cve-\d{4}-\d+/i.exec(k);
  return ATTACK[k] || (cve ? `${say("Tried the vulnerability {0}", cve[0].toUpperCase())}` : k);
};
const REGION = new Intl.DisplayNames([LANG], {type: "region"});
/** The name of a country. */
const country = c => {
  try {
    return REGION.of(c);
  } catch {
    return c;
  }
};
/** Remaining time. */
const left = s =>
  s < 3600
    ? `${Math.max(1, Math.round(s / 60))} min`
    : s < 172800
      ? `${say("{0} h", Math.round(s / 3600))}`
      : `${say("{0} days|left", Math.round(s / 86400))}`;
/** A number with singular or plural. */
const count = (n, one, many) => `${n.toLocaleString(LOCALE)} ${n === 1 ? one : many}`;
/** Fetches the security view. */
async function loadSecurity() {
  try {
    const r = await api("/api/security");
    if (!r.ok) return;
    X = await r.json();
    if (view === "security" && !String(getSelection())) render();
  } catch {
    /* next pass */
  }
}
const CODE = {
  301: say("redirected"),
  302: say("redirected"),
  307: say("redirected"),
  308: say("redirected"),
  400: say("invalid request"),
  401: say("sign-in required"),
  403: say("refused"),
  404: say("does not exist"),
  405: say("not allowed"),
  429: say("slowed down"),
  444: say("connection closed"),
};
/** A status code in words. */
const reply = c =>
  `${CODE[c] || (c < 300 ? say("answered") : c < 400 ? say("redirected") : c < 500 ? say("rejected") : say("Server error"))} (${c})`;
/** Duration of an attack. */
const took = s => (s < 1 ? `${Math.max(1, Math.round(s * 1000))} ms` : s < 90 ? `${de(s, 1)} s` : `${Math.round(s / 60)} min`);
/** The unfolded details of an attack. */
const attackMore = a => `<tr class="more"><td colspan="${phone.matches ? 2 : 5}">${HOW[a.what] ? `<p>${HOW[a.what]}</p>` : ""}
  <p class="muted">${[
    a.took != null && a.hits > 1 ? `${say("{0} requests in {1}", a.hits, took(a.took))}` : count(a.hits, say("request"), say("requests")),
    a.hosts.length ? `${say("Target: {0}", esc(a.hosts.join(", ")))}` : say("Target not recorded"),
    a.until ? `${say("banned until {0}", when(a.until))}` : say("no longer banned"),
    `${say("Rule: {0}", esc(a.what))}`,
  ].join(" · ")}</p>
  ${
    a.reqs.length
      ? `<ul>${a.reqs
          .map(
            r =>
              `<li><code>${esc(r.verb)} ${esc(r.path)}</code>${r.n > 1 ? ` <span class="muted">${r.n}×</span>` : ""}<span class="${
                r.codes.some(c => c < 300) ? "" : "muted"
              }">${r.codes.map(reply).join(", ") || say("Answer not recorded")}</span></li>`,
          )
          .join("")}</ul>${
          a.hits > a.reqs.reduce((n, r) => n + r.n, 0) ? `<p class="muted">${say("Not all requests are stored.")}</p>` : ""
        }`
      : `<p class="muted">${say("No single requests are stored for this attack.")}</p>`
  }
  ${a.agents.length ? `<p class="muted">${say("Claims to be: {0}", a.agents.map(esc).join("<br>"))}</p>` : ""}</td></tr>`;
/** A note below values that could not be refreshed. */
const stale = k =>
  X.errors.includes(k) ? `<p class="empty">${say("Cannot be queried right now, the details may be out of date.")}</p>` : "";
/** One source of attack protection: state, bans, statistics and the latest attacks. */
function guard(g) {
  const c = g.data,
    line = stateLine;
  const units = g.units
    .map(([, n, state]) => line(state === "active" ? "good" : "bad", n, "", state === "active" ? say("running") : say("not running")))
    .join("");
  const top = c ? Math.max(1, ...c.days.map(d => d[1])) : 1,
    ranks = (l, name) =>
      l.map(([k, n]) => row({title: name(k), right: String(n), pct: (100 * n) / c.week})).join("") ||
      `<p class="empty">${say("None.")}</p>`;
  const days = c
    ? `<div class="days" role="img" aria-label="${say("Attacks per day: {0}", esc(c.days.map(d => `${d[0]} ${d[1]}`).join(", ")))}">${c.days
        .map(
          ([d, n]) =>
            `<div title="${esc(
              new Date(d + "T12:00").toLocaleDateString(LOCALE, {weekday: "long", day: "numeric", month: "long"}),
            )}: ${count(n, say("attack"), say("attacks"))}"><b class="num">${n}</b><i style="height:${Math.round((110 * n) / top)}px"></i><small>${esc(
              new Date(d + "T12:00").toLocaleDateString(LOCALE, {weekday: "short"}),
            )}</small></div>`,
        )
        .join("")}</div>`
    : "";
  const [lastRows, lastMore] = c
    ? brief(
        "s:" + g.id,
        c.last.map(
          a =>
            `<tr data-more="a:${a.id}"><td><button class="link" data-exp="a:${a.id}" aria-expanded="${open.has("a:" + a.id)}">${open.has("a:" + a.id) ? "▾" : "▸"} ${esc(attack(a.what))}</button>${
              a.until ? ` <span class="tag" title="${say("until {0}", esc(when(a.until)))}">${say("banned")}</span>` : ""
            }<span class="phone"><br><small class="muted">${esc(a.ip)} · ${esc(a.net)}</small></span>${
              a.reqs.length ? `<small class="muted cut tried">${esc(a.reqs.map(q => q.path).join("  "))}</small>` : ""
            }</td><td class="muted">${esc(
              [a.net, a.country && country(a.country)].filter(Boolean).join(", "),
            )}</td><td class="num">${esc(a.ip)}</td><td class="num">${a.hits}</td><td class="num">${since(a.t)}</td></tr>${
              open.has("a:" + a.id) ? attackMore(a) : ""
            }`,
        ),
        8,
      )
    : ["", ""];
  return `<div class="cols"><section><h2>${say("Attack protection: {0}", esc(g.name))}</h2>${units}${
    c
      ? line(
          c.own_net.length ? "bad" : "good",
          say("Banned after attacks on this server"),
          c.own_net.length ? `${say("Among them devices in your own network: {0}", esc(c.own_net.join(", ")))}` : "",
          count(c.bans.length, say("Address"), say("Addresses")),
        ) +
        (c.shared == null
          ? ""
          : line(
              "good",
              say("Banned as a precaution"),
              say("from the shared blocklist of CrowdSec"),
              count(c.shared, say("Address"), say("Addresses")),
            ))
      : `<p class="empty">${say("No data yet.")}</p>`
  }${stale(g.id)}</section>${
    c
      ? `<section><h2>${say("Detected attacks")}</h2>${days}<p class="empty">${say(
          "{0} in 24 hours, {1} in 7 days from {2}",
          c.day,
          c.week,
          count(c.ips, say("Address"), say("Addresses")),
        )}</p></section>`
      : ""
  }</div>
  ${
    c
      ? `  <div class="cols"><section><h2>${say("Most common kinds")}</h2>${ranks(c.kinds, attack)}</section>${
          c.countries.length
            ? `<section><h2>${say("Most common origins")}</h2>${ranks(c.countries, country)}<p class="empty">${say(
                "Location of the address, not necessarily of the attacker.",
              )}</p></section>`
            : ""
        }</div>
  <section><h2>${say("Latest attacks")}</h2><div class="scroll"><table class="tasks attacks"><thead><tr><th>${say("attack")}</th><th>${say("Network|operator")}</th><th>${say("Address")}</th><th>${say("Hits")}</th><th>${say("Time")}</th></tr></thead><tbody>${
    lastRows || `<tr><td colspan="5" class="muted">${say("None.")}</td></tr>`
  }</tbody></table></div>${lastMore}<p class="empty">${say(
    "A click on an attack shows the single requests. This is for reading only, nothing can be unbanned here.",
  )}</p></section>`
      : ""
  }`;
}
VIEWS.security = () => {
  if (!X) return `<p class="empty pad">${say("Loading …")}</p>`;
  const u = X.updates,
    line = stateLine;
  const sec = u ? u.list.filter(p => p.sec).sort((a, b) => (b.exploited?.length || 0) - (a.exploited?.length || 0)) : [],
    rest = u ? u.list.filter(p => !p.sec) : [];
  const pkg = p =>
    line(
      p.exploited?.length ? "bad" : p.sec ? (S.t - p.since > 259200 ? "warn" : "info") : "",
      esc(p.name),
      `${say("{0} to {1}", esc(p.old || say("new")), esc(p.new))}${
        p.cves?.length
          ? `<br>${p.cves
              .slice(0, 4)
              .map(
                c =>
                  `<a class="cve" href="https://www.cve.org/CVERecord?id=${esc(c)}" target="_blank" rel="noopener noreferrer">${esc(c)}</a>`,
              )
              .join(", ")}${p.cves.length > 4 ? ` ${say("and {0} more", p.cves.length - 4)}` : ""}`
          : ""
      }`,
      p.sec ? `${say("open {0}", S.t - p.since < 90 ? say("since just now") : `${say("for {0}", span(S.t - p.since))}`)}` : "",
      p.exploited?.length
        ? `<span class="tag">${say("is being exploited")}</span>`
        : p.sec
          ? `<span class="tag">${say("Security")}</span>`
          : "",
    );
  return `<div class="pad">
  <div class="cols">
   ${
     !has("updates")
       ? ""
       : `<section><h2>${say("Updates")}</h2>${
           u
             ? line(
                 sec.length ? "info" : "good",
                 sec.length
                   ? count(sec.length, say("security update pending"), say("security updates pending"))
                   : u.sec_known
                     ? say("No security updates pending")
                     : rest.length
                       ? count(rest.length, say("update pending"), say("updates pending"))
                       : say("No updates pending"),
                 `${say("last checked {0}{1}", since(u.checked), u.auto ? say(", security updates are installed automatically") : "")}`,
                 u.sec_known && rest.length ? `${say("{0} more", rest.length)}` : "",
               ) +
               line(
                 u.reboot ? "warn" : "good",
                 u.reboot ? say("Restart needed") : say("No restart needed"),
                 u.reboot && u.newest !== u.kernel
                   ? `${say("Kernel {0} is running, {1} is installed", esc(u.kernel), esc(u.newest))}`
                   : `Kernel ${esc(u.kernel)}${u.reboot_pkgs.length ? ` ${say("· because of {0}", esc(u.reboot_pkgs.join(", ")))}` : ""}`,
                 u.reboot ? since(u.reboot) : "",
               ) +
               sec.map(pkg).join("") +
               rest.slice(0, 8).map(pkg).join("") +
               (rest.length > 8 ? `<p class="empty">${say("and {0} more", rest.length - 8)}</p>` : "")
             : `<p class="empty">${say("Still being determined.")}</p>`
         }${stale("updates")}</section>`
   }
   ${
     !has("websites")
       ? ""
       : `<section><h2>${say("Certificates")}</h2>${
           X.certs
             .map(z =>
               line(
                 z.until - S.t < S.cert_days * 86400 ? "bad" : "good",
                 esc(z.name),
                 `${say(
                   "valid until {0} · {1}",
                   new Date(z.until * 1000).toLocaleDateString(LOCALE),
                   z.sites === 1 ? esc(z.example) : `${say("{0} websites", z.sites)}`,
                 )}`,
                 `${say("{0} left", left(z.until - S.t))}`,
               ),
             )
             .join("") || `<p class="empty">${say("Not checked yet.")}</p>`
         }<p class="empty">${say("Less than {0} days left: then the automatic renewal has probably failed.", S.cert_days)}</p></section>`
   }
  </div>
  ${
    !has("protection") ? "" : X.guards.map(guard).join("") || `<p class="empty">${say("No data about attack protection yet.")}</p>`
  }${X.errors
    .filter(e => e !== "updates" && !X.guards.some(g => g.id === e))
    .map(() => `<p class="empty">${say("Attack protection cannot be queried right now.")}</p>`)
    .join("")}</div>`;
};
