// Friday's keyboard shortcuts (21 Dec, approved: UI/shortcuts/index.html; the user's recording of 20 Dec): the in-app
// keys, Friday's unless you changed one (settings.shortcuts.keys), and the keys from any app, which the Mac app
// registers (settings.shortcuts). A shortcut is its modifiers, in order, and its key: "cmd+k", "n", "space" as the key
// types it; one from any app names the key's place on the keyboard ("ctrl+alt+cmd+KeyF"), as the Mac registers it.

export type InAppAction =
  | "palette"
  | "quickAdd"
  | "shove"
  | "pace"
  | "timer"
  | "day"
  | "three"
  | "week"
  | "month"
  | "previous"
  | "next"
  | "drawer"
  | "undo"
  | "inboxAccept"
  | "inboxEdit"
  | "inboxReject"

/** The ones you can change, as Settings → Shortcuts lists them, with Friday's own keys. */
export const IN_APP: { action: InAppAction; label: string; key: string }[] = [
  { action: "palette", label: "Search everything", key: "cmd+k" },
  { action: "quickAdd", label: "Add a to-do", key: "n" },
  { action: "shove", label: "Shove: take time back", key: "s" },
  { action: "pace", label: "Change pace", key: "p" },
  { action: "timer", label: "Start or pause the timer", key: "space" },
  { action: "day", label: "Day", key: "d" },
  { action: "three", label: "3 days", key: "3" },
  { action: "week", label: "Week", key: "w" },
  { action: "month", label: "Month", key: "m" },
  { action: "previous", label: "Earlier period", key: "[" },
  { action: "next", label: "Later period", key: "]" },
  { action: "drawer", label: "Show or hide the to-do list", key: "t" },
  { action: "undo", label: "Undo", key: "cmd+z" },
  { action: "inboxAccept", label: "Accept, in the Inbox", key: "a" },
  { action: "inboxEdit", label: "Edit, in the Inbox", key: "e" },
  { action: "inboxReject", label: "Reject, in the Inbox", key: "r" },
]

const DIGITS = ["1", "2", "3", "4", "5", "6", "7", "8", "9"]

/** The ones that stay as they are: listed, not changed, and theirs alone (`holds`; `inbox`, only in the Inbox). */
export const FIXED: { label: string; keys: string[]; note?: string; holds: string[]; inbox?: boolean }[] = [
  { label: "Search everything, as on a Mac", keys: ["⌘", "F"], holds: ["cmd+f"] },
  { label: "Move the selected block by 15 minutes", keys: ["↑", "↓"], holds: ["arrowup", "arrowdown"] },
  { label: "Open the selected block's to-do", keys: ["Enter"], holds: ["enter"] },
  { label: "Close a panel", keys: ["Esc"], holds: ["escape"] },
  { label: "The next or previous message in the Inbox", keys: ["↑", "↓"], note: "J and K too", holds: ["j", "k"], inbox: true },
  { label: "Answer how much of a task you did, in the Inbox", keys: ["1", "2", "3", "4"], holds: DIGITS.slice(0, 4), inbox: true },
  { label: "Show or hide a hidden calendar", keys: ["⌥", "⌘", "1–9"], note: "in the order of the title row's buttons", holds: DIGITS.map((d) => `alt+cmd+${d}`) },
  // the Go menu's (24 Dec, the user's answer: they were ⌥⌘1–6, the calendars' own)
  { label: "Plan, To-do, Projects, Inbox, Insights, Rules", keys: ["⌃", "⌘", "1–6"], note: "in Friday's Mac app", holds: DIGITS.slice(0, 6).map((d) => `ctrl+cmd+${d}`) },
]

// The calendar's own: they do nothing in the Inbox, so its keys don't get in their way.
const ON_THE_CALENDAR = new Set<InAppAction>(["day", "three", "week", "month", "previous", "next"])

/** What a key that stays does, where this action would want it; null when it's free of them. */
export function stays(action: InAppAction, key: string): string | null {
  return FIXED.find((f) => f.holds.includes(key) && !(f.inbox && ON_THE_CALENDAR.has(action)))?.label ?? null
}

export type AnywhereAction = "open" | "new_event" | "ask_claude"

/** The keys from any app, with Friday's own: none of them one of macOS's (input sources, Spotlight, typing). */
export const ANYWHERE: { action: AnywhereAction; label: string; key: string }[] = [
  { action: "open", label: "Open Friday, or tuck it away", key: "ctrl+alt+cmd+KeyF" },
  { action: "new_event", label: "New event", key: "ctrl+alt+cmd+KeyN" },
  { action: "ask_claude", label: "Ask Claude", key: "ctrl+alt+cmd+KeyA" },
]

export function keymap(keys: Partial<Record<string, string>> | undefined): Record<InAppAction, string> {
  return Object.fromEntries(IN_APP.map((k) => [k.action, keys?.[k.action] ?? k.key])) as Record<InAppAction, string>
}

type Press = { key: string; code?: string; keyCode?: number; metaKey?: boolean; ctrlKey?: boolean; altKey?: boolean; shiftKey?: boolean }

/** The key as it types ("n", "space", "["); "plus" for +, which joins a shortcut's parts. With ⌥ a Mac types another
 * character ("ß" for S) or none yet ("Dead" for E): the letter or digit is the key's own, which keyCode has in your
 * keyboard's layout. */
function typed(e: Press): string {
  const own = e.altKey && e.keyCode ? String.fromCharCode(e.keyCode) : ""
  if (/^[A-Z0-9]$/.test(own)) return own.toLowerCase()
  return e.key === " " ? "space" : e.key === "+" ? "plus" : e.key.toLowerCase()
}

/** An in-app press as kept: ⌘ on a Mac and Ctrl elsewhere the same, then the key. Held together they're a shortcut of
 * their own (24 Dec, the user's answer: ⌃⌘1 opens Plan in the Mac app, and isn't ⌘1). */
export function pressed(e: Press): string {
  const key = typed(e)
  return `${e.metaKey && e.ctrlKey ? "ctrl+" : ""}${e.altKey ? "alt+" : ""}${e.metaKey || e.ctrlKey ? "cmd+" : ""}${key}`
}

/** A press for a key from any app: every modifier, and the key's place on the keyboard (KeyboardEvent.code). */
export function placed(e: Press): string {
  const mods = `${e.ctrlKey ? "ctrl+" : ""}${e.altKey ? "alt+" : ""}${e.shiftKey ? "shift+" : ""}${e.metaKey ? "cmd+" : ""}`
  return `${mods}${e.code ?? e.key}`
}

/** A key from any app as the same press is in Friday ("alt+cmd+KeyG": "alt+cmd+g"); null when Friday's own can't be it:
 * those don't tell ⌃ alone from ⌘ and don't look at ⇧, so ⌘K still works beside one with either. */
export function asInApp(key: string): string | null {
  const mods = key.split("+")
  const code = mods.pop() ?? ""
  if ((mods.includes("ctrl") && !mods.includes("cmd")) || mods.includes("shift")) return null
  const typed = /^(?:Key|Digit)(.)$/.exec(code)?.[1] ?? (/^(Arrow\w+|Enter|Tab|Space)$/.test(code) ? code : NAMED[code])
  return typed ? `${mods.map((m) => `${m}+`).join("")}${typed.toLowerCase()}` : null
}

export function actionOf(map: Record<InAppAction, string>, key: string): InAppAction | null {
  return (Object.keys(map) as InAppAction[]).find((a) => map[a] === key) ?? null
}

/** The other action a key is already, if any. */
export function clash<A extends string>(map: Record<A, string>, action: A, key: string): A | null {
  return (Object.keys(map) as A[]).find((a) => a !== action && map[a] === key) ?? null
}

const MODS: Record<string, string> = { ctrl: "⌃", alt: "⌥", shift: "⇧", cmd: "⌘" }
const NAMED: Record<string, string> = {
  space: "Space", Space: "Space", plus: "+", enter: "Enter", Enter: "Enter", escape: "Esc", tab: "Tab", Tab: "Tab",
  arrowup: "↑", arrowdown: "↓", arrowleft: "←", arrowright: "→", ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→",
  Backquote: "`", Minus: "-", Equal: "=", BracketLeft: "[", BracketRight: "]", Backslash: "\\", Semicolon: ";", Quote: "'",
  Comma: ",", Period: ".", Slash: "/",
}

/** As the Mac writes it: ⌃ ⌥ ⇧ ⌘ and the key, one cap each. */
export function caps(shortcut: string): string[] {
  const parts = shortcut.split("+")
  const key = parts.pop() ?? ""
  const name = NAMED[key] ?? key.replace(/^Key/, "").replace(/^Digit/, "").replace(/^Numpad/, "")
  return [...parts.map((m) => MODS[m] ?? m), name.length === 1 ? name.toUpperCase() : name]
}

/** A shortcut in a sentence: "⌘K". */
export const said = (shortcut: string): string => caps(shortcut).join("")

/** Keys that only modify: a press of one alone isn't a shortcut yet. AltGraph is AltGr, as Linux's browsers name it (24
 * Dec, the audit: "[" on a German keyboard, AltGr+8, was kept as "altgraph" before the 8). */
export const ONLY_MODIFIERS = new Set(["Shift", "Control", "Alt", "AltGraph", "Meta", "CapsLock", "NumLock", "ScrollLock", "Fn", "OS"])
