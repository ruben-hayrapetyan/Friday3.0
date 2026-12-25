// Search (v22, ⌘K or ⌘F): to-dos, calendar events (any year, one per series, as personal's sidebar search),
// projects, pages and settings, and actions, filtered as you type; ↑↓ and Enter to open. With nothing matching,
// Enter adds what you typed as a to-do.

import { useAi } from "@/settings/AiConnect"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { PAGES } from "./pages"
import { openMatches } from "./tasks"
import { useEffect, useMemo, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { query } from "@/api/client"
import { AI_HERE, useCanHaveOthers } from "@/host"
import { Icon } from "@/components/fr/controls"
import { useAdd } from "@/components/todo/QuickAdd"
import { useDialogKeys } from "@/dialogs/Dialogs"
import { useHorizon, useProjects } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { startWhen, when } from "@/lib/format"
import { nextBlocks } from "@/lib/todo"
import { isWholeDay } from "@/plan/wholeDay"
import { useLook } from "@/theme/LookProvider"
import { draftOf } from "@/shell/EventPane"
import { useShell } from "@/shell/ShellContext"
import { useBreaks } from "@/now/breaks"
import { useAllItems } from "@/todo/TodoPage"
import { usePlannedWhen } from "@/breaks/usePlannedWhen"

interface Hit {
  key: string
  label: string
  meta?: string
  icon?: string
  swatch?: string
  run: () => void
}

/** When an event starts; a whole-day one's day alone (24 Dec, the audit: a holiday was "Thu 12am"). */
function startSaid(e: { start?: string | null; end?: string | null }, today: string): string {
  if (!e.start) return ""
  const day = e.start.slice(0, 10)
  return isWholeDay(e) ? (day === today ? "today" : startWhen(day, today)) : startWhen(e.start, today)
}

export function Search() {
  const { today, setDialog, setPop, setPlace, place, setEvent, setAgendaDay, askClaude, setTour, layout } = useShell()
  const ai = useAi()
  const others = useCanHaveOthers()
  const navigate = useNavigate()
  const { color } = useLook()
  const [q, setQ] = useState("")
  const [at, setAt] = useState(0)
  const [moved, setMoved] = useState(false) // you moved through the list with the arrow keys or the mouse
  const ref = useRef<HTMLInputElement>(null)
  const items = useAllItems(false).data ?? [] // open tasks only (3 Nov)
  const projects = useProjects().data ?? []
  const next = nextBlocks(useHorizon().data?.blocks ?? [])
  const plannedWhen = usePlannedWhen()
  const text = q.trim()
  // the last letters' events stay listed while the next are looked for; until they're in, nothing is said to be missing
  // (23 Dec, the audit: Enter pressed quickly made a to-do of an event's name)
  const found = useQuery({ queryKey: ["events", text], queryFn: () => query("events", { text, limit: 8 }), enabled: text.length > 1, placeholderData: keepPreviousData })
  const events = (found.data ?? []).filter((e) => !found.isPlaceholderData || e.title.toLowerCase().includes(text.toLowerCase()))
  const looking = text.length > 1 && (found.isPending || found.isPlaceholderData) && !found.isError
  const add = useAdd()
  const breaks = useBreaks()
  const goOver = useCommand("review_again", { label: (o) => o.result.message ?? "Ready" })
  const close = () => setDialog(null)
  const dialog = useDialogKeys(close)
  useEffect(() => ref.current?.focus(), []) // after the dialog's own: the box has the focus
  const go = (f: () => void) => () => (f(), close())
  const groups = useMemo(() => {
    const has = (text: string) => text.toLowerCase().includes(q.trim().toLowerCase())
    const todos: Hit[] = openMatches(items, q, 8, next).map((i) => ({
        key: `i${i.id}`,
        label: i.title,
        swatch: color(i.area, i.preset),
        meta: next.get(i.id) ? plannedWhen(next.get(i.id)!.start, today) : i.due ? `due ${when(i.due, today)}` : "",
        run: go(() => navigate(`/todo?item=${i.id}`)),
      }))
    const eventHits: Hit[] = text.length > 1
      ? events.map((e) => ({
          key: `e${e.id}`,
          label: e.title,
          icon: e.series_id != null ? "repeat" : "calendar-blank",
          meta: startSaid(e, today),
          run: go(() => {
            const day = (e.start ?? today).slice(0, 10)
            setPlace({ view: place.view === "month" ? 1 : place.view, first: day })
            setAgendaDay(day)
            navigate("/")
            if (e.start && e.end) setEvent(draftOf(e))
          }),
        }))
      : []
    const projectHits: Hit[] = projects
      .filter((p) => has(p.item.title))
      .slice(0, 4)
      .map((p) => ({ key: `p${p.item.id}`, label: p.item.title, swatch: color(p.item.area, p.item.preset), meta: "project", run: go(() => navigate(`/projects?id=${p.item.id}`)) }))
    const pages: Hit[] = PAGES.filter(([label, to]) => has(label) && (to !== "/settings/devices" || others)).map(([label, to, icon]) => ({ key: to, label, icon, run: go(() => navigate(to)) }))
    const actions: Hit[] = [
      { key: "shove", label: "Shove: take time back", icon: "hand-palm", run: go(() => setPop("shove")) },
      { key: "pace", label: "Change pace", icon: "gauge", run: go(() => setPop("pace")) },
      { key: "brief", label: "Morning brief", icon: "sun-horizon", run: () => setDialog("brief") },
      { key: "triage", label: "What gives when it can't all fit", icon: "warning", run: () => setDialog("triage") },
      { key: "ways", label: "Other ways to plan the week", icon: "shuffle", run: () => setDialog("ways") },
      { key: "tour", label: "Take the tour of Friday", icon: "question", run: () => (setDialog(null), setTour(true)) },
      { key: "setup", label: "Set up Friday: your day, load, free time, calendars", icon: "sliders-horizontal", run: () => setDialog("setup") },
      ...(breaks.nap ? [{ key: "nap", label: "Taking a nap", icon: "bed", run: go(breaks.nap) }] : []),
      ...(breaks.snack ? [{ key: "snack", label: "Having a snack", icon: "cookie", run: go(breaks.snack) }] : []),
      ...(breaks.again ? [{ key: "meal-again", label: `Having another ${breaks.again.kind}`, icon: "fork-knife", run: go(breaks.again.run) }] : []),
      // The tasks Friday brought in, a message each in the Inbox, to keep or take off your list (29 Oct)
      { key: "again", label: "Go over everything Friday brought in again", icon: "arrow-counter-clockwise", run: go(() => (goOver({}), navigate("/inbox"))) },
      ...(AI_HERE ? [{ key: "ask", label: `Ask ${ai.name}${text ? `: ${text}` : ""}`, meta: ai.none ? "choose an AI first" : undefined, icon: "sparkle", run: () => askClaude(text) }] : []),
    ].filter((a) => has(a.label))
    return [
      ["To-dos", todos],
      ["Events", eventHits],
      ["Projects", projectHits],
      ["Go to", pages],
      ["Actions", actions],
    ].filter(([, hits]) => (hits as Hit[]).length) as [string, Hit[]][]
  }, [q, text, items, events, projects, next, today, color, place.view, breaks, ai.name, ai.none, others])
  const flat = groups.flatMap(([, hits]) => hits)
  // Only "Ask …" matching (it names whatever you typed) is nothing matching: Enter adds the to-do, and ↓ reaches Ask
  // (12 Nov: Enter always opened Ask, and "Nothing matches" never showed). -1: nothing picked yet.
  const nothing = !!q.trim() && flat.every((h) => h.key === "ask")
  const picked = nothing && at === 0 && !moved ? -1 : at
  const adding = useRef(false) // a second Enter, or a held one, while it's being added makes one to-do (the audit, 12 Nov)
  const open = async () => {
    if (flat[picked]) flat[picked].run()
    else if (q.trim() && !adding.current) {
      adding.current = true
      const added = await add({ text: q })
      adding.current = false
      if (added) close()
    }
  }
  // Enter before the events are in waits for them: one found is opened, and only with none is a to-do added
  const [waiting, setWaiting] = useState(false)
  useEffect(() => {
    if (!waiting || (nothing && looking)) return
    setWaiting(false)
    void open()
  }, [waiting, nothing, looking])
  const step = (to: number) => (setMoved(true), setAt(to), rows.current.get(to)?.scrollIntoView?.({ block: "nearest" }))
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") (e.preventDefault(), step(picked < 0 ? 0 : Math.min(flat.length - 1, at + 1)))
    if (e.key === "ArrowUp") (e.preventDefault(), step(Math.max(0, at - 1)))
    if (e.key === "Enter") (e.preventDefault(), picked < 0 && looking ? setWaiting(true) : void open())
  }
  const rows = useRef(new Map<number, HTMLElement>())
  // A mouse at rest where the rows appear picks nothing: only one that moved does (23 Dec, the audit: a browser says
  // the mouse entered a row drawn or scrolled under it, so Enter opened that instead of the first match).
  const mouse = useRef<[number, number] | null>(null)
  const point = (i: number, e: React.PointerEvent) => {
    const last = mouse.current
    mouse.current = [e.clientX, e.clientY]
    if (last && (last[0] !== e.clientX || last[1] !== e.clientY)) (setAt(i), setMoved(true))
  }
  return (
    <div className="fr-scrim" style={{ zIndex: 40, alignItems: "flex-start", padding: "90px 24px 24px", background: "color-mix(in srgb, #05070b 50%, transparent)" }}>
      <div onClick={close} style={{ position: "absolute", inset: 0 }} />
      {/* a click on a heading or the foot leaves the keys with the box (23 Dec, the audit: Escape, the arrows and Enter
          were dead after one) */}
      <div ref={dialog} tabIndex={-1} role="dialog" aria-modal="true" data-search aria-label="Search" className="fr-float" onMouseDown={(e) => !(e.target as Element).closest("input, button") && e.preventDefault()} style={{ position: "relative", outline: "none", width: "min(620px, 100%)", maxHeight: "calc(100% - 40px)", display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "14px 16px", boxShadow: "inset 0 -1px 0 color-mix(in srgb, var(--color-text) 7%, transparent)" }}>
          <Icon name="magnifying-glass" size={18} style={{ color: "var(--color-neutral-400)" }} />
          <input
            ref={ref}
            value={q}
            onChange={(e) => (setQ(e.target.value), setAt(0), setMoved(false), setWaiting(false))}
            onKeyDown={key}
            aria-activedescendant={flat[picked] ? `search-${picked}` : undefined}
            placeholder={layout.tight ? "Search everything…" : "Search to-dos, events, projects, settings…"}
            aria-label="Search"
            style={{ flex: 1, minWidth: 0, border: 0, outline: 0, background: "transparent", color: "var(--color-text)", font: "inherit", fontSize: 16 }}
          />
          <kbd className="fr-kbd">Esc</kbd>
        </div>
        <div className="fr-scroll-column" style={{ overflowY: "auto", padding: "6px 8px 10px", display: "flex", flexDirection: "column" }}>
          {groups.map(([name, hits]) => (
            <div key={name} style={{ display: "flex", flexDirection: "column", paddingTop: 6 }}>
              <span style={{ fontSize: 11, color: "var(--color-neutral-500)", padding: "4px 8px" }}>{name}</span>
              {hits.map((h) => {
                const i = flat.indexOf(h)
                return (
                  <button
                    key={h.key}
                    id={`search-${i}`}
                    ref={(row) => void (row ? rows.current.set(i, row) : rows.current.delete(i))}
                    onClick={h.run}
                    onPointerMove={(e) => point(i, e)}
                    className="fr-plain"
                    style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr) auto", gap: 10, alignItems: "center", padding: 8, borderRadius: "var(--radius-md)", background: i === picked ? "color-mix(in srgb, var(--color-accent) 14%, transparent)" : undefined }}
                  >
                    <span style={{ display: "flex", justifyContent: "center" }}>
                      {h.swatch ? <span className="fr-swatch" style={{ background: h.swatch }} /> : <Icon name={h.icon ?? "circle"} size={15} style={{ color: "var(--color-neutral-400)" }} />}
                    </span>
                    <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{h.label}</span>
                    <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-500)", whiteSpace: "nowrap" }}>
                      {h.meta}
                    </span>
                  </button>
                )
              })}
            </div>
          ))}
          {(!flat.length || nothing) && !looking && <div style={{ padding: "18px 10px", color: "var(--color-neutral-400)", order: -1 }}>Nothing matches. Press Enter to add it as a to-do.</div>}
        </div>
        <div style={{ display: "flex", gap: 14, padding: "8px 16px", fontSize: 11, color: "var(--color-neutral-500)", boxShadow: "inset 0 1px 0 color-mix(in srgb, var(--color-text) 7%, transparent)" }}>
          <span>↑↓ to move</span>
          <span>Enter to open</span>
          <span>Esc to close</span>
        </div>
      </div>
    </div>
  )
}
