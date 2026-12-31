"use strict";
const panel = document.getElementById("panel"),
  foot = document.getElementById("foot");
const ABOUT = say("Processes, containers and services of this server at a glance.");
document.getElementById("tongues").innerHTML = Object.entries(LANGUAGES)
  .map(([k, n]) => `<button type="button" class="link" lang="${k}" data-speak="${k}" aria-pressed="${k === LANG}">${n}</button>`)
  .join("");
document.getElementById("tongues").addEventListener("click", e => {
  if (e.target.dataset.speak) speak(e.target.dataset.speak);
});
let gate = {ways: []},
  name = "",
  mods = [];
/** An input field with its label. */
const f = (label, id, attr = "", hint = "") =>
  `<label class="f"><span>${label}</span><input class="in" name="${id}" required ${attr}>${hint ? `<small>${hint}</small>` : ""}</label>`;
const CODE = 'autocomplete="one-time-code" autocapitalize="characters" autocorrect="off" spellcheck="false"';
/** The four steps of the setup. */
const steps = n =>
  `<ol class="steps">${[say("One-time code"), say("Admin account"), say("Second factor"), say("Views")]
    .map((t, i) => `<li ${i === n ? 'aria-current="step"' : ""}><span>${t}</span><span>${i < n ? say("done") : ""}</span></li>`)
    .join("")}</ol>`;
/** Shows a form. send gets its values and may throw an error, which appears above the first field. */
function show(title, body, button, send, text = ABOUT, more = "") {
  foot.textContent = text;
  panel.innerHTML = `<h1>${title}</h1><form>${body}<p class="err" role="alert" hidden></p>${
    button ? `<button class="main">${button}</button>` : ""
  }</form>${more}`;
  const form = panel.querySelector("form"),
    err = form.querySelector(".err");
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const b = form.querySelector(".main");
    if (b.disabled) return;
    b.disabled = true;
    err.hidden = true;
    try {
      await send(Object.fromEntries(new FormData(form)));
    } catch (x) {
      if (x.code === 409) return start(x.error);
      err.textContent = x.error || say("Unexpected error.");
      err.hidden = false;
      const bad = form.querySelector(".code,[type=password]");
      if (bad) {
        bad.value = "";
        bad.focus();
      }
    }
    b.disabled = false;
  });
  const field = form.querySelector(".in:not([value])") || form.querySelector(".in");
  if (field) return field.focus();
  form.querySelector(".main")?.focus({preventScroll: true});
  scrollTo(0, 0); // a long list starts at its top, not at the button below
}
/** Leaves for the page itself. */
const done = () => {
  history.replaceState(null, "", "/");
  location.reload();
};
/** Goes on to whatever the server asks for next. */
function next(d) {
  if (d.next === "done") return done();
  name = d.name || name;
  if (d.next === "code") return code(false);
  if (d.next === "enroll") return enroll();
  if (d.next === "account") return account();
}
/** Name and password, and the way to the login service. */
function login(error = "") {
  const local = gate.ways.includes("local"),
    oidc = gate.ways.includes("oidc");
  const other = oidc
    ? `<div class="or"><span class="muted">${
        local ? say("Or with the account of your login service") : say("With the account of your login service")
      }</span><a class="button" href="/oidc/start">${say("Sign in with OIDC")}</a></div>`
    : "";
  const none = gate.denied
    ? `<p class="err">${say("The account {0} has no access to GiggleScope. It is in none of the allowed groups.", safe(gate.denied))}</p>`
    : !local && !oidc
      ? `<p class="err">${say("No access. GiggleScope only opens after signing in through the reverse proxy with an allowed account.")}</p>`
      : "";
  show(
    say("Sign in"),
    none +
      (local
        ? f(say("User name"), "name", 'autocomplete="username" autocapitalize="none" maxlength="100"') +
          f(say("Password"), "password", 'type="password" autocomplete="current-password"')
        : ""),
    local && say("Continue"),
    async v => next(await call("POST", "/api/login", v)),
    ABOUT,
    other,
  );
  if (error) {
    const e = panel.querySelector(".err[role]");
    e.textContent = error;
    e.hidden = false;
  }
}
/** The second factor, from the app or as a recovery code. */
function code(recovery) {
  show(
    recovery ? say("Recovery") : say("Second factor"),
    `<p class="muted">${
      recovery
        ? say("One of the codes that were shown during setup.")
        : `${say("Six-digit code from your authenticator app for the account {0}.", safe(name))}`
    }</p>` +
      (recovery
        ? f(say("Recovery code"), "code", 'maxlength="20" autocomplete="off" autocapitalize="characters" spellcheck="false"')
        : f(say("Code"), "code", `inputmode="numeric" maxlength="7" ${CODE}`).replace('class="in"', 'class="in code"')),
    say("Sign in"),
    async v => next(await call("POST", "/api/login/code", v)),
    ABOUT,
    `<div class="or"><button type="button" class="link" id="swap">${
      recovery ? say("Use the code from the app") : say("Use a recovery code")
    }</button><button type="button" class="link" id="back">${say("Other account")}</button></div>`,
  );
  panel.querySelector("#swap").onclick = () => code(!recovery);
  panel.querySelector("#back").onclick = () => login();
}
/** Setting up the second factor. */
async function enroll() {
  const d = await call("POST", "/api/login/seed").catch(e => (start(e.error), null));
  if (!d) return;
  show(
    say("Second factor"),
    (d.later ? steps(2) : `<p class="muted">${say("This account needs a second factor.")}</p>`) +
      seedBox(d) +
      f(say("Code from the app"), "code", `inputmode="numeric" maxlength="7" ${CODE}`).replace('class="in"', 'class="in code"'),
    say("Continue"),
    async v => {
      const r = await call("POST", "/api/login/enroll", v);
      recovery(r);
    },
    say("Without a second factor the terminal and logs stay locked."),
    d.later ? `<div class="or"><button type="button" id="later">${say("Set up later")}</button></div>` : "",
  );
  if (d.later) panel.querySelector("#later").onclick = () => call("POST", "/api/login/later").then(views, e => start(e.error));
}
/** Shows the recovery codes before going on. */
const recovery = r =>
  show(
    say("Recovery codes"),
    recoveryBox(r.recovery),
    say("I have saved them"),
    async () => (r.setup ? views() : done()),
    say("Best kept in a password manager or on paper."),
  );
/** Setup, step 1. */
const setup = () =>
  show(
    say("Set up GiggleScope"),
    `${steps(0)}<p>${say("The one-time code stands in the log of the container:")}</p><code>${safe(gate.engine)} logs ${safe(gate.container)}</code>` +
      f(
        say("One-time code"),
        "code",
        `maxlength="10" ${CODE.replace("one-time-code", "off")}`,
        say("Valid for 30 minutes. A restart creates a new one."),
      ).replace('class="in"', 'class="in code"'),
    say("Continue"),
    async v => next(await call("POST", "/api/setup/code", v)),
    say("GiggleScope sees all processes of this server. That is why only somebody with access to the server can create the first account."),
  );
/** Setup, step 2. */
const account = () =>
  show(
    say("Admin account"),
    steps(1) +
      f(say("User name"), "name", 'autocomplete="username" autocapitalize="none" maxlength="60"') +
      f(
        say("Password"),
        "password",
        'type="password" autocomplete="new-password" minlength="12" maxlength="200"',
        say("At least 12 characters. A sentence is better than special characters."),
      ) +
      f(say("Repeat password"), "again", 'type="password" autocomplete="new-password"'),
    say("Continue"),
    async v => {
      if (v.password !== v.again) throw {error: say("The two passwords differ.")};
      next(await call("POST", "/api/setup/account", {name: v.name, password: v.password}));
    },
    say("Further accounts and OIDC can be added later in the settings."),
  );
/** Setup, step 4. */
async function views() {
  const d = await call("GET", "/api/settings").catch(() => null);
  if (!d) return done();
  mods = d.modules;
  show(
    say("Views"),
    `${steps(3)}<p class="muted">${say("Preselected is what was found on this server.")}</p><div>${partList(mods, false)}</div>`,
    say("Done"),
    async () => {
      const r = await call("PUT", "/api/settings", {modules: chosenParts(panel, mods)});
      if (r.restart) {
        panel.querySelector(".main").textContent = say("Restarting …");
        await restarted();
      }
      done();
    },
    say("Overview, processes, performance and history are always included."),
  );
}
/** Asks what is possible and shows the first form. */
async function start(error = "") {
  try {
    gate = await call("GET", "/api/gate");
  } catch (e) {
    return (
      show(say("Sign in"), "", say("Try again"), start, ABOUT),
      (panel.querySelector(".err").textContent = e.error),
      (panel.querySelector(".err").hidden = false)
    );
  }
  gate.setup ? setup() : login(error);
}
const NOTE = {
  "#oidc-failed": say("Signing in through the login service did not work. The log of the container says more."),
  "#oidc-group": say("This account has no access to GiggleScope. It is in none of the allowed groups."),
};
const note = NOTE[location.hash] || "";
if (note) history.replaceState(null, "", "/");
start(note);
