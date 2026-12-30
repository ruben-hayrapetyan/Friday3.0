import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import "./styles"
import App, { client } from "./App"
import { command } from "./api/client"
import { FROM_THE_BUILD, setWire } from "./api/wire"
import { tellWindow } from "./lib/windowKeeps"
import { applyLook, loadLook } from "./theme/look"

// What breaks on screen goes to the daemon's log, next to what the server did (at most a handful a session).
let reported = 0
function report(where: string, message: string, detail?: string): void {
  if (reported++ > 12) return
  command("report", { where, message: message.slice(0, 300), detail: detail?.slice(0, 2000) }).catch(() => undefined)
}
window.addEventListener("error", (e) => report(`window ${location.hash}`, e.message, e.error?.stack))
window.addEventListener("unhandledrejection", (e) => {
  const reason = e.reason as { message?: string; stack?: string } | undefined
  report(`promise ${location.hash}`, String(reason?.message ?? e.reason), reason?.stack)
})

applyLook(loadLook()) // before the first draw: put on after it, a light page opened dark for a moment (23 Dec, the audit)
tellWindow()

function draw(): void {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}

// Friday with no server (`vite build --mode page`) answers from inside the page; other builds carry none of it.
if (import.meta.env.MODE === "page")
  void import("./page/start").then(async ({ inPage, firstAnswers }) => {
    setWire(inPage())
    for (const [asked, said] of Object.entries(await firstAnswers())) client.setQueryData([asked], said, { updatedAt: FROM_THE_BUILD })
    draw()
  })
else draw()
