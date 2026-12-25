// The window until Friday answers; with ?why=, what kept it from starting.
const why = new URLSearchParams(location.search).get("why")
if (why) {
  document.getElementById("title").textContent = "Friday didn't start"
  document.getElementById("why").textContent = why
  for (const id of ["why", "again"]) document.getElementById(id).hidden = false
}
document.getElementById("again").addEventListener("click", () => window.webkit.messageHandlers.friday.postMessage({ again: true }))
