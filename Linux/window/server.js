// Friday's server on this computer (its own systemd service), as the Mac app talks to its own (Mac/Sources/Server.swift).

export class FridayServer {
  patience = 5000

  constructor(port) {
    this.base = `http://127.0.0.1:${port}`
  }

  /** A query's answer; null when Friday isn't answering. */
  async get(query) {
    try {
      const said = await fetch(`${this.base}/api/q/${query}`, { signal: AbortSignal.timeout(this.patience) })
      return said.ok ? await said.json() : null
    } catch {
      return null
    }
  }

  /** A command; whether it was done. */
  async send(command, body = {}) {
    try {
      const said = await fetch(`${this.base}/api/c/${command}`, {
        method: "POST",
        headers: { "content-type": "application/json", "X-Friday-Client": "linux" },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(this.patience * 2),
      })
      return said.ok && (await said.json()).result !== undefined
    } catch {
      return false
    }
  }
}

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
