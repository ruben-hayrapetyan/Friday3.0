// Programs the window runs: friday-open, systemctl, busctl.
import { spawn } from "node:child_process"

/** A program started: `done` once it's over, whether it did it and what it said on its errors; `end` ends it with all it
 * started (a group of their own), as after `most`: friday-open's own waits go on without it otherwise. */
export function started(program, args, most = 600_000) {
  const child = spawn(program, args, { detached: true, stdio: ["ignore", "ignore", "pipe"] })
  let said = ""
  let over = false
  child.stderr.setEncoding("utf8").on("data", (words) => (said += words))
  const done = new Promise((resolve) => {
    const finish = (ok) => {
      over = true
      clearTimeout(late)
      resolve({ ok, said: said.trim() })
    }
    child.once("error", () => finish(false)) // no such program
    child.once("close", (code) => finish(code === 0))
  })
  const end = () => {
    try {
      if (!over) process.kill(-child.pid)
    } catch {
      // over this very moment
    }
    return done
  }
  const late = setTimeout(end, most)
  return { done, end }
}
