// The to-do drawer beside the plan (v22): a quick add with what Friday read, the list grouped by when or tag, rows
// you can tick off, rename by double-clicking the name (as on the To-do page), or drag onto the calendar. Its frame also holds an open event, and its left edge
// drags to make it wider or narrower, kept for next time (personal's drawer).

import { useWhatIf } from "@/whatif/store"
import { type ReactNode, useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import type { Item } from "@/api/client"
import { justDragged, useDragging } from "@/components/calendar/useDrag"
import { DueLabel } from "@/components/DueLabel"
import { Check, Icon, Seg } from "@/components/fr/controls"
import { Unread } from "@/components/fr/Unread"
import { useToast } from "@/components/Toasts"
import { before, notAdded, readFields, readLine, unknownIn, useAdd, useParsed } from "@/components/todo/QuickAdd"
import { useCommand } from "@/hooks/useCommand"
import { useHorizon, useItems, useStatus } from "@/hooks/queries"
import { useClock } from "@/hooks/useClock"
import { underWay, useRunningMin } from "@/hooks/useRunning"
import { type DueGroup, type Late, dueGroups, lateWarning, overdueBy } from "@/lib/dueSoon"
import { dur, startWhen, when } from "@/lib/format"
import { nextBlocks, nextOccurrences, withoutStepProjects } from "@/lib/todo"
import { StepsHeading, useProjectOf } from "@/projects/StepOf"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { keep } from "@/lib/windowKeeps"
import { Dropdown } from "@/components/fr/Dropdown"
import { BulkBar, menuOpen, pickWith } from "./Bulk"
import { ADD_BOX } from "./focusAdd"
import { grouped, type SortBy } from "./groups"
import { lengthChip } from "./lengthWords"
import { useNameClicks } from "./nameClicks"
import { SortPicker } from "./SortPicker"
import { ExpiresMark, SendingRow } from "./TodoPage"
import { usePlannedWhen } from "@/breaks/usePlannedWhen"

/** The drawer's frame: over the calendar's right side, below the title row, resized by its left edge. */
export function DrawerFrame({ children, todo }: { children: ReactNode; todo?: boolean }) {
  const { drawerWidth, setDrawerWidth, drawerOver } = useShell()
  // the toasts stand beside it (theme/friday.css): they're outside the page, so its width is said on the document
  useEffect(() => {
    document.documentElement.style.setProperty("--fr-drawer-room", `${drawerWidth + 12}px`)
    return () => void document.documentElement.style.removeProperty("--fr-drawer-room")
  }, [drawerWidth])
  const grab = (e: React.PointerEvent) => {
    e.preventDefault()
    const from = e.clientX
    const was = drawerWidth
    const move = (ev: PointerEvent) => setDrawerWidth(was + from - ev.clientX)
    const up = () => (window.removeEventListener("pointermove", move), window.removeEventListener("pointerup", up))
    window.addEventListener("pointermove", move)
    window.addEventListener("pointerup", up)
  }
  return (
    <aside
      data-drop={todo ? "todo" : undefined}
      data-over={drawerOver || undefined}
      className="fr-float fr-drawer"
      style={{ position: "absolute", right: 12, top: 60, bottom: 0, ...(drawerOver ? { left: "calc(var(--fr-side) + 12px)", maxWidth: drawerWidth + 160, marginLeft: "auto", boxShadow: "0 12px 40px color-mix(in srgb, #000 35%, transparent)" } : { width: drawerWidth }), zIndex: 7, display: "flex", flexDirection: "column", gap: 12, minHeight: 0, padding: "12px 14px 0", borderRadius: "var(--radius-lg) var(--radius-lg) 0 0" }}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Drag to resize"
        title="Drag to make the drawer wider or narrower"
        onPointerDown={grab}
        hidden={drawerOver}
        style={{ position: "absolute", left: -4, top: 0, bottom: 0, width: 8, cursor: "ew-resize", touchAction: "none" }}
      />
      {children}
    </aside>
  )
}

const VIEWS = ["Due", "When", "Tag"] as const
type View = (typeof VIEWS)[number]
const VIEW_KEY = "friday-drawer-view"

export function Drawer() {
  const { today, setDrawer } = useShell()
  const navigate = useNavigate()
  const [by, setByState] = useState<View>(() => (VIEWS as readonly string[]).includes(localStorage.getItem(VIEW_KEY) ?? "") ? (localStorage.getItem(VIEW_KEY) as View) : "Due")
  const setBy = (v: View) => (setByState(v), keep(VIEW_KEY, v))
  const [sort, setSort] = useState<SortBy>("Next up")
  const read = useItems()
  const items = withoutStepProjects(read.data ?? []) // a project made of steps isn't a to-do (proposal (h))
  const blocks = useHorizon().data?.blocks ?? []
  const status = useStatus().data
  const now = useClock()
  const late = [...(status?.late_items ?? []), ...(status?.slipping ?? [])]
  const groups: DueGroup[] = by === "Due" ? dueGroups(items, now, late) : grouped(items, blocks, today, by, sort)
  const trying = useWhatIf().on
  // Several at once, as on the To-do page: ⌘ adds one, Shift a run. Dragged together onto the calendar, they're
  // planned one after another; onto a day, all due that day.
  const [picked, setPicked] = useState<number[]>([])
  const [anchor, setAnchor] = useState<number | null>(null)
  const order = groups.flatMap((g) => g.items.map((i) => i.id)).filter((id) => id > 0) // not one still being added
  const pickedItems = items.filter((i) => picked.includes(i.id))
  const choose = (id: number, e: React.MouseEvent | React.KeyboardEvent) => {
    const toggle = e.metaKey || e.ctrlKey
    if (!toggle && !e.shiftKey) return (setPicked([]), navigate(`/todo?item=${id}`))
    setPicked(pickWith(order, picked, anchor, id, toggle, e.shiftKey))
    setAnchor(id)
  }
  // let go, what was picked starts no run either (24 Dec, the audit: the next Shift-click picked from there)
  const letGo = () => (setPicked([]), setAnchor(null))
  useEffect(() => {
    if (!picked.length) return
    const key = (e: KeyboardEvent) => e.key === "Escape" && !menuOpen() && letGo()
    window.addEventListener("keydown", key)
    return () => window.removeEventListener("keydown", key)
  }, [picked.length])
  return (
    <DrawerFrame todo>
      <div style={{ display: "flex", alignItems: "center", gap: 8, height: 32 }}>
        <span className="fr-h" style={{ fontSize: 20, lineHeight: 1 }}>
          To-do
        </span>
        {/* a repeat once, as the To-do page counts it (23 Dec, the audit: every coming time of each, in the hundreds) */}
        <span className="tnum fr-kicker">{read.data && nextOccurrences(items, new Map()).length}</span>
        <div style={{ flex: 1 }} />
        <button className="btn btn-icon btn-ghost" onClick={() => navigate("/todo")} aria-label="Open full to-do" title="Open full to-do" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
          <Icon name="arrows-out-simple" />
        </button>
        <button className="btn btn-icon btn-ghost" onClick={() => setDrawer(false)} aria-label="Close" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
          <Icon name="x" />
        </button>
      </div>
      <QuickLine />
      {trying && (
        <span style={{ display: "flex", gap: 6, alignItems: "center", marginTop: -6, fontSize: 11.5, color: "var(--color-accent-200)" }}>
          <Icon name="flask" size={12} />
          What if is on: a to-do added here is tried on the calendar, not saved.
        </span>
      )}
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <Seg options={VIEWS} value={by} onPick={setBy} size="small" />
        <div style={{ flex: 1 }} />
        {by !== "Due" && (
        <Dropdown icon="sort-ascending" label={sort}>
          {(close) => (
            <div style={{ padding: 6, width: 210 }}>
              <SortPicker value={sort} onPick={(v) => (setSort(v), close())} compact />
            </div>
          )}
        </Dropdown>
        )}
      </div>
      {/* it scrolls rather than squeezing its rows (20 Nov: a long list's rows shrank; the layout check found it) */}
      <div className="fr-scroll-column" style={{ overflowY: "auto", minHeight: 0, flex: 1, display: "flex", flexDirection: "column", gap: 14, paddingBottom: 24 }}>
        {!read.data && read.isError && <Unread of="your to-dos" error={read.error} />}
        {read.data && !groups.length && <span style={{ fontSize: 12, color: "var(--color-neutral-500)", padding: "0 4px" }}>{by === "Due" ? "Nothing due in the next week, and nothing overdue that still matters." : "No to-dos. Add one above."}</span>}
        {groups.map((g) => (
          <div key={g.name} style={{ display: "flex", flexDirection: "column", ...(g.red ? { borderLeft: "2px solid var(--fr-now)", paddingLeft: 4 } : {}) }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", padding: "0 4px 4px" }}>
              <span style={{ fontSize: 12, color: g.red ? "var(--fr-due)" : "var(--color-neutral-400)", fontWeight: g.red ? 600 : undefined }}>{g.name}</span>
              <span className="tnum" style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>
                {g.items.length}
              </span>
            </div>
            {g.items.map((i, n) => i.id < 0 ? <SendingRow key={i.id} item={i} /> : (
              <div key={i.id} style={{ display: "contents" }}>
                {by !== "Due" && i.parent_id != null && g.items[n - 1]?.parent_id !== i.parent_id && <StepsHeading step={i} />}
                <Row item={i} late={g.late?.get(i.id)} overdueBy={g.overdue && i.due ? overdueBy(i.due, now) : undefined} picked={picked.includes(i.id)} together={picked.includes(i.id) && pickedItems.length > 1 ? pickedItems : null} onClick={(e) => choose(i.id, e)} />
              </div>
            ))}
          </div>
        ))}
      </div>
      {pickedItems.length > 0 && <BulkBar items={pickedItems} onClear={letGo} hint="Drag them onto the calendar or a day" place="drawer" />}
    </DrawerFrame>
  )
}

/** A to-do typed in one line, with the fields Friday read from it. */
export function QuickLine({ placeholder = "Add a to-do" }: { placeholder?: string }) {
  const { today } = useShell()
  const [text, setText] = useState("")
  const reading = useParsed(text)
  const parsed = readFields(reading?.fields ?? {})
  const unknown = text.trim() ? unknownIn(reading?.warnings) : undefined
  const hint = useRef<{ title?: string | null; due?: string | null; start?: string | null }>({}) // the line being sent, as it reads
  const add = useAdd(() => hint.current)
  const toast = useToast()
  const box = useRef<HTMLInputElement>(null)
  const chips = [
    ["Kind", parsed.preset],
    ["Tag", parsed.area],
    ["On your calendar", parsed.start ? startWhen(parsed.start, today) : null], // no to-do of the list's (23 Dec, the audit)
    ["Due", parsed.due ? when(parsed.due, today) : null],
    ["Length", parsed.duration_min ? lengthChip(parsed.duration_min, null) : null], // as typed, so not "about" (24 Dec),
    ["Repeats", parsed.every ? "yes" : null],
  ].filter(([, v]) => v != null) as [string, string][]
  return (
    <>
      <div data-tour="drawer-add" style={{ display: "flex", alignItems: "center", gap: 8, padding: "0 10px", height: 34, borderRadius: "var(--radius-md)", background: "var(--color-surface)", boxShadow: "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 8%, transparent)" }}>
        <Icon name="plus" style={{ color: "var(--color-neutral-500)" }} />
        <input
          ref={box}
          {...{ [ADD_BOX]: "" }}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={async (e) => {
            if (e.key === "Enter" && text.trim()) {
              // out of the box as it's sent, so the next line can be typed meanwhile; back if it fails (24 Nov: what
              // was typed during the wait was wiped with the line when the answer came)
              const sent = text
              setText((now) => (now.startsWith(sent) ? now.slice(sent.length).trimStart() : now))
              // read first, so the list shows it at once by its name and under its due (24 Dec, the audit: by due, it
              // showed only once Friday had added it)
              hint.current = (await readLine(sent)) ?? {}
              if (await add({ text: sent })) return
              const back = () => (setText((now) => before(sent, now)), box.current?.focus())
              if (!box.current) toast(notAdded(sent)) // the drawer was closed: said by its words
              else if (box.current.value.trim()) toast(notAdded(sent, back)) // another is being typed: this one a click away
              else setText(sent)
            }
            if (e.key === "Escape") setText("")
          }}
          placeholder={placeholder}
          style={{ flex: 1, minWidth: 0, border: 0, outline: 0, background: "transparent", color: "var(--color-text)", font: "inherit" }}
        />
        <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>N</span>
      </div>
      {text && chips.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: -6 }}>
          {chips.map(([k, v]) => (
            <span key={k} style={{ display: "inline-flex", gap: 4, padding: "2px 8px", borderRadius: "var(--radius-sm)", background: "color-mix(in srgb, var(--color-accent) 16%, transparent)", color: "var(--color-accent-200)", fontSize: 11 }}>
              <span style={{ color: "var(--color-accent-400)" }}>{k}</span>
              {v}
            </span>
          ))}
        </div>
      )}
      {unknown && <span style={{ marginTop: -6, fontSize: 11.5, color: "var(--color-neutral-300)" }}>{unknown}</span>}
    </>
  )
}

const lengthOf = (item: Item) => item.remaining_min ?? item.duration_min ?? 60

function Row(props: { item: Item; late?: Late; overdueBy?: string; picked: boolean; together: Item[] | null; onClick: (e: React.MouseEvent | React.KeyboardEvent) => void }) {
  const { item, late, overdueBy: overdueText, picked, together, onClick } = props
  const warning = lateWarning(late)
  const { today } = useShell()
  const { color } = useLook()
  const { begin } = useDragging()
  const blocks = useHorizon().data?.blocks ?? []
  const done = useCommand("done", { label: () => `${item.title}: done` })
  const edit = useCommand("edit", { label: () => "Renamed" })
  const [naming, setNaming] = useState(false)
  const [title, setTitle] = useState(item.title)
  const { pressed, name } = useNameClicks(onClick, () => (setTitle(item.title), setNaming(true)))
  const rename = () => {
    const named = title.trim()
    if (named && named !== item.title) edit({ id: item.id, title: named })
    setNaming(false)
  }

  const next = nextBlocks(blocks, useItems().data).get(item.id) // a project's: its steps' soonest
  const plannedWhen = usePlannedWhen()
  const project = useProjectOf(item) // a step says whose (13 Nov)
  const length = lengthOf(item)
  const left = underWay(item, useRunningMin(item.id)).remaining_min
  const overdue = !!item.due && item.due < `${today}T00:00`
  // A picked row takes the others picked with it, in the list's order.
  const rows = together?.map((i) => ({ id: i.id, title: i.title, length: lengthOf(i) }))
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={(e) => !naming && !justDragged() && onClick(e)} // let go where a drag began, it's no click (24 Dec, the audit)
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && e.target === e.currentTarget && (e.preventDefault(), onClick(e))}
      title={`${item.title}: click to open it, double-click the name to rename${warning ? `. ${warning}` : ""}`}
      onPointerDown={(e) => !naming && begin(e, { kind: "row", start: 0, end: rows ? rows.reduce((sum, r) => sum + r.length, 0) : length, grab: 0, itemId: item.id, blockKey: null, title: rows ? `${rows.length} to-dos` : item.title, rows })}
      className="fr-hover"
      style={{
        display: "grid",
        gridTemplateColumns: "16px 3px minmax(0,1fr) auto",
        gap: 9,
        alignItems: "center",
        padding: "6px 4px",
        borderRadius: "var(--radius-md)",
        cursor: "pointer",
        touchAction: "pan-y", // a swipe scrolls the list; held still, a finger picks the row up (useDrag)
        ...(picked || pressed ? { background: "color-mix(in srgb, var(--color-accent) 22%, transparent)", boxShadow: "inset 0 0 0 1px color-mix(in srgb, var(--color-accent) 55%, transparent)" } : {}),
      }}
    >
      <Check small done={false} onToggle={() => done({ id: item.id })} />
      <span style={{ alignSelf: "stretch", borderRadius: 2, background: color(item.area, item.preset) }} />
      <span style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
        {naming ? (
          <input
            autoFocus
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            onClick={(e) => e.stopPropagation()}
            onPointerDown={(e) => e.stopPropagation()}
            onBlur={rename}
            onKeyDown={(e) => {
              e.stopPropagation()
              if (e.key === "Enter") rename()
              if (e.key === "Escape") (setTitle(item.title), setNaming(false))
            }}
            aria-label="Name"
            style={{ minWidth: 0, font: "inherit", color: "var(--color-text)", background: "transparent", border: 0, outline: 0, boxShadow: "inset 0 -1.5px 0 var(--color-accent)", padding: 0 }}
          />
        ) : (
          <span {...name} style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", color: item.long_term ? "var(--fr-aged)" : undefined, fontWeight: overdueText ? 600 : undefined }}>
            {item.pointless_late && <ExpiresMark />} {item.title}
          </span>
        )}
        <span className="tnum" style={{ fontSize: 11, color: overdue ? "var(--fr-due)" : "var(--color-neutral-500)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {overdueText ? `${overdueText} · ` : ""}
          {project ? `${project.project.title} · ` : ""}
          {next ? plannedWhen(next.start, today) : "not planned"}
          {item.due && !overdueText && (
            <>
              {" · "}
              <DueLabel due={item.due} prefix="due " routine={item.preset === "Routine"} />
            </>
          )}
        </span>
        {/* a line of its own, wrapping, never cut (18 Nov, a client: "Friday has i…" at the end of the line above,
            "can't view the full text anywhere") */}
        {warning && <span style={{ fontSize: 11, color: "var(--fr-warn)", overflowWrap: "anywhere" }}>{warning}</span>}
      </span>
      <span className="tnum" style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>
        {left ? dur(left) : ""}
      </span>
    </div>
  )
}
