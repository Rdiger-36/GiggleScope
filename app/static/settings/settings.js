"use strict";
// Loads, draws and saves the settings and handles their buttons

/** Puts the text next to a button into the clipboard, or at least selects it where the browser does not allow that. */
async function copyText(b) {
  const box = b.previousElementSibling;
  try {
    await navigator.clipboard.writeText(box.textContent);
    b.textContent = say("Copied");
    setTimeout(() => {
      b.textContent = say("Copy");
    }, 1500);
  } catch {
    getSelection().selectAllChildren(box);
  }
}
/** Offers data as a file. */
function download(data, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}
/** Loads the settings and draws the wanted section. */
async function loadSettings(again) {
  if (!again) {
    dirty = new Map();
    openRow = "";
    note = null;
    tab = "";
  }
  try {
    [D, ME, LIVE, FS] = await Promise.all([
      ADMIN ? call("GET", "/api/settings") : null,
      call("GET", "/api/me"),
      call("GET", "/api/now"),
      ADMIN ? call("GET", "/api/mounts").catch(() => null) : null,
    ]);
  } catch (e) {
    if (e.code === 401) return location.reload();
    main.innerHTML = `<div class="pad"><p class="err">${safe(e.error)}</p></div>`;
    return;
  }
  if (view === "settings") drawSettings();
}
/** Draws the current section. */
function drawSettings() {
  const tabs = Object.keys(TABS).filter(t => ADMIN || t === "account"),
    want = location.hash.split("/")[1];
  const wanted = location.hash.split("/")[2];
  if (MORE[wanted] && want === "views") {
    unfolded.add(wanted);
    history.replaceState(null, "", "#settings/views");
    setTimeout(() => spot(main.querySelector("#part-" + wanted)));
  }
  const before = tab;
  tab = tabs.includes(want) ? want : tabs[0];
  const scroll = (before === tab && main.querySelector(".body")?.scrollTop) || 0,
    top = main.scrollTop;
  main.innerHTML = `<div class="set"><div class="side1">${
    ADMIN
      ? `<input type="search" id="find" placeholder="${say("Search")}" aria-label="${say("Search settings")}" value="${safe(finding)}" autocomplete="off" spellcheck="false">`
      : ""
  }<div class="list">${SECTIONS.map(([name, all]) => [name, all.filter(t => tabs.includes(t))])
    .filter(([, all]) => all.length)
    .map(
      ([name, all]) =>
        `<span class="cat">${name}</span>${all
          .map(t => `<a href="#settings/${t}" ${t === tab ? 'aria-current="page"' : ""}>${TABS[t]}</a>`)
          .join("")}`,
    )
    .join("")}</div></div><div class="body"><div>${
    note ? `<div class="note" role="status">${note}</div>` : ""
  }${finding ? results() : TAB[tab]()}</div><div class="save" hidden><span></span><button type="button" data-discard>${say("Discard")}</button><button type="button" class="main" data-save>${say("Save")}</button></div></div></div>`;
  main.querySelector(".body").scrollTop = scroll;
  if (before === tab) main.scrollTop = top;
  main.querySelector(".list [aria-current]").scrollIntoView({block: "nearest", inline: "nearest"});
  if (openRow === "f") factorForm();
  if (tab === "info" && before !== "info") loadInfo();
  bar();
}
VIEWS.settings = () => main.innerHTML;
/** Shows how much is not saved yet. */
function bar(error) {
  const s = main.querySelector(".save"),
    n = [...dirty.keys()].filter(k => k[0] !== "+").length;
  if (!s) return;
  s.hidden = !n;
  s.querySelector("span").textContent = error || (n === 1 ? say("1 change not saved") : say("{0} changes not saved", n));
  s.querySelector("span").classList.toggle("err", !!error);
}
/** Notes a changed setting, or forgets it when it is back at its old value. */
function change(name, value) {
  (D.fields[name] && value === (D.fields[name].value || "")) || (!value && D.secrets[name]) ? dirty.delete(name) : dirty.set(name, value);
  bar();
}
/** Runs an action of a button and shows its result next to it. */
async function act(button, job) {
  const out = button.closest(".acts")?.querySelector(".result"),
    text = button.textContent;
  button.disabled = true;
  mark();
  if (out) {
    out.textContent = say("One moment …");
    out.className = "result";
  }
  try {
    const r = await job();
    if (out?.isConnected) {
      out.textContent = r?.text || "";
      out.className = "result " + (r?.ok === false ? "bad" : "");
    }
  } catch (e) {
    if (out?.isConnected) {
      out.textContent = e.error || say("Failed.");
      out.className = "result bad";
      mark(e.field);
    } else bar(e.error);
  }
  if (button.isConnected) {
    button.disabled = false;
    button.textContent = text;
  }
}
/** Marks the field an error belongs to. */
function mark(name) {
  main.querySelectorAll("[aria-invalid]").forEach(e => e.removeAttribute("aria-invalid"));
  const e = name && main.querySelector(`[name="${CSS.escape(name)}"],[data-secret="${CSS.escape(name)}"]`);
  if (e) {
    e.setAttribute("aria-invalid", "true");
    e.focus();
  }
}
/** After a change: waits for the restart if there is one, then loads everything again. */
async function settle(r) {
  if (r?.restart) {
    const s = main.querySelector(".save span");
    if (s) {
      main.querySelector(".save").hidden = false;
      s.textContent = say("Saved. GiggleScope is restarting …");
      settled = true;
    }
    await restarted();
    location.reload();
    return new Promise(() => {});
  }
  openRow = "";
  dirty = new Map();
  await loadSettings(true);
}
/** Saves all changed settings. */
async function save() {
  const values = Object.fromEntries([...dirty].filter(([k]) => k !== "parts" && k[0] !== "+").map(([k, v]) => [k, v || null]));
  main.querySelectorAll(".save button").forEach(b => (b.disabled = true));
  mark();
  try {
    await settle(await call("PUT", "/api/settings", {values, ...(dirty.has("parts") ? {modules: dirty.get("parts")} : {})}));
  } catch (e) {
    main.querySelectorAll(".save button").forEach(b => (b.disabled = false));
    bar(e.error);
    mark(e.field);
  }
}
main.addEventListener("input", e => {
  if (e.target.id === "find" && view === "settings") {
    finding = e.target.value.trimStart();
    main.querySelector(".body>div").innerHTML = finding.trim() ? results() : TAB[tab]();
    return;
  }
});
main.addEventListener(
  "toggle",
  e => {
    const id = e.target.dataset?.fold;
    if (id) e.target.open ? unfolded.add(id) : unfolded.delete(id);
  },
  true,
);
main.addEventListener("input", e => {
  const n = e.target.name;
  if (view === "settings" && "mname" in e.target.dataset) return readMounts();
  if (view === "settings" && e.target.dataset.color) {
    // Nothing is drawn again here, that would close the color picker
    e.target.nextElementSibling.hidden = false;
    return setTileColor(e.target.dataset.color, e.target.value);
  }
  if (view === "settings" && e.target.matches(".yaml")) {
    dirty.set("+text", e.target.value);
    return checkText(e.target.form);
  }
  if (view === "settings" && !e.target.form && (D?.fields[n] || D?.secrets[n]) && e.target.type !== "checkbox") {
    change(n, e.target.value.trim());
    if (n === "TILE_LOOK") drawSettings(); // the default colors depend on it
  }
});
main.addEventListener("change", async e => {
  if (view !== "settings") return;
  const t = e.target,
    d = t.dataset;
  t.closest(".opt")?.classList.toggle("off", !t.checked);
  if (d.part) {
    if (t.closest(".has"))
      t.closest(".has")
        .nextElementSibling.querySelectorAll("input")
        .forEach(i => {
          i.disabled = "stay" in i.dataset || !t.checked;
        });
    const now = chosenParts(main.querySelector("#parts"), D.modules),
      old = D.modules.filter(m => m.on).map(m => m.id);
    now.length === old.length && now.every(x => old.includes(x)) ? dirty.delete("parts") : dirty.set("parts", now);
    return bar();
  }
  if ("mount1" in d) {
    t.closest("tr").querySelector("[data-mname]").disabled = !t.checked;
    return readMounts();
  }
  if ("speak" in d) return speak(t.value);
  if (d.list) {
    change(d.list, [...main.querySelectorAll(`[data-list="${d.list}"]:checked`)].map(x => x.value).join(",") || "none");
    if (d.list === "LOGIN_WAYS") drawSettings();
    return;
  }
  if (d.kind1) {
    const all = D.alerts.flatMap(a => a.keys),
      own = listOf("QUIET_ALERTS").filter(k => !all.includes(k));
    return change(
      "QUIET_ALERTS",
      [...own, ...[...main.querySelectorAll("[data-kind1]")].flatMap(x => (x.checked ? [] : D.alerts[x.dataset.kind1].keys))].join(","),
    );
  }
  if ("add" in d && t.value) {
    openRow = "c" + t.value;
    return drawSettings();
  }
  if (t.name === "kind" && t.value === "+") {
    openRow = "y+";
    dirty.delete("+kind");
    drawSettings();
    return main.querySelector('[data-form="program"]').scrollIntoView({block: "start"});
  }
  if (t.name === "start") {
    const all = [...D.examples.map(x => x[1]), ...D.programs.filter(x => x.text).map(x => x.text)],
      box = t.form.elements.text;
    if (dirty.has("+text") && !all.includes(box.value) && !confirm(say("Your changes to the text will be lost. Load the template anyway?")))
      return;
    box.value = all[t.value];
    dirty.delete("+text");
    return checkText(t.form);
  }
  if (t.name === "kind") {
    dirty.set("+kind", t.value);
    return drawSettings();
  }
  if (t.id === "copy" && t.files[0]) {
    try {
      const c = JSON.parse(await t.files[0].text());
      if (!c.settings) throw {error: say("This is no backup of GiggleScope.")};
      const r = await call("POST", "/api/settings/copy", {settings: c.settings, programs: c.programs || {}});
      if (r.restart) return settle(r);
      note = say("This backup equals the current state.");
    } catch (x) {
      note = safe(x.error || say("The file cannot be read."));
    }
    drawSettings();
  }
});
main.addEventListener("submit", e => {
  const form = e.target,
    kind = form.dataset.form;
  if (!kind) return;
  e.preventDefault();
  const v = Object.fromEntries(new FormData(form)),
    id = form.dataset.id;
  act(form.querySelector(".main"), async () => {
    if (kind === "service")
      return settle(
        await (id
          ? call("PUT", "/api/settings/services/" + id, serviceData(form))
          : call("POST", "/api/settings/services", serviceData(form))),
      );
    if (kind === "program")
      return settle(
        await (id
          ? call("PUT", "/api/settings/programs/" + id, {text: form.elements.text.value})
          : call("POST", "/api/settings/programs", programData(form))),
      );
    if (kind === "account")
      return settle(
        await (id
          ? call("PUT", "/api/settings/accounts/" + id, {...v, blocked: !!v.blocked, drop_factor: !!v.drop_factor})
          : call("POST", "/api/settings/accounts", v)),
      );
    if (kind === "password") {
      if (v.new !== v.again) throw {error: say("The two new passwords differ.")};
      await call("PUT", "/api/me/password", {old: v.old, new: v.new});
      note = say("Password changed.");
      return settle();
    }
    if (kind === "factor") {
      const r = await call("POST", "/api/me/factor", v);
      document.body.dataset.mfa = "";
      note = recoveryBox(r.recovery);
      return settle();
    }
  });
});
main.addEventListener("click", e => {
  const b = e.target.closest("[data-retry]");
  if (!b) return;
  b.disabled = true;
  call("POST", `/api/settings/services/${encodeURIComponent(b.dataset.retry)}/retry`).catch(x => {
    b.disabled = false;
    b.textContent = x.error || say("Not possible");
  });
});
main.addEventListener("click", e => {
  if (view !== "settings") return;
  const b = e.target.closest("button");
  if (!b) {
    const a = e.target.closest(".list a");
    if (a && finding) {
      finding = "";
      if (a.hash === location.hash || !location.hash.includes("/")) drawSettings();
    }
    return;
  }
  const d = b.dataset,
    form = b.closest("form");
  if (d.row) {
    if (dirty.has("+text") && !confirm(say("Your changes to the text will be lost. Close anyway?"))) return;
    dirty.delete("+text");
    openRow = openRow === d.row ? "" : d.row;
    note = null;
    return drawSettings();
  }
  if (d.hit) return openHit(JSON.parse(d.hit));
  if ("discard" in d) {
    dirty = new Map();
    return drawSettings();
  }
  if ("save" in d) return save();
  if ("check" in d)
    return act(b, () => call("POST", "/api/settings/services/test?ident=" + encodeURIComponent(form.dataset.id), serviceData(form)));
  if ("try" in d) return act(b, () => tryProgram(form));
  if ("dropprogram" in d && confirm(say("Remove this description?")))
    return act(b, async () => settle(await call("DELETE", "/api/settings/programs/" + form.dataset.id)));
  if ("drop" in d && confirm(say("Remove the service? Address and credentials will be deleted.")))
    return act(b, async () => settle(await call("DELETE", "/api/settings/services/" + form.dataset.id)));
  if ("dropaccount" in d && confirm(say("Remove the account?")))
    return act(b, async () => settle(await call("DELETE", "/api/settings/accounts/" + form.dataset.id)));
  if (d.test) return act(b, () => call("POST", "/api/settings/channels/test", {name: d.test}));
  if ("oidc" in d)
    return act(b, () =>
      call("POST", "/api/settings/oidc/test", {values: {OIDC_ISSUER: dirty.get("OIDC_ISSUER") ?? D.fields.OIDC_ISSUER.value}}),
    );
  if (d.end) return act(b, async () => settle(await call("DELETE", "/api/me/sessions/" + d.end)));
  if ("logout" in d)
    return act(b, async () => {
      await call("POST", "/api/logout");
      location.href = "/";
    });
  if ("mount" in d) {
    const p = $("#mpath")
      .value.trim()
      .replace(/(.)\/+$/, "$1");
    if (!p.startsWith("/") || p.includes(",")) return $("#mpath").focus();
    readMounts();
    const now = mounts();
    if (!now.some(m => m[1] === p))
      change("MOUNTS", [...now, [p.split("/").pop().replace(/=/g, " ") || say("System"), p]].map(m => m.join("=")).join(","));
    return drawSettings();
  }
  if ("automounts" in d) {
    change("MOUNTS", "");
    return drawSettings();
  }
  if (d.uncolor) {
    setTileColor(d.uncolor, "");
    b.previousElementSibling.value = tileColor(d.uncolor);
    b.hidden = true;
    return;
  }
  if ("tilekey" in d) {
    if (D.tile_key && !confirm(say("Replace the key? Dashboards with the old one stop showing values."))) return;
    return act(b, async () => {
      note = tileKeyBox((await call("POST", "/api/settings/tile-key")).key);
      D.tile_key = true;
      // No settle() here, it would drop what is typed in but not saved yet
      drawSettings();
      main.querySelector(".body").scrollTop = 0;
    });
  }
  if ("droptilekey" in d && confirm(say("Remove the key? Dashboards that use it stop showing values.")))
    return act(b, async () => {
      await call("DELETE", "/api/settings/tile-key");
      note = null;
      D.tile_key = false;
      drawSettings();
    });
  if ("copy" in d) return copyText(b);
  if ("export" in d) return act(b, async () => download(await call("GET", "/api/settings/copy"), "gigglescope-settings.json"));
  if ("diagnostics" in d)
    return act(b, async () => download(await call("GET", "/api/settings/diagnostics"), "gigglescope-diagnostics.json"));
  if ("update" in d)
    return act(b, async () => {
      UPDATE = await call("GET", "/api/settings/update?force=true");
      main.querySelector("#update").innerHTML = updateText();
    });
  if ("restart" in d)
    return act(b, async () => {
      const r = await call("POST", "/api/settings/restart");
      b.closest(".acts").querySelector(".result").textContent = say("Restarting …");
      return settle(r);
    });
  if ("import" in d) $("#copy").click();
});
addEventListener("beforeunload", e => {
  if (view === "settings" && [...dirty.keys()].some(k => k[0] !== "+" || k === "+text") && !settled) e.preventDefault();
});
// The state of services and channels changes on its own, but nothing may move while somebody edits
setInterval(async () => {
  if (
    view !== "settings" ||
    !["services", "alerts"].includes(tab) ||
    openRow ||
    dirty.size ||
    document.hidden ||
    main.contains(document.activeElement)
  )
    return;
  try {
    LIVE = await call("GET", "/api/now");
  } catch {
    return;
  }
  if (view === "settings" && !openRow && !dirty.size) drawSettings();
}, 4000);
