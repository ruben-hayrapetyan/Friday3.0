// Friday's keys from any app on Linux (settings.shortcuts), as the Mac app's ShortcutKeeper keeps them
// (Mac/Sources/Shortcuts.swift): "ctrl+alt+cmd+KeyF" is its modifiers and the key's place; cmd is the Super key here.

const MODIFIERS = new Map([["ctrl", "Control"], ["alt", "Alt"], ["shift", "Shift"], ["cmd", "Super"]])
const NAMED = new Map([
  ["Space", "Space"], ["Enter", "Return"], ["Tab", "Tab"], ["Backspace", "Backspace"], ["Minus", "-"], ["Equal", "="],
  ["BracketLeft", "["], ["BracketRight", "]"], ["Backslash", "\\"], ["Semicolon", ";"], ["Quote", "'"], ["Comma", ","],
  ["Period", "."], ["Slash", "/"], ["Backquote", "`"], ["ArrowLeft", "Left"], ["ArrowRight", "Right"],
  ["ArrowUp", "Up"], ["ArrowDown", "Down"],
])

function keyName(code) {
  return NAMED.get(code) ?? /^Key([A-Z])$/.exec(code)?.[1] ?? /^Digit(\d)$/.exec(code)?.[1]
    ?? /^F(?:[1-9]|1\d|2[0-4])$/.exec(code)?.[0] ?? (/^Numpad\d$/.test(code) ? `num${code.slice(6)}` : null)
}

/** A kept key as Electron registers it; null when it can't be one from any app (without Ctrl or Super, it types). */
export function acceleratorOf(kept) {
  if (typeof kept !== "string") return null
  const parts = kept.split("+")
  const key = keyName(parts.pop())
  const modifiers = parts.map((p) => MODIFIERS.get(p))
  if (!key || modifiers.includes(undefined)) return null
  if (!modifiers.includes("Control") && !modifiers.includes("Super")) return null
  return [...modifiers, key].join("+")
}

/** The keys to register, by action: none while they're switched off. */
export function wanted(kept) {
  if (!kept || kept.anywhere === false) return {}
  return Object.fromEntries(["ask_claude", "new_event", "open"].filter((a) => typeof kept[a] === "string").map((a) => [a, kept[a]]))
}

/** Each registered (`register` says whether it could be); what wasn't taken, and why, as `shortcuts_report` has it. */
export function take(keys, register) {
  const refused = {}
  for (const [action, key] of Object.entries(keys).sort(([a], [b]) => (a < b ? -1 : 1))) {
    const accelerator = acceleratorOf(key)
    if (!accelerator) {
      refused[action] = { key, why: "it doesn't work from any app" }
      continue
    }
    let taken = false
    try {
      taken = register(action, accelerator)
    } catch {
      // Electron throws for one it can't read: refused like any other
    }
    if (!taken) refused[action] = { key, why: "this desktop or another app uses it" }
  }
  return refused
}

const RECORDING_MS = 60_000

/** The keys held as Settings has them: looked at each minute and whenever Settings says they changed; what couldn't be
 * taken is said to Friday for that page (`shortcuts_report`). `ways`: settings, send, register, letGo, actions. */
export class KeyKeeper {
  #ways
  #held = null // what was asked for last, as a string; null: none held
  #refused = {}
  #reported = null
  #recordingUntil = 0
  #looking = Promise.resolve()

  constructor(ways) {
    this.#ways = ways
  }

  /** One look after another: two at once would take a key twice. */
  refresh(now = Date.now()) {
    this.#looking = this.#looking.then(() => this.#look(now)).catch(() => {})
    return this.#looking
  }

  /** Settings waits for new keys, or no longer does: Friday's own are let go of meanwhile, so the press reaches the
   * page; for a minute at most, as a page that went away can't say it's done. */
  recording(on, now = Date.now()) {
    this.#recordingUntil = on ? now + RECORDING_MS : 0
    if (on) this.#letGo()
  }

  #letGo() {
    this.#ways.letGo()
    this.#held = null
  }

  async #look(now) {
    const kept = (await this.#ways.settings())?.shortcuts
    if (!kept || now < this.#recordingUntil) return
    const keys = wanted(kept)
    const register = (action, key) => this.#ways.register(key, this.#ways.actions[action])
    if (JSON.stringify(keys) !== this.#held) {
      this.#letGo()
      this.#refused = take(keys, register)
      this.#held = JSON.stringify(keys)
    } else if (Object.keys(this.#refused).length > 0) {
      // only the ones refused, each look, in case they're free now: the others go on working meanwhile
      this.#refused = take(Object.fromEntries(Object.keys(this.#refused).map((a) => [a, keys[a]])), register)
    }
    const said = JSON.stringify(this.#refused)
    if (said !== this.#reported && (await this.#ways.send("shortcuts_report", { taken: this.#refused }))) this.#reported = said
  }
}
