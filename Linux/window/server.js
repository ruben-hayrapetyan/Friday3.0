// Friday's server on this computer (its own systemd service), as the Mac app talks to its own (Mac/Sources/Server.swift).
import { readFileSync } from "node:fs"

/** Nobody but you listens on that port, as Linux lists it (Linux/ask.py `mine`, the same): another person's Friday on
 * this computer isn't asked, or told, anything. Where it doesn't say, yes. */
export function mine(port, proc = process.env.FRIDAY_PROC || "/proc", me = process.getuid?.()) {
  for (const table of ["tcp", "tcp6"]) {
    let rows = []
    try {
      rows = readFileSync(`${proc}/net/${table}`, "utf8").split("\n").slice(1)
    } catch {
      continue
    }
    for (const row of rows) {
      const [, local, , state, , , , uid] = row.trim().split(/\s+/)
      if (state === "0A" && parseInt(local.split(":")[1], 16) === Number(port) && Number(uid) !== me) return false
    }
  }
  return true
}

/** Where your Friday answers: run.sh picks it as Friday starts (Linux/ask.py `port`), kept in Friday's folder. */
export function keptPort(root) {
  try {
    return /^\d+$/.exec(readFileSync(`${root}/port`, "utf8").trim())?.[0] ?? "8765"
  } catch {
    return "8765"
  }
}

export class FridayServer {
  patience = 5000

  /** `port`: read each time, since Friday may start on another (Linux/run.sh). */
  constructor(port) {
    this.port = port
  }

  get base() {
    return `http://127.0.0.1:${this.port()}`
  }

  /** A query's answer; null when your Friday isn't answering. */
  async get(query) {
    return (await this.ask(query)).said
  }

  /** The same, and with no answer whether your Friday is there and only `busy`: late, or with something else to say. A
   * connection refused or broken off (fetch's TypeError) is one that has gone. */
  async ask(query) {
    if (!mine(this.port())) return { said: null, busy: false }
    try {
      const answer = await fetch(`${this.base}/api/q/${query}`, { signal: AbortSignal.timeout(this.patience) })
      return answer.ok ? { said: await answer.json(), busy: false } : { said: null, busy: true }
    } catch (why) {
      return { said: null, busy: why.name !== "TypeError" }
    }
  }

  /** A command; whether it was done. */
  async send(command, body = {}) {
    return isDone(await this.post(command, body))
  }

  /** A command's answer, {status, said}; null for none. Tries with one `key` are one command: Friday does it once. */
  async post(command, body = {}, key = null) {
    if (!mine(this.port())) return null
    try {
      const answer = await fetch(`${this.base}/api/c/${command}`, {
        method: "POST",
        headers: { "content-type": "application/json", "X-Friday-Client": "linux", ...(key && { "Idempotency-Key": key }) },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(this.patience * 2),
      })
      return { status: answer.status, said: await answer.json() }
    } catch {
      return null
    }
  }
}

/** Whether a command's answer (`post`) says it was done. */
export const isDone = (answer) => answer?.status === 200 && answer.said?.result !== undefined

/** Friday's own page, the only kind the window shows. */
export function isFridays(url, base) {
  try {
    return new URL(url).origin === base && !new URL(url).username
  } catch {
    return false
  }
}

const OUTSIDE = new Set(["https:", "http:", "mailto:", "tel:"])

/** A link the desktop may open: never a file, or another app's own kind of link. */
export function opensOutside(url) {
  try {
    return OUTSIDE.has(new URL(url).protocol)
  } catch {
    return false
  }
}
