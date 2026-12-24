// A row's name: one click opens the to-do once a double-click can't be coming; a double-click renames it in place, so
// its details don't open and close under the pointer on the way (the drawer's since Nov; the To-do page's rows since
// 23 Dec, the audit).
import { useEffect, useRef, useState } from "react"
import { justDragged } from "@/components/calendar/useDrag"

// A click on the name waits this long for a second one (a double-click renames) before opening the task; the row
// lights at once, so the click shows. A click anywhere else on the row opens it right away.
export const RENAME_WAIT_MS = 250

export function useNameClicks(open: (e: React.MouseEvent) => void, rename: () => void) {
  const [pressed, setPressed] = useState(false) // a first click is waiting: the row is lit
  const waiting = useRef<number | null>(null)
  useEffect(() => () => void (waiting.current !== null && window.clearTimeout(waiting.current)), [])
  const click = (e: React.MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey) return // picking several: the row's own click
    e.stopPropagation()
    if (justDragged()) return // the end of a drag let go where it began, not a click
    if (e.detail > 1 || waiting.current !== null) return
    setPressed(true)
    waiting.current = window.setTimeout(() => ((waiting.current = null), setPressed(false), open(e)), RENAME_WAIT_MS)
  }
  const doubleClick = (e: React.MouseEvent) => {
    e.stopPropagation()
    if (waiting.current !== null) window.clearTimeout(waiting.current)
    waiting.current = null
    setPressed(false)
    rename()
  }
  return { pressed, name: { onClick: click, onDoubleClick: doubleClick } }
}
