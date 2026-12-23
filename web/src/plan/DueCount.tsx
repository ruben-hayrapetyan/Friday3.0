// A day's deadlines as one red button in its header (3 Nov: "a count in the header… make this a little fancier then
// just the count - like it should be red and should be intuitively clickable"): a flag, how many, and a caret, which
// opens the day's deadlines; each opens its item. The header's room is for whole-day events.

import { useEffect, useRef, useState } from "react"
import { createPortal } from "react-dom"
import type { Block, Schemas } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { clock } from "@/lib/format"
import { useMenuPlace } from "@/lib/menuPlace"

/** A due marker, as the selected "block" the popover reads. */
export function dueBlock(d: Schemas["DueMarker"]): Block {
  return { key: `D${d.item_id}`, item_id: d.item_id, title: d.title, start: d.due, end: d.due }
}

export function dueCountLabel(n: number): string {
  return `${n} due`
}

export function DueCount({ dues, onPick }: { dues: Schemas["DueMarker"][]; onPick: (d: Schemas["DueMarker"]) => void }) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  // Beside its button on the window, and drawn at the page's end: inside the day it was cut off by the month's square,
  // and by the calendar's edge with a panel open at the side (23 Dec, the audit). A square measures its own width
  // (friday.css .fr-month-day), which in some browsers holds even what's fixed to the window.
  useMenuPlace(open, button, list)
  useEffect(() => {
    if (!open) return
    list.current?.querySelector("button")?.focus({ preventScroll: true }) // the keyboard goes on from the list, not from the day
    const away = (e: PointerEvent) => !button.current?.contains(e.target as Node) && !list.current?.contains(e.target as Node) && setOpen(false)
    const esc = (e: KeyboardEvent) => e.key === "Escape" && (setOpen(false), button.current?.focus({ preventScroll: true }))
    document.addEventListener("pointerdown", away)
    window.addEventListener("keydown", esc)
    return () => (document.removeEventListener("pointerdown", away), window.removeEventListener("keydown", esc))
  }, [open])
  if (!dues.length) return null
  const names = dues.map((d) => d.title).join(", ")
  return (
    <span style={{ position: "relative", flex: "none" }}>
      <button
        ref={button}
        className="fr-due-count"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={`${dueCountLabel(dues.length)}: ${names}`}
        title={`Due: ${names}`}
      >
        <Icon name="flag" size={12} fill />
        {/* in a month's narrow day only the flag and the number fit (friday.css .fr-month-day) */}
        <span className="tnum">
          {dues.length}
          <span className="fr-due-word"> due</span>
        </span>
        <Icon name="caret-down" size={10} style={{ display: "var(--fr-due-caret, inline-block)" }} />
      </button>
      {open && createPortal(
        <div ref={list} role="menu" className="fr-float" style={{ position: "fixed", zIndex: 20, width: "min(280px, calc(100vw - 24px))", overflowX: "hidden", padding: 6, display: "flex", flexDirection: "column", gap: 1 }}>
          {dues.map((d) => (
            <button
              key={d.item_id}
              role="menuitem"
              className="fr-plain fr-hover"
              onClick={() => (setOpen(false), onPick(d))}
              style={{ display: "grid", gridTemplateColumns: "14px minmax(0,1fr) auto", gap: 8, alignItems: "baseline", width: "100%", minWidth: 0, padding: "7px 8px", borderRadius: "var(--radius-md)", textAlign: "left" }}
            >
              <Icon name="flag" size={12} fill style={{ color: "var(--fr-now)" }} />
              <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>{d.title}</span>
              <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>{d.due.endsWith("T23:59") ? "end of day" : clock(d.due)}</span>
            </button>
          ))}
        </div>,
        document.body,
      )}
    </span>
  )
}
