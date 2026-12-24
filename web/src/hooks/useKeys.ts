// Keyboard shortcuts (DESIGN §18.10). Single keys work only when nothing that takes text or a dialog has focus. Which
// key does what is Friday's unless you changed it in Settings → Shortcuts (21 Dec, lib/shortcuts.ts).

import type { QueryClient } from "@tanstack/react-query"
import { useEffect, useRef } from "react"
import { useSettings } from "@/hooks/queries"
import { actionOf, type InAppAction, keymap, pressed, said } from "@/lib/shortcuts"

export type KeyAction =
  | "quickAdd"
  | "palette"
  | "day"
  | "three"
  | "week"
  | "month"
  | "previous"
  | "next"
  | "drawer"
  | "shove"
  | "pace"
  | "timer"
  | "undo"
  | "earlier"
  | "later"
  | "open"

// the selected block's keys, not changed in Settings
const FIXED: Record<string, KeyAction> = { ArrowUp: "earlier", ArrowDown: "later", Enter: "open" }

export interface KeyPress {
  key: string
  keyCode?: number // the key itself where ⌥ types another character
  meta: boolean // ⌘ on a Mac, Ctrl elsewhere
  both?: boolean // ⌃ and ⌘ held together: neither's own keys (⌃⌘1 opens a page in the Mac app)
  alt: boolean
  shift?: boolean
  busy: boolean // focus is in a text field, a dialog or a control that uses the key itself
  modal?: boolean // something is open over the page (setup, a dialog): even ⌘K waits
  searching?: boolean // and it's Search alone: its own key closes it (the user, 27 Oct)
  keys?: Partial<Record<string, string>> // the in-app keys you changed (settings.shortcuts.keys)
}

export function keyAction({ key, keyCode, meta, both, alt, shift, busy, modal, searching, keys }: KeyPress): KeyAction | null {
  if (modal && !searching) return null // the audit (31 Oct): under setup, Space ran the timer and ⌘K swapped setup for search
  if (meta && shift && key.toLowerCase() === "z") return null // Redo, which Friday hasn't: it undid one more (24 Dec, the audit)
  const action = actionOf(keymap(keys), pressed({ key, keyCode, metaKey: meta, ctrlKey: both, altKey: alt }))
  if (action === "palette" || (meta && !both && !alt && key.toLowerCase() === "f")) return "palette" // one search, ⌘F as on a Mac
  if (busy || modal) return null
  if (!meta && !alt && FIXED[key]) return FIXED[key]
  return action && !action.startsWith("inbox") ? (action as KeyAction) : null // the Inbox's are its own (InboxPage)
}

function busy(target: EventTarget | null, key: string): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable || target.closest("input, textarea, select, [role=dialog], [role=menu]")) return true
  // they press the focused button, or what acts as one (a block on the calendar, a to-do's row): the audit, 31 Oct,
  // Space on a focused block ran the timer
  return (key === " " || key === "Enter") && (target instanceof HTMLButtonElement || target.closest("[role=button]") !== null)
}

/** Whether something is open over the page that takes the keys (setup, a dialog), and whether that's Search alone. */
function over(): { modal: boolean; searching: boolean } {
  const open = typeof document === "undefined" ? [] : [...document.querySelectorAll("[aria-modal=true]")]
  return { modal: open.length > 0, searching: open.length === 1 && open[0].hasAttribute("data-search") }
}

// Held down, only what steps goes on (23 Dec, the audit: holding Space started and stopped the timer over and over).
const STEPS = new Set<KeyAction>(["earlier", "later", "previous", "next"])

type Kept = { shortcuts?: { keys?: Record<string, string> } } | undefined

/** Which key does what: Friday's, but for those you changed. */
export function useKeymap(): Record<InAppAction, string> {
  return keymap((useSettings().data as Kept)?.shortcuts?.keys)
}

/** What a toast says takes it back, with the key you have for it: "⌘Z undoes it". */
export function undoes(client: QueryClient): string {
  return `${said(keymap(client.getQueryData<Kept>(["settings"])?.shortcuts?.keys).undo)} undoes it`
}

export function useKeys(handlers: Partial<Record<KeyAction, () => void>>): void {
  const current = useRef(handlers)
  current.current = handlers
  const keys = useRef<Record<InAppAction, string> | undefined>(undefined)
  keys.current = useKeymap()
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      const action = keyAction({ key: e.key, keyCode: e.keyCode, meta: e.metaKey || e.ctrlKey, both: e.metaKey && e.ctrlKey, alt: e.altKey, shift: e.shiftKey, busy: busy(e.target, e.key), ...over(), keys: keys.current })
      const handler = action && current.current[action]
      if (!handler) return
      e.preventDefault()
      if (e.repeat && !STEPS.has(action)) return
      handler()
    }
    window.addEventListener("keydown", press)
    return () => window.removeEventListener("keydown", press)
  }, [])
}
