// A card or a panel opened with the keyboard takes it, and gives it back when it closes (24 Dec, the audit: Return on a
// block opened its card and stayed on the block, so Tab went through every later block to reach Start, and a screen
// reader said nothing had opened). Opened with the mouse, or moved by a replan while you type, it takes nothing. For
// what isn't a dialog: those have useDialogKeys, and keep Tab inside; beside these the page goes on working.

import { type RefObject, useEffect, useRef } from "react"

/** The key being pressed now, and what the keyboard was on; null once whatever it did is done. */
let pressed: { on: Element | null; presses: boolean } | null = null

function note(presses: boolean): void {
  const now = { on: document.activeElement, presses }
  pressed = now
  setTimeout(() => pressed === now && (pressed = null), 0)
}
globalThis.window?.addEventListener("keydown", (e) => note(e.key === "Enter" || e.key === " "), true) // (none in a test without a page)
// a press with no pointer: Space let go on a button, or a screen reader's
globalThis.window?.addEventListener("click", (e) => e.isTrusted && e.detail === 0 && note(true), true)

/** `open`: the key of the block it shows, or a name for a panel; null while it's closed. `into`: its first button, or
 * the panel itself, where a second Return would do something. */
export function useOpenedFocus(box: RefObject<HTMLElement | null>, open: string | null, into: "button" | "panel"): void {
  const was = useRef<string | null>(null)
  const opener = useRef<Element | null>(null) // what the key was pressed on; null when the mouse opened it
  useEffect(() => {
    const opening = was.current === null
    was.current = open
    if (open === null) return
    if (opening) opener.current = null
    // Open already, only a press on another block goes to the card: the arrows move the block it's about
    if (!pressed || !(opening || pressed.presses) || box.current?.contains(document.activeElement)) return
    opener.current = pressed.on
    const to = into === "panel" ? box.current : box.current?.querySelector("button")
    to?.focus({ preventScroll: true })
  }, [open, into, box])
  const isOpen = open !== null
  useEffect(() => {
    if (!isOpen) return
    return () => {
      // only when the keyboard went with it: not when you've gone on to something else
      const now = document.activeElement
      if (!opener.current || (now && now !== document.body && now.isConnected)) return
      const back = opener.current.isConnected ? opener.current : document.querySelector(`[data-block-key="${CSS.escape(was.current ?? "")}"]`)
      if (back instanceof HTMLElement) back.focus({ preventScroll: true })
    }
  }, [isOpen])
}
