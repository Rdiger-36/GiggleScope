"use strict";
// The sections of the settings and what they contain

const TAB = {
  views: () =>
    `<section><h2>${say("Views and sources")}</h2><p class="muted">${say(
      "What is off is not queried and disappears from the menu. Data already stored stays until it expires.",
    )}</p><div id="parts">${partList(
      D.modules.map(m => (dirty.has("parts") ? {...m, on: dirty.get("parts").includes(m.id)} : m)),
      more,
    )}</div></section>${D.modules.find(m => m.id === "terminal").found ? "" : TERMINAL}`,
  services: () =>
    `<section><h2>${say("Connected services")}</h2>${
      D.services.length
        ? `<table class="t"><thead><tr><th>${say("Name")}</th><th class="wide">${say("Address")}</th><th>${say("State")}</th><th></th></tr></thead><tbody>${D.services
            .map(s => {
              const st = LIVE?.services?.find(x => x.id === s.id),
                open = openRow === s.id;
              return (
                `<tr><td><b>${safe(s.name)}</b></td><td class="wide">${safe(s.url)}</td><td>${st ? dot({ok: "good", error: "bad"}[st.state] || "", safe({ok: say("connected"), wait: say("being queried"), setup: say("credentials missing")}[st.state] || st.error)) : say("switched off")}</td><td>${s.locked ? `<span class="muted">${say("Environment")}</span>` : `<button type="button" class="mini" data-row="${safe(s.id)}" aria-expanded="${open}">${open ? say("Close") : say("Edit")}</button>`}</td></tr>` +
                (open ? `<tr><td colspan="4" class="open">${serviceForm(s)}</td></tr>` : "")
              );
            })
            .join("")}</tbody></table>`
        : `<p class="empty">${say("No service connected yet.")}</p>`
    }${
      openRow === "+"
        ? `<div class="open">${serviceForm(null)}</div>`
        : `<div class="acts"><button type="button" data-row="+">${say("Add service")}</button></div>`
    }</section><section><h2>${say("Your own programs")}</h2><p class="muted">${say(
      "Describe in YAML which values a program shows. Edit, check and try them right here.",
    )}</p>${needMfa()}${programList()}</section>${
      D.faults.length
        ? `<section><h2>${say("Faulty descriptions")}</h2><table class="t"><tbody>${D.faults
            .map(f => `<tr><td><b>${safe(f.file)}</b></td><td>${safe(f.text)}</td></tr>`)
            .join("")}</tbody></table></section>`
        : ""
    }`,
  signin: () => {
    const ways = listOf("LOGIN_WAYS"),
      lock = D.fields.LOGIN_WAYS.locked,
      trust = listOf("TRUSTED_SECOND_FACTOR"),
      tl = D.fields.TRUSTED_SECOND_FACTOR.locked,
      oidc = every || ways.includes("oidc"),
      proxy = every || ways.includes("proxy");
    return `${needMfa()}<section><h2>${say("Allowed ways")}</h2>${tick1(
      'data-list="LOGIN_WAYS" value="local"',
      say("Local accounts"),
      say("User name and password, managed by GiggleScope"),
      ways.includes("local"),
      lock,
    )}${tick1(
      'data-list="LOGIN_WAYS" value="oidc"',
      "OIDC",
      say("Sign-in through a login service of your own, such as Authelia, authentik or Keycloak"),
      ways.includes("oidc"),
      lock,
    )}${tick1(
      'data-list="LOGIN_WAYS" value="proxy"',
      say("Reverse proxy"),
      say("Trusts what a proxy container says"),
      ways.includes("proxy"),
      lock,
    )}<p class="empty">${say("At least one way with an admin account has to stay active.")}</p></section>
${
  !oidc && !proxy
    ? ""
    : `<section><h2>${say("Groups")}</h2>${field("ALLOWED_GROUP", say("Group for admins"))}${field(
        "READ_GROUP",
        say("Group for viewing only"),
        say("Empty: whoever is in no admin group does not get in."),
      )}</section>`
}
${
  !oidc
    ? ""
    : `<section><h2>OIDC</h2>${field("OIDC_ISSUER", say("Issuer"), say("For example https://auth.example.com"))}${field(
        "OIDC_CLIENT_ID",
        say("Client ID"),
      )}${hidden("OIDC_CLIENT_SECRET", say("Client secret"))}${field("OIDC_SCOPES", say("Scopes"))}${field(
        "OIDC_GROUPS_CLAIM",
        say("Field with the groups"),
      )}${line(
        say("Redirect address"),
        `<input class="in" readonly value="${safe((D.fields.PUBLIC_URL.value || location.origin).replace(/\/$/, ""))}/oidc/callback">`,
        say("Enter it like this at the login service."),
      )}<div class="acts"><button type="button" data-oidc>${say("Check connection")}</button><span class="result" role="status"></span></div></section>`
}
<section><h2>${say("Reverse proxy")}</h2>${field(
      "PROXY_CONTAINER",
      say("Container of the proxy"),
      say("Tells visitors apart by their address. Without it failed sign-ins lock out everybody at once."),
    )}${
      !proxy
        ? ""
        : `${field("USER_HEADER", say("Header with the user"))}${field("GROUPS_HEADER", say("Header with the groups"))}${field(
            "NAME_HEADER",
            say("Header with the name"),
          )}`
    }</section>
<section><h2>${say("Protection")}</h2>${field("SESSION_HOURS", say("Sign out after"), "", OPT.hours)}${field(
      "SECOND_FACTOR",
      say("Second factor for local accounts"),
      "",
      OPT.factor,
    )}${
      !oidc
        ? ""
        : tick1(
            'data-list="TRUSTED_SECOND_FACTOR" value="oidc"',
            say("OIDC asks for the second factor itself"),
            say("Opens terminal and logs even if the login service does not report the second factor"),
            trust.includes("oidc"),
            tl,
          )
    }${
      !proxy
        ? ""
        : tick1(
            'data-list="TRUSTED_SECOND_FACTOR" value="proxy"',
            say("The proxy asks for the second factor itself"),
            say("Opens terminal and logs for sign-ins through the proxy"),
            trust.includes("proxy"),
            tl,
          )
    }</section>`;
  },
  accounts:
    () => `${needMfa()}<section><h2>${say("Accounts")}</h2><table class="t"><thead><tr><th>${say("Name")}</th><th>${say("Role")}</th><th class="wide">${say("Way")}</th><th class="wide">${say("Second factor")}</th><th class="wide">${say("Last seen")}</th><th></th></tr></thead><tbody>${D.accounts
      .map(a => {
        const open = openRow === "k" + a.id;
        return (
          `<tr><td><b>${safe(a.name)}</b></td><td>${a.role === "admin" ? say("Admin") : say("View only")}${a.blocked ? say(", blocked") : ""}</td><td class="wide">${a.way === "local" ? say("local") : "OIDC"}</td><td class="wide">${a.way !== "local" ? say("at the login service") : a.factor ? say("set up") : say("missing")}</td><td class="wide">${ago(a.seen)}</td><td>${a.own ? `<a href="#settings/account">${say("My account")}</a>` : `<button type="button" class="mini" data-row="k${a.id}" aria-expanded="${open}" ${D.mfa ? "" : "disabled"}>${open ? say("Close") : say("Edit")}</button>`}</td></tr>` +
          (open ? `<tr><td colspan="6" class="open">${accountForm(a)}</td></tr>` : "")
        );
      })
      .join("")}</tbody></table>
${
  openRow === "k+"
    ? `<div class="open">${accountForm(null)}</div>`
    : `<div class="acts"><button type="button" data-row="k+" ${D.mfa ? "" : "disabled"}>${say("Create account")}</button></div>`
}<p class="empty">${say(
      "View only: without terminal, logs, visits and settings. Whoever comes through the proxy does not appear here.",
    )}</p></section>`,
  alerts: () => {
    const used = Object.keys(CHANNEL).filter(c => D.channels.includes(c) || openRow === "c" + c),
      quiet = listOf("QUIET_ALERTS"),
      ql = D.fields.QUIET_ALERTS.locked;
    return `<section><h2>${say("Delivery")}</h2>${
      used.length
        ? `<table class="t"><thead><tr><th>${say("Channel")}</th><th class="wide">${say("Target")}</th><th>${say("State")}</th><th></th></tr></thead><tbody>${used
            .map(c => {
              const open = openRow === "c" + c,
                on = D.channels.includes(c),
                bad = (LIVE?.push_error || "").includes(c + ":");
              return (
                `<tr><td><b>${c}</b></td><td class="wide">${safe(CHANNEL[c][0] ? D.fields[CHANNEL[c][0]].value : say("not shown"))}</td><td>${on ? dot(bad ? "bad" : "good", bad ? say("last one not delivered") : say("set up")) : dot("", say("incomplete"))}</td><td><button type="button" class="mini" data-row="c${c}" aria-expanded="${open}">${open ? say("Close") : say("Edit")}</button></td></tr>` +
                (open
                  ? `<tr><td colspan="4" class="open">${CHANNEL[c][1]()}<div class="acts"><button type="button" data-test="${c}" ${on ? "" : "disabled"}>${say("Send test message")}</button><span class="result" role="status">${on ? "" : say("Save first, then test.")}</span></div></td></tr>`
                  : "")
              );
            })
            .join("")}</tbody></table>`
        : `<p class="empty">${say("Alerts appear on the page only.")}</p>`
    }
${line(
  say("Add channel"),
  `<select class="in" data-add><option value="">${say("Choose")}</option>${Object.keys(CHANNEL)
    .filter(c => !used.includes(c))
    .map(c => `<option value="${c}">${c === "Webhook" ? say("Discord, Slack, Mattermost, webhook") : c}</option>`)
    .join("")}</select>`,
  say("Every alert goes to all channels."),
)}${field(
      "ALERT_LANGUAGE",
      say("Language of the messages"),
      say("For everything that is sent through a channel."),
      Object.entries(LANGUAGES),
    )}</section>
<section><h2>${say("Limits")}</h2>${field("LIMIT_DISK", say("Storage almost full from"), "", OPT.disk)}${field(
      "LIMIT_CPU",
      say("High CPU load from"),
      say("On average over 30 minutes."),
      OPT.disk,
    )}${field("LIMIT_CERT", say("Certificate expires in"), "", OPT.cert)}</section>
<section><h2>${say("What is reported")}</h2><p class="muted">${say(
      "Without a check mark the alert appears on the page only.",
    )}</p>${D.alerts
      .map((a, i) => tick1(`data-kind1="${i}"`, a.name, a.text, !a.keys.every(k => quiet.includes(k)), ql))
      .join("")}</section>`;
  },
  tile: () => {
    const [address, frame] = tileLinks();
    const show = listOf("TILE_SHOW"),
      lock = D.fields.TILE_SHOW.locked,
      path = "/" + (D.fields.TILE_PATH.value || D.fields.TILE_PATH.default),
      site = D.fields.EMBED_IN.value;
    return `<section><h2>${say("Tile for your dashboard")}</h2><p class="muted">${say(
      "A small page with the most important values, meant for dashboards such as Homarr, Homepage, Dashy or Home Assistant. Add it there as iFrame, website or “embed”. A click on it opens GiggleScope.",
    )}</p>
<h3>${say("Address")}</h3>${copyBox(address)}<h3>${say("As HTML")}</h3>${copyBox(frame)}</section>
<section><h2>${say("Allow embedding")}</h2>${needMfa()}${field(
      "EMBED_IN",
      say("Address of the dashboard"),
      say("For example https://dashboard.example.com. Only this website may embed the tile."),
    )}<p class="empty">${say(
      "{0} Without a key the tile asks for the same sign-in as GiggleScope. The browser only sends it along if both belong to the same domain, such as dashboard.example.com and gigglescope.example.com.",
      site
        ? `${say("Allowed for {0}.", safe(site))}`
        : say("None entered yet: dashboards show an empty area or an error instead of the tile."),
    )}</p></section>
<section><h2>${say("Access with a key")}</h2><p class="muted">${say(
      "With a key the tile works without a sign-in, also on another domain. It opens the values of the tile and nothing else. Programs send it to {0} as {1}.",
      "<code>/api/tile</code>",
      "<code>Authorization: Bearer KEY</code>",
    )}</p>${needMfa()}<p class="empty">${
      D.tile_key
        ? say("A key is set up. A new one replaces it, dashboards then need the new one.")
        : say("No key yet: the tile needs a sign-in.")
    }</p><div class="acts"><button type="button" data-tilekey ${D.mfa ? "" : "disabled"}>${
      D.tile_key ? say("Create a new key") : say("Create key")
    }</button>${
      D.tile_key ? `<button type="button" class="end" data-droptilekey ${D.mfa ? "" : "disabled"}>${say("Remove key")}</button>` : ""
    }<span class="result" role="status"></span></div></section>
<section><h2>${say("Name, address and target")}</h2>${field(
      "TILE_TITLE",
      say("Name"),
      say("Heading of the tile. Empty: no heading."),
    )}${field("TILE_PATH", say("End of the address"), say("Lowercase letters, digits and hyphens. /tile keeps working as well."))}${field(
      "TILE_LINK",
      say("A click opens"),
      say("A complete address. Empty: GiggleScope, with alerts directly the health view."),
    )}</section>
<section><h2>${say("Content")}</h2>${Object.entries(TILE)
      .map(([k, [n, t]]) => tick1(`data-list="TILE_SHOW" value="${k}"`, n, t, show.includes(k), lock))
      .join("")}${field("TILE_LOOK", say("Colors"), "", [
      ["dark", say("Always dark")],
      ["light", say("Always light")],
      ["auto", say("Like the device")],
    ])}${jump("colors", say("Choose the colors of the charts"))}</section>
<section><h2>${say("Preview")}</h2><p class="muted">${say("Shows what is saved.")}</p><iframe class="preview" src="${safe(path)}" title="${say("Preview of the tile")}"></iframe></section>`;
  },
  colors: () => {
    const on = listOf("COLORS_IN"),
      lock = D.fields.COLORS_IN.locked;
    return `<section><h2>${say("Accent color")}</h2><p class="muted">${say(
      "A color of your own applies to dark and light, the default colors have a shade for each. Very light or very dark ones are hard to read as links.",
    )}</p>${colorField("accent")}</section>
<section><h2>${say("Colors of the charts")}</h2>${Object.keys(COLORS)
      .filter(k => k !== "accent")
      .map(colorField)
      .join("")}</section>
<section><h2>${say("Where the charts have these colors")}</h2><p class="muted">${say(
      "Without a check mark the charts there have the accent color, and orange for sending and writing.",
    )}</p>${Object.entries(COLORED)
      .map(([k, [n, t]]) => tick1(`data-list="COLORS_IN" value="${k}"`, n, t, on.includes(k), lock))
      .join("")}</section>`;
  },
  general: () => {
    const lock = D.fields.MOUNTS.locked;
    return (
      tongue() +
      `<section><h2>${say("Server")}</h2>${field(
        "PUBLIC_URL",
        say("Address of the page"),
        say("For links in messages and the sign-in through OIDC."),
      )}${field("NICS", say("Network ports"), say("Empty: all ports with real hardware."))}${field(
        "ROUTER_IP",
        say("Router for device names"),
        say("Address of the router. Empty: names are not looked up."),
      )}${field("PORT_NAMES", say("Names for ports"), say("As port=name, for example 22=SSH,8096=Jellyfin."))}</section>
<section><h2>${say("File systems")}</h2><p class="muted">${say(
        "What appears in overview and tile and warns when space runs low. {0}",
        lock
          ? say("Set by MOUNTS in the environment.")
          : chosenMounts()
            ? ""
            : say("Automatic at the moment: one entry per drive and ZFS pool, without network drives."),
      )}</p><table class="t mounts"><thead><tr><th>${say("Show")}</th><th>${say("Name")}</th><th>${say("Place")}</th><th class="wide">${say("Used")}</th></tr></thead><tbody>${mountRows()
        .map(
          m =>
            `<tr data-path="${safe(m.path)}"><td><input type="checkbox" data-mount1 aria-label="${say("Show {0}", safe(m.path))}" ${m.on ? "checked" : ""} ${lock || m.path.includes(",") ? "disabled" : ""}></td><td><input class="in" data-mname value="${safe(m.name)}" aria-label="${say("Name for {0}", safe(m.path))}" maxlength="40" ${lock || !m.on ? "disabled" : ""}></td><td>${safe(m.path)}<br><span class="muted">${safe([KIND[m.kind] || m.kind || say("Folder"), m.kind === "zfs" ? m.source : "", m.remote ? say("Network drive") : ""].filter(Boolean).join(", "))}</span></td><td class="wide">${m.lost ? say("not found") : m.total ? `${say("{0} of {1}", bytes(m.used), bytes(m.total))}` : ""}</td></tr>`,
        )
        .join("")}</tbody></table>${
        lock
          ? ""
          : `<div class="acts add"><input class="in" id="mpath" placeholder="${say(
              "Further folder, for example /mnt/data",
            )}" aria-label="${say("Path")}"><button type="button" data-mount>${say("Add")}</button>${
              chosenMounts() ? `<button type="button" data-automounts>${say("Choose automatically")}</button>` : ""
            }</div>`
      }</section>
<section><h2>${say("Retention")}</h2>${field("HISTORY_DAYS", say("History"), "", OPT.days)}</section>
<section><h2>${say("Backup")}</h2><div class="acts"><button type="button" data-export>${say("Save settings to a file")}</button><button type="button" data-import>${say("Restore from a file")}</button><input type="file" id="copy" accept=".json,application/json" hidden></div><p class="empty">${say(
        "With your own programs, without passwords, keys and accounts. Services are included for reference only.",
      )}</p></section>`
    );
  },
  changes: () =>
    `<section><h2>${say("Latest changes")}</h2>${
      D.changes.length
        ? `<table class="t"><thead><tr><th>${say("What")}</th><th class="wide">${say("Who")}</th><th>${say("When")}</th></tr></thead><tbody>${D.changes
            .map(c => `<tr><td>${safe(c.what)}</td><td class="wide">${safe(c.who)}</td><td>${ago(c.t)}</td></tr>`)
            .join("")}</tbody></table>`
        : `<p class="empty">${say("None yet.")}</p>`
    }<p class="empty">${say("Values of passwords and keys never appear here.")}</p></section>`,
  info: () => {
    if (!INFO) return `<p class="empty">${say("Loading …")}</p>`;
    const row = (n, v) => `<tr><th scope="row">${n}</th><td>${safe(v)}</td></tr>`,
      link = (p, t) => `<a href="${safe(INFO.project + p)}" target="_blank" rel="noopener noreferrer">${t}</a>`;
    return `<section><h2>GiggleScope ${safe(INFO.version)}${
      INFO.early ? ` <span class="muted">${say("Pre-release")}</span>` : ""
    }</h2><p id="update" role="status">${updateText()}</p><div class="acts"><button type="button" data-update ${INFO.check === "off" ? "disabled" : ""}>${say("Check now")}</button><span class="result" role="status"></span></div></section>
<section><h2>${say("This installation")}</h2><table class="t about"><tbody>${row(say("Image"), INFO.image || say("built locally"))}${row(
      say("Server"),
      `${INFO.system}, Kernel ${INFO.kernel}, ${INFO.machine}`,
    )}${row("Python", INFO.python)}${row(say("Uptime"), dur(INFO.uptime))}${
      INFO.memory == null ? "" : row(say("Memory"), bytes(INFO.memory))
    }${INFO.data == null ? "" : row(say("Stored data"), bytes(INFO.data))}</tbody></table>
<div class="acts"><button type="button" data-diagnostics>${say("Download diagnostics")}</button><button type="button" data-restart>${say("Restart GiggleScope")}</button><span class="result" role="status"></span></div><p class="empty">${say(
      "The diagnostics contain versions, views and names of settings, no values, addresses or credentials. A restart looks anew for what the server offers.",
    )}</p></section>
<section><h2>${say("Updates of GiggleScope")}</h2>${field(
      "UPDATE_CHECK",
      say("Look for a new version"),
      say("Asks GitHub at most every 6 hours while this page is open. Sends nothing about the server and installs nothing."),
      [
        ["on", say("On")],
        ["off", say("Off")],
      ],
    )}</section>
<section><h2>${say("Project")}</h2><p class="links">${link("", say("Source code"))}${link("/releases", say("Releases"))}${link(
      "/blob/main/" + say("docs/configuration.md"),
      say("Documentation"),
    )}${link("/issues/new/choose", say("Report a problem"))}</p></section>`;
  },
  account: () =>
    tongue() +
    `<section><h2>${safe(ME.name)}</h2><p class="muted">${
      ME.role === "admin" ? say("Admin") : say("View only")
    }, ${{local: say("signed in with a local account"), oidc: say("signed in through OIDC"), proxy: say("signed in through the reverse proxy")}[ME.way]}, ${
      ME.mfa ? say("with a second factor") : say("without a second factor")
    }</p>${ME.way === "proxy" ? "" : `<div class="acts"><button type="button" data-logout>${say("Sign out")}</button></div>`}</section>` +
    (ME.way !== "local"
      ? ""
      : `
<section><h2>${say("Second factor")}</h2><p class="muted">${
          ME.factor
            ? say("Set up. A new phone replaces the old one, which also creates new recovery codes.")
            : say("Missing. Terminal, logs, accounts and sign-in stay locked.")
        }</p>${
          openRow === "f"
            ? '<form class="open" data-form="factor"></form>'
            : `<div class="acts"><button type="button" data-row="f">${ME.factor ? say("Set up again") : say("Set up")}</button></div>`
        }</section>
<section><h2>${say("Password")}</h2>${
          openRow === "p"
            ? `<form class="open" data-form="password">${line(
                say("Current password"),
                '<input class="in" type="password" name="old" required autocomplete="current-password">',
              )}${line(
                say("New password"),
                '<input class="in" type="password" name="new" required minlength="12" maxlength="200" autocomplete="new-password">',
                say("At least 12 characters. Other devices are signed out."),
              )}${line(
                say("Repeat"),
                '<input class="in" type="password" name="again" required autocomplete="new-password">',
              )}<div class="acts"><button class="main">${say("Change")}</button><button type="button" data-row="p">${say("Cancel")}</button><span class="result" role="alert"></span></div></form>`
            : `<div class="acts"><button type="button" data-row="p">${say("Change password")}</button></div>`
        }</section>`) +
    (ME.way === "proxy"
      ? ""
      : `<section><h2>${say("Signed-in devices")}</h2><table class="t"><tbody>${ME.sessions
          .map(
            s =>
              `<tr><td><b>${device(s.agent)}${browser(s.agent) ? ", " + browser(s.agent) : ""}</b><br><span class="muted">${
                s.own ? say("this device") : ago(s.seen)
              }, ${safe(s.ip)}</span></td><td>${
                s.own ? "" : `<button type="button" class="mini" data-end="${safe(s.id)}">${say("Sign out")}</button>`
              }</td></tr>`,
          )
          .join("")}</tbody></table></section>`),
};
/** The result of the update check in words. */
function updateText() {
  const u = UPDATE,
    when = u?.checked ? ` <span class="muted">${say("(checked {0})", ago(u.checked))}</span>` : "";
  if (!u) return say("Looking for a new version …");
  if (u.state === "new")
    return `${dot("info", `<b>${say("Version {0} is available.", safe(u.latest))}</b>`)} ${
      u.url ? `<a href="${safe(u.url)}" target="_blank" rel="noopener noreferrer">${say("What is new?")}</a>` : ""
    }${when}`;
  return (
    {
      off: say("Looking for new versions is off."),
      current: dot("good", say("Up to date.")) + when,
      ahead: `${say("Newer than the latest published version {0}.", safe(u.latest))}` + when,
      none: say("No version is published on GitHub, or the project is not public.") + when,
    }[u.state] || `${say("GitHub was not reachable{0}.", u.why ? ` (${safe(u.why)})` : "")}` + when
  );
}
/** Loads the facts, then asks for a new version. The page does not wait for GitHub. */
async function loadInfo() {
  try {
    INFO = await call("GET", "/api/settings/info");
    if (tab === "info" && !dirty.size) drawSettings();
    UPDATE = await call("GET", "/api/settings/update");
  } catch (e) {
    UPDATE = {state: "error", why: e.error};
  }
  const p = main.querySelector("#update");
  if (p) p.innerHTML = updateText();
}
