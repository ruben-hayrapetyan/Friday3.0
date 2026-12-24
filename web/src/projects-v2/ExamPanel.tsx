// An exam, in the Projects page's popup (16 Nov, the user: the exam's fields and adding its prep were unintuitive): when it is and
// how ready you are; its prep as a list you change in place (tick it, rename it, how long, by when, delete it) with
// + Add prep for another; then its tag and exam focus as rows. Every change shows at once.
// Its own name and time are changed where they are too, and it can be deleted (6 Dec, the user: "when i click on an
// exam, after making it i can't change the date, and i can't delte it ... i want everything to be customizable if the
// user clicks on the space"): a click on the name renames it; a click on its time opens its day, start and length, as
// New exam asks them; moved, its prep due at it moves with it (the server's edit). Delete takes its open prep with it,
// and Undo brings all of it back.

import { type QueryClient, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import type { Item } from "@/api/client"
import { Check, Icon } from "@/components/fr/controls"
import { DayBox } from "@/components/fr/DayBox"
import { TimeInput } from "@/components/fr/TimeInput"
import { useToast } from "@/components/Toasts"
import { before, notAdded } from "@/components/todo/QuickAdd"
import { useAreas, useHorizon, useSettings } from "@/hooks/queries"
import { useClock } from "@/hooks/useClock"
import { useCommand } from "@/hooks/useCommand"
import { EXAM_HOURS } from "@/lib/ampm"
import { dur, when } from "@/lib/format"
import { type FocusPick, focusChoices, focusValue } from "@/projects/examFocus"
import { countdown, course, prepState, sitting, summary } from "@/projects/exams"
import { TONE, useTag } from "@/projects/parts"
import { useRules } from "@/rules/RulesPage"
import { useShell } from "@/shell/ShellContext"
import { useLook } from "@/theme/LookProvider"
import { DuePicker, LengthField } from "@/todo/Pickers"
import type { Exam } from "./model"
import { Renamable } from "./Rename"
import { Choices, DropField, Rows, SettingRow } from "./Rows"

/** A change to one of an exam's prep, shown before the server answers; `null` takes it away. */
function changedPrep(client: QueryClient, prepId: number, change: Partial<Item> | null): void {
  client.setQueryData<Exam[]>(["exams"], (list) =>
    list?.map((e) => ({ ...e, prep: change === null ? e.prep.filter((p) => p.item.id !== prepId) : e.prep.map((p) => (p.item.id === prepId ? { ...p, item: { ...p.item, ...change } } : p)) })),
  )
}


/** The exam changed before the server answers: its name, or its time with its prep due at it moved along (as the
 * server's edit moves them: due at the exam, or after its new start). */
function changedExam(client: QueryClient, id: number, change: { title?: string; start?: string; end?: string }): void {
  client.setQueryData<Exam[]>(["exams"], (list) =>
    list?.map((x) => {
      if (x.item.id !== id) return x
      const was = x.item.start ?? ""
      const to = change.start
      const moves = (p: Item) => !!to && to !== was && p.status === "todo" && !!p.due && (p.due >= was || p.due > to)
      return { ...x, item: { ...x.item, ...change }, prep: x.prep.map((p) => (moves(p.item) ? { ...p, item: { ...p.item, due: to ?? p.item.due } } : p)) }
    }),
  )
}

// A time as written ("2026-12-11T09:00"), moved by minutes on the clock: read as UTC so a time change at night can't
// shift it
const minutesBetween = (a: string, b: string) => Math.round((Date.parse(`${b.slice(0, 16)}:00Z`) - Date.parse(`${a.slice(0, 16)}:00Z`)) / 60_000)
const later = (at: string, minutes: number) => new Date(Date.parse(`${at.slice(0, 16)}:00Z`) + minutes * 60_000).toISOString().slice(0, 16)

export function ExamPanel({ exam, onDeleted }: { exam: Exam; onDeleted?: () => void }) {
  const { today, setPlace } = useShell()
  const { color } = useLook()
  const navigate = useNavigate()
  const now = useClock()
  const blocks = useHorizon().data?.blocks ?? []
  const e = exam.item
  const start = e.start ?? `${today}T00:00`
  const end = e.end ?? start
  const area = e.area ?? exam.prep.find((p) => p.item.area)?.item.area ?? null
  const tint = color(area)
  const states = exam.prep.map((p) => prepState(p, blocks, start, today))
  const line = summary(exam, states, today)
  const [open, setOpen] = useState<"tag" | "focus" | null>(null)
  const retag = useTag(e.id, e.title)
  const areas = (useAreas().data ?? []).filter((a) => !a.archived).map((a) => a.name)
  // this exam's own days of focus, else the rule's (19 Nov, a user's notes: "what is the point of this dropdown if it
  // affects all classes' exams and not just this one?"; your answer: "do each exam"); someone without exams never
  // sees it, as it's only in an exam's popup
  const focus = (useRules().data ?? []).find((r) => r.type === "exam_focus" && r.enabled) // the one the server reads: the first switched on
  // what the rule gives this exam, as the server and the planner read it (by its name): the popup's own reading of the
  // rule had said "5 days before" of an exam the rule isn't for (19 Nov, a user's notes)
  const ruleDays = exam.rule_days ?? null
  const focusDays = exam.focus_days // null: none for this exam
  const each = ((useSettings().data as Record<string, unknown> | undefined)?.exam_focus_each ?? {}) as Record<string, number>
  const save = useCommand("settings_set", {
    label: () => `${e.title}: saved`,
    optimistic: (client, input) => {
      const days = (input.value as Record<string, number>)[String(e.id)]
      const own = String(e.id) in (input.value as Record<string, number | null>)
      client.setQueryData<Exam[]>(["exams"], (list) => list?.map((x) => (x.item.id !== e.id ? x : { ...x, focus_days: own ? days : ruleDays, focus_own: own })))
    },
  })
  // a number of days (0 its own day), or none, for this exam alone; "As your other exams" follows the rule again
  const pickFocus = (pick: FocusPick) => {
    const rest = Object.fromEntries(Object.entries(each).filter(([k]) => k !== String(e.id)))
    save({ key: "exam_focus_each", value: pick === "rule" ? rest : { ...rest, [String(e.id)]: pick === "none" ? null : pick } })
  }
  const total = exam.done_min + exam.remaining_min
  const edit = useCommand("edit", { label: () => "Saved", optimistic: (client, input) => changedExam(client, e.id, { ...(input.title ? { title: input.title } : {}), ...(input.start ? { start: input.start, end: input.end ?? undefined } : {}) }) })
  const [changing, setChanging] = useState(false) // its day, start and length, open under its time
  const openPrep = exam.prep.filter((p) => p.item.status === "todo").length
  const drop = useCommand("drop", {
    label: () => `${e.title} deleted${openPrep ? `, with its prep` : ""}`,
    optimistic: (client) => client.setQueryData<Exam[]>(["exams"], (list) => list?.filter((x) => x.item.id !== e.id)),
  })
  return (
    <>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-eyebrow" style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span style={{ width: 10, height: 10, borderRadius: 3, background: tint }} />
          {course({ ...e, area }) ?? "Exam"} · {countdown(start, end, now, today)}
        </span>
        <Renamable heading={26} value={e.title} what="exam" onRename={(title) => edit({ id: e.id, title })} />
        <button
          type="button"
          className="fr-plain fr-editable tnum"
          onClick={() => setChanging(!changing)}
          aria-expanded={changing}
          aria-label={`When: ${sitting(start, end)}`}
          title="Click to change its day or time"
          style={{ fontSize: 13, color: "var(--color-neutral-300)", alignSelf: "flex-start" }}
        >
          {sitting(start, end)}
          <span className="fr-edit-hint" aria-hidden>
            <Icon name="pencil-simple" size={12} />
          </span>
        </button>
      </div>
      {changing && <ExamWhen start={start} end={end} today={today} onChange={(s, en) => edit({ id: e.id, start: s, end: en })} onDone={() => setChanging(false)} />}
      <div className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 6, padding: "12px 14px" }}>
        <span style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "baseline" }}>
          <span style={{ fontWeight: 500 }}>Prep</span>
          <span className="tnum" style={{ fontSize: 13 }}>{total ? `${dur(exam.done_min) || "0m"} of ${dur(total)} done` : "None yet"}</span>
        </span>
        <span style={{ fontSize: 12, color: TONE[line.tone] }}>{line.text}</span>
      </div>
      <section aria-label="Its prep" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        {exam.prep.map((p) =>
          p.item.id < 0 ? <AddingPrep key={p.item.id} title={p.item.title} /> : <PrepRow key={p.item.id} prep={p.item} examStart={start} today={today} />
        )}
        <AddPrep exam={exam} area={area} start={start} />
      </section>
      <Rows>
        <SettingRow label="Tag" value={e.area ?? "No tag"} open={open === "tag"} onToggle={() => setOpen(open === "tag" ? null : "tag")} note="Its course: its color, and the prep added from here">
          <Choices label="Tag" value={e.area ?? null} onPick={(t: string | null) => (t !== (e.area ?? null) && retag(t), setOpen(null))} options={[{ value: null as string | null, label: "No tag" }, ...areas.map((a) => ({ value: a as string | null, label: a }))]} />
        </SettingRow>
        {/* what "exam focus" does, said as what you'd see (17 Nov: "what does exam focus even mean, its very confusing"),
            set for this exam alone (19 Nov); the rule in Rules is what an exam without its own follows */}
        <SettingRow label="Before this exam" value={focusValue(focusDays)} open={open === "focus"} onToggle={() => setOpen(open === "focus" ? null : "focus")} note={`For this exam only. Work for other classes due after it waits until it's over${exam.focus_own || ruleDays == null ? "" : `; now as your other exams (Rules)`}`}>
          <Choices
            label="Before this exam"
            value={!exam.focus_own ? "rule" : focusDays == null ? "none" : focusDays}
            onPick={(d: FocusPick) => (pickFocus(d), setOpen(null))}
            options={focusChoices(ruleDays, !!focus?.enabled)}
          />
        </SettingRow>
      </Rows>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <button className="fr-plain fr-link" onClick={() => (setPlace({ view: 1, first: start.slice(0, 10) }), navigate("/"))} style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 12 }}>
          <Icon name="calendar-dots" size={13} />
          See the day on the calendar
        </button>
        <button
          className="btn btn-ghost"
          onClick={() => (onDeleted?.(), drop({ id: e.id }))}
          title={openPrep ? "Delete the exam and its prep (Undo brings them back)" : "Delete the exam (Undo brings it back)"}
          style={{ fontSize: 12.5, color: "var(--color-neutral-300)" }}
        >
          <Icon name="trash" size={13} /> Delete exam
        </button>
      </div>
    </>
  )
}

/** When the exam is: its day, when it starts and how long it is, as New exam asks them; each is saved once it's finished
 * (23 Dec, the audit: a day typed as 21 was the 2nd first, and its prep due after that was pulled there and stayed), a
 * start typed without am or pm read as New exam reads it (24 Dec: 5:30 was half past five in the morning). */
function ExamWhen({ start, end, today, onChange, onDone }: { start: string; end: string; today: string; onChange: (start: string, end: string) => void; onDone: () => void }) {
  const day = start.slice(0, 10)
  const time = start.slice(11, 16) || "09:00"
  const length = Math.max(15, minutesBetween(start, end))
  const set = (d: string, t: string, minutes: number) => onChange(`${d}T${t}`, later(`${d}T${t}`, minutes))
  return (
    <div className="fr-well" role="group" aria-label="When the exam is" style={{ display: "flex", flexWrap: "wrap", gap: 14, alignItems: "flex-start", padding: "12px 14px" }}>
      <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-kicker">Day</span>
        <DayBox className="input" value={day} min={today} label="The exam's day" onSave={(d) => set(d, time, length)} />
      </label>
      <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-kicker">Starts</span>
        <TimeInput value={time} step={300} label="When the exam starts" expect={{ hours: EXAM_HOURS }} onChange={(t) => t && t !== time && set(day, t, length)} />
      </label>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-kicker">Length</span>
        <LengthField value={length} onPick={(m) => m && m !== length && set(day, time, m)} label="How long the exam is" amounts={[30, 60, 90, 120, 150, 180, 240]} />
      </div>
      <button className="btn btn-ghost" onClick={onDone} style={{ fontSize: 12, marginLeft: "auto", alignSelf: "center" }}>
        Done
      </button>
    </div>
  )
}

/** A prep added a moment ago, as a project's step (projects/ProjectDetail.tsx AddingStep): nothing to press until Friday
 * has it (24 Dec, the audit: a tick on it went for an id the page had made up, and was refused). */
function AddingPrep({ title }: { title: string }) {
  return (
    <div role="listitem" aria-label={title} style={{ display: "grid", gridTemplateColumns: "20px minmax(0,1fr) auto", gap: 8, alignItems: "center", minHeight: 36, padding: "4px 0", opacity: 0.6 }}>
      <span />
      <span style={{ fontSize: 13, overflowWrap: "anywhere" }}>{title}</span>
      <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>Adding…</span>
    </div>
  )
}

/** One prep: tick it, its name (a click renames it), how long, by when, open it on To-do, and delete. */
function PrepRow({ prep, examStart, today }: { prep: Item; examStart: string; today: string }) {
  const navigate = useNavigate()
  const { tight } = useShell().layout
  const done = useCommand("done", { label: () => `${prep.title}: done`, optimistic: (c) => changedPrep(c, prep.id, { status: "done" }) })
  const reopen = useCommand("reopen", { label: () => `${prep.title}: open again`, optimistic: (c) => changedPrep(c, prep.id, { status: "todo" }) })
  const edit = useCommand("edit", { label: () => "Saved", optimistic: (c, input) => changedPrep(c, prep.id, { ...(input.title ? { title: input.title } : {}), ...(input.duration_min ? { duration_min: input.duration_min } : {}), ...(input.due !== undefined ? { due: input.due ?? null } : {}) }) })
  const drop = useCommand("drop", { label: () => `${prep.title} deleted`, optimistic: (c) => changedPrep(c, prep.id, null) })
  const [naming, setNaming] = useState(false)
  const [title, setTitle] = useState(prep.title)
  const isDone = prep.status === "done"
  const rename = () => (title.trim() && title.trim() !== prep.title && edit({ id: prep.id, title: title.trim() }), setNaming(false))
  const by = !prep.due || prep.due >= examStart ? "by the exam" : `by ${when(prep.due, today)}`
  return (
    <div role="listitem" aria-label={prep.title} style={{ display: "grid", gridTemplateColumns: tight ? "20px minmax(0,1fr)" : "20px minmax(0,1fr) auto auto 28px 28px", gap: tight ? "2px 8px" : 8, alignItems: "center", padding: "4px 0", opacity: isDone ? 0.6 : 1 }}>
      <Check small done={isDone} onToggle={() => (isDone ? reopen({ id: prep.id }) : done({ id: prep.id }))} />
      {naming ? (
        <input
          autoFocus
          className="input"
          value={title}
          onChange={(ev) => setTitle(ev.target.value)}
          onBlur={rename}
          onKeyDown={(ev) => (ev.key === "Enter" ? (ev.preventDefault(), rename()) : ev.key === "Escape" && (ev.preventDefault(), setTitle(prep.title), setNaming(false)))}
          aria-label={`Rename ${prep.title}`}
          style={{ minWidth: 0, padding: "2px 6px", minHeight: 0, fontSize: 13 }}
        />
      ) : (
        <button className="fr-plain fr-hover-text" onClick={() => (setTitle(prep.title), setNaming(true))} title="Click to rename" style={{ minWidth: 0, textAlign: "left", fontSize: 13, overflowWrap: "anywhere", textDecoration: isDone ? "line-through" : undefined }}>
          {prep.title}
        </button>
      )}
      {/* on a phone under its name, which they left a letter or two a line (24 Dec, the audit) */}
      <span data-tools style={tight ? { gridColumn: "2", display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 } : { display: "contents" }}>
        <LengthField value={prep.duration_min ?? null} onPick={(m) => m && m !== prep.duration_min && edit({ id: prep.id, duration_min: m })} label={`Length of ${prep.title}`} amounts={[30, 60, 120, 180, 240, 480]} />
        <DropField label={`When ${prep.title} is due`} value={by}>
          {(close) => <DuePicker value={prep.due ?? examStart} today={today} onPick={(v) => (edit({ id: prep.id, due: v && v > examStart ? examStart : v }), close())} autoFocus={false} />}
        </DropField>
        {/* its notes and planned sessions, as the old exam cards opened it (0.5.0 kept every way in) */}
        <button className="btn btn-icon btn-ghost" onClick={() => navigate(`/todo?item=${prep.id}`)} aria-label={`Open ${prep.title} on To-do`} title="Open it on the To-do page: its notes and planned sessions" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
          <Icon name="arrow-square-out" size={14} />
        </button>
        <button className="btn btn-icon btn-ghost" onClick={() => drop({ id: prep.id })} aria-label={`Delete ${prep.title}`} title="Delete it (Undo brings it back)" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
          <Icon name="trash" size={14} />
        </button>
      </span>
    </div>
  )
}

/** + Add prep: a name and how long, due by the exam, in its course. */
function AddPrep({ exam, area, start }: { exam: Exam; area: string | null; start: string }) {
  const [adding, setAdding] = useState(false)
  const [title, setTitle] = useState("")
  const [minutes, setMinutes] = useState<number>(120)
  const client = useQueryClient()
  const toast = useToast()
  const box = useRef<HTMLInputElement>(null)
  const gone = useRef(false) // the popup closed before Friday answered
  useEffect(() => ((gone.current = false), () => void (gone.current = true)), [])
  const standIn = useRef(0) // the new prep's id until the server gives it one
  const add = useCommand("add", {
    label: (o) => `${o.result.item?.title ?? "Prep"} added`,
    optimistic: (client, input) =>
      client.setQueryData<Exam[]>(["exams"], (list) =>
        list?.map((e) => (e.item.id === exam.item.id ? { ...e, prep: [...e.prep, { item: { ...exam.item, id: standIn.current, title: String(input?.title ?? ""), preset: "Exam prep", when: "window", start: null, end: null, due: start, duration_min: minutes, status: "todo", done_min: 0, remaining_min: minutes } as Item, planned_finish: null }] } : e)),
      ),
  })
  const save = async () => {
    const named = title.trim()
    if (!named) return
    const id = (standIn.current = -Date.now())
    setTitle("")
    const input = { title: named, preset: "Exam prep", due: start, duration_min: minutes, area, before: [exam.item.id] }
    const out = await add(input)
    const made = out?.result.item
    // refused: the name is back in the box, or a click away when the box has another in it or is gone, as a project's
    // step is (24 Dec, the audit: it was lost)
    if (!out && box.current && !box.current.value.trim()) setTitle(named)
    else if (!out) toast(notAdded(named, gone.current ? undefined : () => (setAdding(true), setTitle((now) => before(named, now)), box.current?.focus())))
    // 25 Nov: the stand-in is the server's prep the moment the add is answered, not when the exams are next read: a
    // tick on it in between sent `done` for the stand-in's made-up id, refused, and the prep stayed open (the browser
    // tests, on a busy Mac)
    const real = (p: Exam["prep"][number]) => (p.item.id === id && made ? { ...p, item: made as Item } : p)
    if (made) client.setQueryData<Exam[]>(["exams"], (list) => list?.map((e) => ({ ...e, prep: e.prep.map(real) })))
  }
  if (!adding)
    return (
      <button className="fr-plain fr-link" onClick={() => setAdding(true)} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, padding: "6px 0", alignSelf: "flex-start" }}>
        <Icon name="plus" size={13} /> Add prep
      </button>
    )
  return (
    <div className="fr-well" style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", padding: 10, marginTop: 4 }}>
      <input ref={box} autoFocus className="input" value={title} onChange={(ev) => setTitle(ev.target.value)} onKeyDown={(ev) => (ev.key === "Enter" ? save() : ev.key === "Escape" && (ev.preventDefault(), setAdding(false)))} placeholder="What, e.g. Practice exam 2" aria-label="New prep" style={{ flex: "1 1 180px", minWidth: 0, fontSize: 13 }} />
      <LengthField value={minutes} onPick={(m) => m && setMinutes(m)} label="How long the new prep takes" amounts={[30, 60, 120, 180, 240, 480]} />
      <button className="btn btn-primary" onClick={save} disabled={!title.trim()} style={{ fontSize: 12 }}>
        Add
      </button>
      <button className="btn btn-ghost" onClick={() => setAdding(false)} style={{ fontSize: 12 }}>
        Done
      </button>
    </div>
  )
}
