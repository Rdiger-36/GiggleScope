"use strict";
// Terminal

// The terminal stays connected when the view changes, so it lives next to the main area and is never redrawn
VIEWS.terminal = () => "";
const KEYS = {esc: "\x1b", tab: "\t", c: "\x03", d: "\x04", up: "\x1b[A", down: "\x1b[B"},
  term = $("#term");
/** Shows or hides the terminal. */
function showTerm() {
  const on = view === "terminal";
  term.hidden = !on;
  main.hidden = on;
  if (!on) return;
  let f = term.querySelector("iframe");
  if (!f) {
    f = document.createElement("iframe");
    f.title = say("Terminal");
    f.src = "/terminal/";
    f.onload = () => f.contentWindow.focus();
    term.append(f);
  }
  f.contentWindow?.focus();
}
term.addEventListener("click", e => {
  const b = e.target.closest("button"),
    f = term.querySelector("iframe");
  if (!b) return;
  if (b.id === "termend") {
    f?.remove();
    location.hash = "overview";
    return;
  }
  const t = f?.contentWindow?.term;
  t?.input?.(KEYS[b.dataset.key], true);
  t?.focus();
});
