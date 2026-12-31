"use strict";
// Search over all settings

let finding = ""; // what is typed into the search
/** Every setting with its place, read from the sections themselves so that none can be forgotten. */
function index() {
  const out = [],
    box = document.createElement("template");
  every = true;
  try {
    for (const t of Object.keys(TABS)) {
      if (t === "info" && !INFO) {
        out.push({t, name: TABS[t], text: "", key: "", part: ""});
        continue;
      }
      box.innerHTML = TAB[t]();
      out.push({t, name: TABS[t], text: "", key: "", part: ""});
      for (const e of box.content.querySelectorAll("h2, .line, .opt, .src label")) {
        const name = (e.matches("h2") ? e : e.querySelector("b, span")).textContent.trim(),
          from = e.closest(".part"),
          i = e.querySelector?.("[name], [data-list], [data-part]");
        if (name && name !== TABS[t])
          out.push({
            t,
            name,
            text: [...(e.querySelectorAll?.("small") || [])].map(x => x.textContent).join(" "),
            key: i?.name || i?.dataset.list || "",
            part: from?.id.slice(5) || "",
            fold: !!e.closest(".more"),
          });
      }
    }
  } finally {
    every = false;
  }
  for (const n of D.environment)
    out.push({t: "", name: n, text: say("Can only be set in the environment, see the documentation."), key: n, part: ""});
  return out;
}
/** What the search found. */
function results() {
  const words = finding.toLowerCase().split(/\s+/).filter(Boolean),
    seen = new Set();
  const hits = index().filter(x => {
    const all = [x.name, x.text, x.key, TABS[x.t] || "", x.part ? PART_TEXT[x.part][0] : ""].join(" ").toLowerCase(),
      id = [x.t, x.part, x.name].join("|");
    return words.every(w => all.includes(w)) && !seen.has(id) && seen.add(id);
  });
  const rank = x => (words.every(w => x.name.toLowerCase().includes(w)) ? 0 : 1);
  return `<section><h2>${say("Search results")}</h2>${
    hits.length
      ? `<div class="hits">${hits
          .sort((a, b) => rank(a) - rank(b))
          .slice(0, 30)
          .map(
            x =>
              `<${
                x.t ? `button type="button" data-hit="${safe(JSON.stringify([x.t, x.part, x.name, x.fold]))}"` : "div"
              }><b>${safe(x.name)}</b><span>${
                x.t
                  ? [TABS[x.t], x.part && x.name !== PART_TEXT[x.part][0] ? PART_TEXT[x.part][0] : ""].filter(Boolean).map(safe).join(", ")
                  : say("Environment")
              }</span>${x.text ? `<small>${safe(x.text)}</small>` : ""}</${x.t ? "button" : "div"}>`,
          )
          .join("")}</div>`
      : `<p class="empty">${say("Nothing found.")}</p>`
  }</section>`;
}
/** Scrolls to an element and marks it for a moment. */
function spot(e) {
  if (!e) return;
  e.scrollIntoView({block: "center"});
  e.classList.add("spot");
  setTimeout(() => e.classList.remove("spot"), 1600);
  e.querySelector("input:not([type=checkbox]), select")?.focus({preventScroll: true});
}
/** Opens a search result. */
function openHit([t, part, name, fold]) {
  finding = "";
  if (fold) unfolded.add(part);
  if (location.hash !== "#settings/" + t) history.replaceState(null, "", "#settings/" + t);
  drawSettings();
  spot(
    [...main.querySelectorAll(part ? `#part-${part} :is(.line, .opt, .src label)` : ".body :is(h2, .line, .opt)")].find(
      e => (e.matches("h2") ? e : e.querySelector("b, span")).textContent.trim() === name,
    ),
  );
}
