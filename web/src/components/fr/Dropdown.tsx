// A button that opens a small menu below it (the Plan page's Plan and Show menus, the To-do page's view options):
// words on the button when the title row has room, an icon otherwise.

import { type CSSProperties, type ReactNode, type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react"
import { useMenuPlace } from "@/lib/menuPlace"
import { useOnScreen } from "@/lib/onScreen"
import { useShell } from "@/shell/ShellContext"
import { Icon } from "./controls"

/** A menu taller than the room from its button to the window's edge scrolls inside it (23 Dec, the audit: on a short
 * window the last rows of Plan, Show and More were out of reach); any other is as it was. */
function useRoom(open: boolean, up: boolean, button: RefObject<HTMLElement | null>, menu: RefObject<HTMLElement | null>) {
  useLayoutEffect(() => {
    const el = menu.current
    const at = button.current
    if (!open || !el || !at) return
    const fit = () => {
      const b = at.getBoundingClientRect()
      const room = Math.max(80, (up ? b.top : window.innerHeight - b.bottom) - 6 - 12) // its gap, and a margin
      const long = el.scrollHeight > room
      Object.assign(el.style, { maxHeight: long ? `${room}px` : "", overflowY: long ? "auto" : "", overscrollBehavior: long ? "contain" : "" })
    }
    fit()
    window.addEventListener("resize", fit)
    return () => window.removeEventListener("resize", fit)
  })
}

/** A button that opens a small panel below it; a click outside or Escape closes it. */
export function Dropdown(props: { tour?: string; icon: string; label: string; badge?: ReactNode; tone?: CSSProperties; wide?: boolean; up?: boolean; children: (close: () => void) => ReactNode }) {
  const { layout } = useShell()
  const [open, setOpen] = useState(false)
  const menu = useOnScreen<HTMLDivElement>(open && !layout.tight) // on a phone, right-aligned it ran off the left edge
  const box = useRef<HTMLSpanElement>(null)
  // On a phone the title row scrolls sideways, so it clips what hangs from it: the menu is drawn over the page (23 Dec,
  // the audit: To-do's View options showed only its top few pixels).
  useMenuPlace(open && layout.tight, box, menu, Infinity)
  useRoom(open && !layout.tight, !!props.up, box, menu)
  useEffect(() => {
    if (!open) return
    // pointerdown, not mousedown: a calendar block's press prevents the mousedown (the audit, 31 Oct)
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false)
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false)
    document.addEventListener("pointerdown", away)
    window.addEventListener("keydown", esc)
    return () => (document.removeEventListener("pointerdown", away), window.removeEventListener("keydown", esc))
  }, [open])
  const words = props.wide ?? layout.labels
  return (
    <span ref={box} style={{ position: "relative", flex: "none", minWidth: 0 }}>
      <button
        className={words ? "btn btn-secondary" : "btn btn-icon btn-ghost"}
        data-tour={props.tour}
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-label={props.label}
        title={props.label}
        style={{ whiteSpace: "nowrap", color: words ? undefined : "var(--color-neutral-300)", ...props.tone }}
      >
        <Icon name={props.icon} size={words ? 15 : 17} />
        {words && props.label}
        {props.badge}
        {words && <Icon name="caret-down" size={11} style={{ opacity: 0.6 }} />}
      </button>
      {open && (
        <div ref={menu} className="fr-float" data-menu style={{ position: "absolute", ...(props.up ? { bottom: "calc(100% + 6px)", left: 0 } : { top: "calc(100% + 6px)", right: 0 }), zIndex: 20, width: "min(300px, calc(100vw - 24px))", padding: 6, display: "flex", flexDirection: "column", gap: 1 }}>
          {props.children(() => setOpen(false))}
        </div>
      )}
    </span>
  )
}

export function MenuRow({ icon, label, note, onClick }: { icon: string; label: string; note?: string; onClick: () => void }) {
  return (
    <button className="fr-plain fr-hover" onClick={onClick} style={{ display: "grid", gridTemplateColumns: "20px minmax(0,1fr)", gap: "1px 10px", alignItems: "center", padding: "8px 10px", borderRadius: "var(--radius-md)", textAlign: "left" }}>
      <Icon name={icon} size={16} style={{ color: "var(--color-neutral-300)" }} />
      <span>{label}</span>
      {note && (
        <>
          <span />
          <span style={{ fontSize: 12, color: "var(--color-neutral-500)" }}>{note}</span>
        </>
      )}
    </button>
  )
}
