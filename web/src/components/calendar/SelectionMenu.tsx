// Selected empty time (DESIGN §18.4): Shove it, add a fixed item there, or show what fits and pin one.

import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { errorWords, query, type Schemas } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { useSettings } from "@/hooks/queries"
import { useClock } from "@/hooks/useClock"
import { useCommand } from "@/hooks/useCommand"
import type { Selection } from "@/hooks/useDrop"
import { useStillOpen } from "@/hooks/useStillOpen"
import { clock, dur, startWhen as when } from "@/lib/format"
import { addDays, fromMin, ROW_MIN, toMin } from "@/lib/time"
import { draftAt } from "@/shell/EventPane"
import { useShell } from "@/shell/ShellContext"

const MARGIN = 12 // from the window's edges

interface Props {
  selection: Selection
  today: string
  onShove: (range: string) => void
  onClose: () => void
}

export function SelectionMenu({ selection, today, onShove, onClose }: Props) {
  const { start, end } = selection
  const minutes = toMin(end) - toMin(start)
  // of a time that has begun, what fits from the next quarter hour, where it's then put (24 Dec, the audit: at 10:07
  // nothing fitted 10 to 11, "without something going late")
  const now = useClock()
  const from = toMin(start) < now ? fromMin(Math.ceil(now / ROW_MIN) * ROW_MIN) : start
  const left = toMin(end) - toMin(from)
  const settings = useSettings().data as Record<string, { horizon_days?: number }> | undefined
  const days = settings?.time?.horizon_days
  const unplanned = days !== undefined && start.slice(0, 10) >= addDays(today, days)
  const [mode, setMode] = useState<"menu" | "fits">("menu")
  const { setEvent } = useShell()
  const [fits, setFits] = useState<Schemas["Swap"][] | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const pin = useCommand("pin")
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const away = (e: PointerEvent) => box.current && !box.current.contains(e.target as Node) && onClose()
    const escape = (e: KeyboardEvent) => e.key === "Escape" && onClose()
    window.addEventListener("pointerdown", away)
    window.addEventListener("keydown", escape)
    return () => {
      window.removeEventListener("pointerdown", away)
      window.removeEventListener("keydown", escape)
    }
  }, [onClose])
  const stillOpen = useStillOpen()
  const run = async (promise: Promise<unknown>) => {
    if ((await promise) && stillOpen()) onClose()
  }
  const showFits = async () => {
    setMode("fits")
    if (left <= 0) return setFits([])
    // what fits then, not now (23 Dec, the audit: Friday 3-4pm offered work due before Friday); and a check that failed
    // says so, which isn't that nothing fits
    await query("fits", { minutes: left, start: from }).then(setFits, (e) => setFailed(errorWords(e)))
  }
  // On the screen whatever it holds: moved up as far as it needs, and scrolling once it's taller than the window (23 Dec,
  // the audit: low on the calendar, the last of what fits was below the window's edge)
  useLayoutEffect(() => {
    const el = box.current
    if (el) el.style.top = `${Math.max(MARGIN, Math.min(selection.y, window.innerHeight - 220, window.innerHeight - MARGIN - el.offsetHeight))}px`
  }, [selection, mode, fits, failed])
  return (
    <div
      ref={box}
      className="fr-float fr-scroll-column"
      style={{ position: "fixed", zIndex: 50, width: 260, maxHeight: `calc(100vh - ${2 * MARGIN}px)`, overflowY: "auto", overscrollBehavior: "contain", padding: 8, display: "flex", flexDirection: "column", gap: 2, left: Math.min(selection.x, window.innerWidth - 270), top: Math.min(selection.y, window.innerHeight - 220) }}
    >
      <div className="tnum fr-kicker" style={{ padding: "2px 6px 6px" }}>
        {when(start, today)}–{clock(end)} · {dur(minutes)}
      </div>
      {mode === "menu" && (
        <>
          <Item icon="hand-palm" onClick={() => onShove(`${clock(start)}-${clock(end)} ${start.slice(0, 10)}`)}>
            Shove this time
          </Item>
          <Item icon="calendar-plus" onClick={() => (setEvent(draftAt(start, end)), onClose())}>
            Add a fixed event here
          </Item>
          <Item icon="list-magnifying-glass" onClick={showFits}>
            Show what fits
          </Item>
        </>
      )}
      {mode === "fits" &&
        (failed !== null ? (
          <div role="alert" className="fr-kicker" style={{ padding: "4px 6px" }}>
            Couldn’t check what fits: {failed}
          </div>
        ) : fits === null ? (
          <div className="fr-kicker" style={{ padding: "4px 6px" }}>
            Looking…
          </div>
        ) : fits.length === 0 ? (
          <div className="fr-kicker" style={{ padding: "4px 6px" }}>
            {left <= 0 ? "That time is over." : unplanned ? "Friday hasn’t planned that far yet." : "Nothing fits without something going late."}
          </div>
        ) : (
          fits.map((f) => (
            <Item
              key={f.item_id}
              onClick={() =>
                run(pin({ id: f.item_id, start: from, end: fromMin(toMin(from) + Math.min(left, f.minutes)), kind: "preferred" }))
              }
            >
              <span style={{ flex: 1 }}>{f.title}</span>
              <span className="tnum fr-kicker">{dur(f.minutes)}</span>
            </Item>
          ))
        ))}
    </div>
  )
}

function Item({ icon, onClick, children }: { icon?: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button className="fr-plain fr-hover-accent" onClick={onClick} style={{ display: "flex", alignItems: "center", gap: 10, padding: "7px 8px", borderRadius: "var(--radius-md)" }}>
      {icon && <Icon name={icon} size={15} style={{ color: "var(--color-neutral-300)" }} />}
      {children}
    </button>
  )
}
