"use strict";
// The editor for descriptions of programs

/** The described programs. Those that come with GiggleScope can be adapted, those from the folder only be read. */
function programList() {
  const words = {page: say("Edited here"), built: say("Included"), file: say("File on the server")},
    own = D.programs.filter(p => p.place !== "built"),
    built = D.programs.filter(p => p.place === "built");
  const table = rows =>
    `<table class="t"><tbody>${rows
      .map(p => {
        const row = "y" + p.id,
          open = openRow === row,
          n = D.services.filter(s => s.kind === p.id).length;
        return (
          `<tr><td><b>${safe(p.name)}</b><br><span class="muted">${words[p.place]}${n ? say(", connected") : ""}</span></td><td>${
            p.place === "file" || !D.mfa
              ? ""
              : `<button type="button" class="mini" data-row="${safe(row)}" aria-expanded="${open}">${
                  open ? say("Close") : p.place === "built" ? say("Adapt") : say("Edit")
                }</button>`
          }</td></tr>` + (open ? `<tr><td colspan="2" class="open">${programForm(p)}</td></tr>` : "")
        );
      })
      .join("")}</tbody></table>`;
  return `${own.length ? table(own) : ""}${
    openRow === "y+"
      ? `<div class="open">${programForm(null)}</div>`
      : D.mfa
        ? `<div class="acts"><button type="button" data-row="y+">${say("Add your own program")}</button></div>`
        : ""
  }<details class="help" ${built.some(p => openRow === "y" + p.id) ? "open" : ""}><summary>${say(
    "Adapt included descriptions ({0})",
    built.length,
  )}</summary>${table(built)}</details>`;
}
/** Short help next to the editor. */
const HELP = `<details class="help"><summary>${say("Guide")}</summary><ol><li>${say(
  "Choose a template, adapt the name and the paths below {0}. The paths are in the API description of the program.",
  "<code>requests</code>",
)}</li><li>${say("Enter the address and press “Try it”. All fields the program returns appear below.")}</li><li>${say(
  "Enter matching fields below {0} and {1}, try again, save.",
  "<code>values</code>",
  "<code>lists</code>",
)}</li></ol>
<table class="t"><tbody>${[
  ["requests", say("Paths that are queried, each with a name. Reading only.")],
  [
    "secrets, headers",
    say(
      "Names of the credentials and where they go along, for example {0}. The values never stand in the text.",
      '<code>X-Api-Key: "{api_key}"</code>',
    ),
  ],
  [
    "values",
    say(
      "Key figures: {0} or the number with {1}",
      '<code>{name: Active, value: "{status.active}"}</code>',
      "<code>count: status.items</code>",
    ),
  ],
  [
    "lists",
    say(
      "Entries from {0} with {1}. Paths begin at the entry here.",
      "<code>from</code>",
      "<code>title</code>, <code>text</code>, <code>right</code>, <code>percent</code>",
    ),
  ],
  ["bad, warn", say("When an entry is red or yellow: {0}", "<code>status != Active</code>, <code>temp &gt; 50</code>")],
  [
    say("Paths"),
    say(
      "With dots: {0}. A star stands for all entries: {1}",
      "<code>queue.records.0.title</code>",
      "<code>status.accounts.*.in_use</code>",
    ),
  ],
  [
    say("Formats"),
    say(
      "After a bar: {0}",
      "<code>{temp|0} °C</code>, <code>|sum</code> <code>|count</code> <code>|bytes</code> <code>|bits</code> <code>|rate</code> <code>|date</code> <code>|days</code> <code>|/1000</code> <code>|else open</code>",
    ),
  ],
]
  .map(([a, b]) => `<tr><th scope="row">${a}</th><td>${b}</td></tr>`)
  .join("")}</tbody></table>
<p class="empty">${say(
  "Indent with two spaces. Tab indents, Esc and then Tab leaves the field.",
)} <a href="https://github.com/Rdiger-36/GiggleScope/blob/main/${say("docs/services.md")}" target="_blank" rel="noopener noreferrer">${say("Full description")}</a></p></details>`;
/** Fields for the credentials a description names. Values that were already entered stay. */
function keyFields(need, stored = []) {
  const old = Object.fromEntries([...main.querySelectorAll("#keys [data-secret]")].map(i => [i.dataset.secret, i.value]));
  return need
    .map(n =>
      line(
        safe(n.name),
        `<input class="in" type="password" data-secret="${safe(n.id)}" autocomplete="new-password" value="${safe(old[n.id] || "")}" placeholder="${stored.includes(n.id) ? SAVED : ""}">`,
        say("Stored encrypted and never shown again."),
      ),
    )
    .join("");
}
/** The editor for the description of a program. */
function programForm(p) {
  const s = p && D.services.find(x => x.kind === p.id && !x.locked),
    kind = p && D.kinds.find(k => k.id === p.id),
    starts = [...D.examples, ...D.programs.filter(x => x.text).map(x => [`${say("Copy of {0}", x.name)}`, x.text])];
  return `<form data-form="program" data-id="${safe(p?.id || "")}" data-service="${safe(s?.id || "")}">${
    p
      ? ""
      : line(
          say("Template"),
          `<select class="in" name="start">${starts.map(([n], i) => `<option value="${i}">${safe(n)}</option>`).join("")}</select>`,
        )
  }
<label class="edit"><span>${say("Description")}</span><textarea class="in yaml" name="text" rows="20" required maxlength="30000" spellcheck="false" autocapitalize="none" autocomplete="off" wrap="off">${safe(
    dirty.get("+text") ?? p?.text ?? starts[0][1],
  )}</textarea></label><p class="result" id="yaml" role="status"></p>${HELP}
${line(
  say("Address"),
  `<input class="in" name="url" ${p ? "" : "required"} value="${safe(s?.url || "")}" placeholder="http://192.0.2.10:8096" autocapitalize="none" spellcheck="false">`,
  p ? say("Only for trying it out.") : "",
)}<div id="keys">${keyFields(
    (kind?.need || []).map(n => ({id: n, name: kind.labels[n] || n})),
    s?.secrets,
  )}</div>
<div class="acts"><button class="main">${say("Save")}</button><button type="button" data-try>${say("Try it")}</button>${
    p?.place === "page"
      ? `<button type="button" class="end" data-dropprogram>${p.shipped ? say("Use the included version") : say("Remove program")}</button>`
      : p
        ? ""
        : `<button type="button" data-row="y+">${say("Cancel")}</button>`
  }<span class="result" role="status"></span></div><div id="trial"></div></form>`;
}
/** What the editor contains. */
const programData = form => ({
  text: form.elements.text.value,
  url: form.elements.url.value,
  ident: form.dataset.service,
  secrets: Object.fromEntries([...form.querySelectorAll("[data-secret]")].filter(x => x.value).map(x => [x.dataset.secret, x.value])),
});
let checking = 0,
  settled = false; // settled: everything is saved, only the restart is still running
/** Checks the text a moment after the last key and shows the fields for the credentials it names. */
function checkText(form) {
  clearTimeout(checking);
  checking = setTimeout(async () => {
    const out = form.querySelector("#yaml");
    try {
      const r = await call("POST", "/api/settings/programs/try?program=" + form.dataset.id, {text: form.elements.text.value});
      if (!form.isConnected) return;
      out.textContent = "";
      out.className = "result";
      const now = [...form.querySelectorAll("[data-secret]")].map(i => i.dataset.secret).join();
      if (now !== r.need.map(n => n.id).join())
        form.querySelector("#keys").innerHTML = keyFields(r.need, D.services.find(s => s.id === form.dataset.service)?.secrets);
    } catch (e) {
      if (form.isConnected) {
        out.textContent = e.error;
        out.className = "result bad";
      }
    }
  }, 500);
}
/** Asks the program once and shows the card and all fields of the answer. */
async function tryProgram(form) {
  const box = form.querySelector("#trial");
  box.innerHTML = "";
  if (!form.elements.url.value.trim()) throw {error: say("The address is missing for trying it out."), field: "url"};
  const r = await call("POST", "/api/settings/programs/try?program=" + form.dataset.id, programData(form));
  if (r.ok)
    box.innerHTML = `<h3>${say("What it looks like")}</h3><section class="card"><h2><span class="dot good"></span>${safe(r.name)}</h2><div class="kpis">${r.kpis
      .map(([k, v]) => `<div><b class="num">${safe(v)}</b><span>${safe(k)}</span></div>`)
      .join("")}</div><div class="rows">${r.items.map(i => row(i)).join("")}</div></section>
${
  r.fields.length
    ? `<h3>${say("Fields of the answer")}</h3><p class="muted">${say(
        "This is what they are called in {0} and {1}. Inside a list the part up to the number or star is left out.",
        "<code>values</code>",
        "<code>from</code>",
      )}</p><table class="t fields"><tbody>${r.fields
        .map(([k, v]) => `<tr><td><code>${safe(k)}</code></td><td>${safe(v)}</td></tr>`)
        .join("")}</tbody></table>`
    : ""
}`;
  return r;
}
// The editor indents with Tab and keeps the indentation on Enter. Escape sets Tab free again, so that the keyboard can leave the field
main.addEventListener("keydown", e => {
  const t = e.target;
  if (!t.matches?.(".yaml") || e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
  if (e.key === "Escape") {
    t.dataset.free = "1";
    return;
  }
  if (e.key === "Tab" && !t.dataset.free) {
    e.preventDefault();
    const at = t.selectionStart,
      start = t.value.lastIndexOf("\n", at - 1) + 1;
    if (e.shiftKey) {
      const n = t.value.slice(start).match(/^ {0,2}/)[0].length;
      if (n) {
        t.setSelectionRange(start, start + n);
        document.execCommand("delete");
        t.setSelectionRange(Math.max(start, at - n), Math.max(start, at - n));
      }
    } else document.execCommand("insertText", false, "  ");
  } else if (e.key === "Enter") {
    const before = t.value.slice(t.value.lastIndexOf("\n", t.selectionStart - 1) + 1, t.selectionStart),
      pad = before.match(/^ */)[0];
    if (pad) {
      e.preventDefault();
      document.execCommand("insertText", false, "\n" + pad);
    }
  }
  if (e.key !== "Tab" && e.key !== "Shift") delete t.dataset.free;
});
main.addEventListener("focusout", e => {
  if (e.target.matches?.(".yaml")) delete e.target.dataset.free;
});
