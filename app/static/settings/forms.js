"use strict";
// Forms for services, accounts and the second factor

/** Choice of where a service runs. */
function placeField(s, kind) {
  const live = LIVE?.services?.find(x => x.id === s?.id),
    run = (LIVE?.groups || []).filter(g => g.kind === "container").map(g => g.name);
  // The usual name was filled in by older versions, nobody chose it
  const now = !s || (s.container === kind.container && !run.includes(s.container)) ? "" : s.container,
    found =
      live &&
      {container: `Container ${live.container}`, other: say("other device"), server: say("this server without a container")}[live.place];
  const opt = (v, t) => `<option value="${safe(v)}" ${v === now ? "selected" : ""}>${safe(t)}</option>`;
  return `<select class="in" name="container">${opt(
    "",
    say("Detect automatically") + (!now && found ? ` (${found})` : ""),
  )}${opt("@other", say("Other device"))}${opt(
    "@server",
    say("This server, without a container"),
  )}<optgroup label="${say("Containers on this server")}">${[...new Set([now.startsWith("@") ? "" : now, ...run])]
    .filter(Boolean)
    .sort((a, b) => a.localeCompare(b))
    .map(n => opt(n, n + (run.includes(n) ? "" : " " + say("(not running)"))))
    .join("")}</optgroup></select>`;
}
/** The form for a service. */
function serviceForm(s) {
  const kind = D.kinds.find(k => k.id === (s?.kind || dirty.get("+kind") || D.kinds[0].id)) || {
      name: "",
      container: "",
      need: [],
      labels: {},
    },
    any = kind.id === "generic",
    names = {USER: say("User name"), PASSWORD: say("Password"), TOKEN: say("Token")};
  return `<form data-form="service" data-id="${safe(s?.id || "")}">${
    s
      ? ""
      : line(
          say("Program"),
          `<select class="in" name="kind">${D.kinds
            .map(k => `<option value="${k.id}" ${k === kind ? "selected" : ""}>${safe(k.name)}</option>`)
            .join("")}${D.mfa ? `<option value="+">${say("Describe your own program …")}</option>` : ""}</select>`,
        )
  }${line(
    say("Name"),
    `<input class="in" name="name" required maxlength="60" value="${safe(s?.name || (any ? "" : kind.name))}">`,
    any && !s ? say("For any program with a web address. Shows whether it answers, how fast, and the load of its container.") : "",
  )}${line(
    say("Address"),
    `<input class="in" name="url" required value="${safe(s?.url || "")}" placeholder="http://192.0.2.10:8096" autocapitalize="none" spellcheck="false">`,
  )}
${kind.need
  .map(n =>
    line(
      safe(kind.labels[n] || "") || names[n.split("_").pop()] || say("API key"),
      `<input class="in" type="password" data-secret="${n}" autocomplete="new-password" placeholder="${s?.secrets.includes(n) ? SAVED : ""}">`,
      kind.optional
        ? say("Only needed if the program asks for it.")
        : n.endsWith("_USER")
          ? ""
          : say("Stored encrypted and never shown again."),
    ),
  )
  .join("")}${line(say("Runs on"), placeField(s, kind), say("For CPU and memory next to the name and the note about other devices."))}
<div class="acts"><button class="main">${say("Save")}</button><button type="button" data-check>${say("Check connection")}</button>${
    s
      ? `<button type="button" class="end" data-drop>${say("Remove service")}</button>`
      : `<button type="button" data-row="+">${say("Cancel")}</button>`
  }<span class="result" role="status"></span></div></form>`;
}
/** The form for an account. */
const accountForm = a => `<form data-form="account" data-id="${a?.id || ""}">${
  a ? "" : line(say("Name"), '<input class="in" name="name" required maxlength="60" autocomplete="off" autocapitalize="none">')
}${
  a && a.way !== "local"
    ? ""
    : line(
        say("Role"),
        `<select class="in" name="role">${OPT.role
          .map(([k, t]) => `<option value="${k}" ${k === (a?.role || "read") ? "selected" : ""}>${t}</option>`)
          .join("")}</select>`,
      ) +
      line(
        a ? say("New password") : say("Password"),
        `<input class="in" type="password" name="password" ${a ? "" : "required"} minlength="12" maxlength="200" autocomplete="new-password" placeholder="${a ? say("Unchanged") : ""}">`,
        say("At least 12 characters."),
      )
}
${
  a
    ? tick1('name="blocked"', say("Blocked"), say("Cannot get in any more and is signed out everywhere"), a.blocked) +
      (a.factor ? tick1('name="drop_factor"', say("Remove second factor"), say("If phone and recovery codes are lost"), false) : "")
    : ""
}<div class="acts"><button class="main">${a ? say("Save") : say("Create")}</button>${
  a
    ? `<button type="button" class="end" data-dropaccount>${say("Remove account")}</button>`
    : `<button type="button" data-row="k+">${say("Cancel")}</button>`
}<span class="result" role="status"></span></div></form>`;

/** The form for a new second factor. */
async function factorForm() {
  const form = main.querySelector('[data-form="factor"]');
  try {
    const d = await call("POST", "/api/me/factor/seed");
    form.innerHTML = `${seedBox(d)}${line(
      say("Code from the app"),
      '<input class="in" name="code" required inputmode="numeric" maxlength="7" autocomplete="one-time-code">',
    )}${line(
      say("Password"),
      '<input class="in" type="password" name="password" required autocomplete="current-password">',
    )}<div class="acts"><button class="main">${say("Set up")}</button><button type="button" data-row="f">${say("Cancel")}</button><span class="result" role="alert"></span></div>`;
  } catch (e) {
    form.textContent = e.error;
  }
}
/** What a service form contains. */
const serviceData = form => {
  const s = D.services.find(x => x.id === form.dataset.id);
  return {
    kind: s?.kind || form.elements.kind.value,
    name: form.elements.name.value,
    url: form.elements.url.value,
    container: form.elements.container.value,
    secrets: Object.fromEntries([...form.querySelectorAll("[data-secret]")].filter(x => x.value).map(x => [x.dataset.secret, x.value])),
  };
};
