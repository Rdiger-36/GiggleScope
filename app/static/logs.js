"use strict";
// The window with a log

const logs = $("#logs");
let logId = null,
  logRows = [];
/** Shows the log lines that match the filter. */
const drawLogs = () => {
  const f = $("#logs input").value.toLowerCase(),
    pre = $("#logs pre");
  pre.textContent =
    logRows
      .filter(r => !f || r[1].toLowerCase().includes(f))
      .map(([t, m]) => {
        const d = new Date(t);
        return `${
          isNaN(d) ? t : d.toLocaleString(LOCALE, {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit"})
        }  ${m}`;
      })
      .join("\n") || say("No entries.");
  pre.scrollTop = pre.scrollHeight;
};
/** Opens the log of a container or service. */
async function openLogs(id, name) {
  if (name) {
    $("#logs h2").textContent = `${say("Log: {0}", name)}`;
    $("#logs input").value = "";
  }
  logId = id;
  $("#logs pre").textContent = say("Loading …");
  if (!logs.open) logs.showModal();
  try {
    const r = await (await api("/api/logs?id=" + encodeURIComponent(id))).json();
    if (logId !== id) return;
    if (!Array.isArray(r)) throw 0;
    logRows = r;
    drawLogs();
  } catch {
    logRows = [];
    $("#logs pre").textContent = say("The log cannot be read.");
  }
}
$("#logs input").addEventListener("input", drawLogs);
logs.addEventListener("click", e => {
  if (e.target === logs || e.target.closest("[data-logclose]")) logs.close();
  if (e.target.closest("[data-logreload]")) openLogs(logId);
});
