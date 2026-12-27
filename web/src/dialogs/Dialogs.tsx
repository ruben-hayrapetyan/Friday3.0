// The v22 dialogs: the morning brief, what gives when it can't all fit (triage), lightening a week over your usual,
// and locks that make work late.

import { type QueryKey, useQuery, useQueryClient } from "@tanstack/react-query"
import { type ReactNode, type RefObject, useEffect, useRef, useState } from "react"
import { ApiError, errorWords, query, type Schemas } from "@/api/client"
import { Box, H, Icon, Seg } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { runTogether, type Together, undoTogether, useCommand } from "@/hooks/useCommand"
import { useHorizon, usePaces, useSettings, useStatus } from "@/hooks/queries"
import { useClock } from "@/hooks/useClock"
import { ChangeList } from "@/components/ChangeList"
import { because } from "@/lib/changes"
import { clockSpan, dur, greeting, isMorning, lateBy, weekday, when } from "@/lib/format"
import { hoursSaid, overSentence } from "@/lib/load"
import { slippingLine, slippingSaid } from "@/lib/slipping"
import { fromMin } from "@/lib/time"
import { nextBlocks } from "@/lib/todo"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { dayName } from "@/inbox/messages"
import { fixedToday } from "./fixedToday"
import { rockWhen } from "./rockWhen"
import { inAnotherDialog, keepTabInside } from "@/lib/focusTrap"
import { otherTimed, startWords } from "@/now/startWords"

/** A dialog takes the keys while it's open: Esc closes it, and Tab starts inside it (the audit, 31 Oct) and stays
 * there, Shift-Tab too; closed, it gives the focus back to what opened it, or to `back()` when that can move (the
 * audit, 12 Nov: the integration panel let Tab out). A dialog opened over it, with the focus, has the keys instead. */
export function useDialogKeys(onClose: () => void, back?: () => HTMLElement | null): RefObject<HTMLDivElement | null> {
  const box = useRef<HTMLDivElement>(null)
  // what had the focus as it opened, before a box in it takes it (autoFocus): gone back to when it closes
  const [opener] = useState(() => (document.activeElement instanceof HTMLElement ? document.activeElement : null))
  const close = useRef(onClose)
  close.current = onClose
  const backTo = useRef(back)
  backTo.current = back
  useEffect(() => {
    if (!box.current?.contains(document.activeElement)) box.current?.focus({ preventScroll: true })
    const press = (e: KeyboardEvent) => {
      if (!box.current || inAnotherDialog(box.current)) return
      if (e.key === "Escape" && !e.defaultPrevented) close.current()
      else keepTabInside(e, box.current)
    }
    window.addEventListener("keydown", press)
    return () => {
      window.removeEventListener("keydown", press)
      // only when the focus went with the dialog: not when closing it put the focus somewhere on purpose
      const now = document.activeElement
      if (now && now !== document.body && now.isConnected) return
      const to = backTo.current?.() ?? opener
      if (to?.isConnected) to.focus({ preventScroll: true })
    }
  }, [opener])
  return box
}

/** Closing this window once what it sent is answered, if it's still there: closed meanwhile, `onClose` would shut
 * whichever window you opened since (24 Dec, the audit). */
export function useCloseMine(onClose: () => void): () => void {
  const here = useRef(false)
  useEffect(() => {
    here.current = true
    return () => void (here.current = false)
  }, [])
  return () => here.current && onClose()
}

/** `label`: what the dialog is, for a screen reader (the audit, 12 Nov: the brief, what changed and triage had no name). */
export function Modal({ onClose, children, top, width = 560, label }: { onClose: () => void; children: ReactNode; top?: boolean; width?: number; label?: string }) {
  const box = useDialogKeys(onClose)
  return (
    <div className="fr-scrim" style={top ? { alignItems: "flex-start", padding: "56px 24px 24px", background: "color-mix(in srgb, #05070b 60%, transparent)" } : undefined}>
      <div onClick={onClose} style={{ position: "absolute", inset: 0 }} />
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label={label} className="fr-float fr-dialog" style={{ width: `min(${width}px, 100%)`, outline: "none" }}>
        {children}
      </div>
    </div>
  )
}

function Close({ onClose }: { onClose: () => void }) {
  return (
    <button className="btn btn-icon btn-ghost" onClick={onClose} aria-label="Close" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
      <Icon name="x" />
    </button>
  )
}

/** Friday couldn't say (away, or it failed working it out): why, and asking again (23 Dec, the audit: "Everything fits"
 * and "Friday hasn't made a plan yet" stood for any failure). */
function NoAnswer({ error, again }: { error: unknown; again: () => void }) {
  return (
    <div role="alert" style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
      <span style={{ flex: "1 1 200px", color: "var(--fr-due)", textWrap: "pretty" }}>{errorWords(error)}</span>
      <button className="btn btn-secondary" onClick={again}>
        Try again
      </button>
    </div>
  )
}

/** The brief's switch, kept with your settings (Settings → Schedule, and setup's question): `notify.morning_brief`. */
export function useBriefSwitch(): [boolean | undefined, (on: boolean) => void] {
  const notify = (useSettings().data as Record<string, unknown> | undefined)?.notify as { morning_brief: boolean } | undefined
  const save = useCommand("settings_set", { label: () => "Saved" })
  return [notify?.morning_brief, (on) => save({ key: "notify", value: { ...notify, morning_brief: on } })]
}

/** What the latest plan changed and what led to it (3 Nov: `changes` had no screen; the lecture: "ratify actions"). */
export function ChangesDialog({ onClose }: { onClose: () => void }) {
  const { today } = useShell()
  const changes = useQuery({ queryKey: ["changes"], queryFn: () => query("changes"), retry: false })
  return (
    <Modal onClose={onClose} top label="What changed">
      <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6 }}>
          <H size={28}>What changed</H>
          <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{changes.data ? because(changes.data.inputs ?? []) : ""}</span>
        </div>
        <button className="btn btn-icon btn-ghost" onClick={onClose} aria-label="Close" style={{ width: 28, height: 28 }}>
          <Icon name="x" />
        </button>
      </div>
      {changes.isError && !changes.isFetching ? (
        changes.error instanceof ApiError && changes.error.field === "plan" ? (
          <span style={{ color: "var(--color-neutral-400)" }}>Friday hasn’t made a plan yet. Once it has, what each replan moves shows here.</span>
        ) : (
          <NoAnswer error={changes.error} again={() => void changes.refetch()} />
        )
      ) : (
        <ChangeList changes={changes.data} today={today} busy={changes.isFetching} notices={false} />
      )}
    </Modal>
  )
}

export function BriefDialog({ onClose }: { onClose: () => void }) {
  const { today } = useShell()
  const { color } = useLook()
  const answer = useQuery({ queryKey: ["brief"], queryFn: () => query("brief") })
  const brief = answer.data
  const blocks = useHorizon().data?.blocks ?? []
  const paces = usePaces().data
  const pace = useCommand("pace", { label: (o) => o.result.message })
  const start = useCommand("start", { label: () => "Started" })
  const [auto, setAuto] = useBriefSwitch()
  const next = nextBlocks(blocks.filter((b) => b.start.startsWith(today)))
  // A break day is a list, not times, and has no pace (core/vacations.py; 26 Nov, a tester's notes: times and "Push
  // pace" in the brief of a Light day): its things by name, the first not ticked off to start.
  const away = brief?.vacation
  const first = away ? brief?.rocks.find((r) => !r.ticked) : brief?.rocks.map((r) => next.get(r.item_id)).find(Boolean)
  // one start everywhere (now/startWords, 24 Nov): while something else is timed, Switch says it stops that
  const status = useStatus().data
  const starting = first ? startWords(otherTimed(status, first.item_id), false) : null
  return (
    <Modal onClose={onClose} top width={720} label="Morning brief">
      <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ fontSize: 13, color: "var(--color-neutral-400)" }}>{dayName(today)}</span>
          <H size={40} style={{ lineHeight: 0.95 }}>
            {greeting(fromMin(useClock()))}
          </H>
          <span style={{ fontSize: 15, color: "var(--color-neutral-200)", textWrap: "pretty", maxWidth: 560 }}>{brief ? brief.summary : answer.isFetching ? "Working out your day…" : ""}</span>
        </div>
        <Close onClose={onClose} />
      </div>
      {!brief && answer.isError && !answer.isFetching && <NoAnswer error={answer.error} again={() => void answer.refetch()} />}
      {brief && (
        <>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <span className="fr-kicker">What matters today</span>
            {brief.rocks.map((r) => {
              const b = next.get(r.item_id)
              return (
                <div key={r.item_id} style={{ display: "grid", gridTemplateColumns: "4px minmax(0,1fr) auto", gap: 14, alignItems: "center", padding: "12px 14px 12px 0", borderRadius: "var(--radius-md)", background: "var(--color-bg)" }}>
                  <span style={{ alignSelf: "stretch", borderRadius: "0 2px 2px 0", background: color(b?.area, b?.preset) }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
                    <H size={18} style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                      {r.title}
                    </H>
                    <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>{r.due ? `${r.hard ? "Hard deadline" : "Due"} ${when(r.due, today)}` : "No due date"}</span>
                  </span>
                  <span className="tnum" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 1 }}>
                    <span style={{ fontWeight: 500 }}>{rockWhen(!!away, r, b)}</span>
                    <span className="fr-kicker">{r.planned_min ? dur(r.planned_min) : ""}</span>
                  </span>
                </div>
              )
            })}
            {!brief.rocks.length && <span style={{ color: "var(--color-neutral-400)" }}>Nothing big today.</span>}
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0,1fr))", gap: 24 }}>
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <span className="fr-kicker">Fixed today</span>
              {fixedToday(brief.fixed).map(({ item: f, time }) => (
                <div key={f.id} className="fr-row" style={{ display: "grid", gridTemplateColumns: "minmax(64px, max-content) minmax(0,1fr)", gap: 10, padding: "6px 0" }}>
                  {/* a time wider than its column pushed the title past the row on a phone (17 Nov) */}
                  <span className="tnum" style={{ color: "var(--color-neutral-300)", whiteSpace: "nowrap" }}>
                    {time}
                  </span>
                  <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>{f.title}</span>
                </div>
              ))}
              {!brief.fixed.length && <span style={{ color: "var(--color-neutral-500)" }}>Nothing fixed.</span>}
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <span className="fr-kicker">Heads up</span>
              {brief.alerts.map((a) => (
                <div key={`${a.item_id}${a.kind}`} className="fr-row" style={{ display: "grid", gridTemplateColumns: "16px minmax(0,1fr)", gap: 10, alignItems: "start", padding: "6px 0" }}>
                  <Icon name="warning" size={14} style={{ color: "var(--fr-warn)", marginTop: 2 }} />
                  <span>
                    {/* its latest start is gone by when it can't be finished in time (23 Dec) */}
                    {a.title}: {a.kind === "triage" ? "doesn't fit before its due" : `start by ${when(a.latest_start, today)}`}
                  </span>
                </div>
              ))}
              {!brief.alerts.length && <span style={{ color: "var(--color-neutral-500)" }}>Nothing pressing.</span>}
            </div>
          </div>
        </>
      )}
      {brief?.sleep && (
        // Tracked sleep: a short night, and the Easy day to answer it with.
        <div className="fr-well" style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 12px", marginTop: 12 }}>
          <Icon name="moon" size={16} style={{ color: "var(--color-accent-300)", flex: "none" }} />
          <span style={{ flex: 1, textWrap: "pretty" }}>{brief.sleep}</span>
          {!away && (
            <button className="btn btn-secondary" onClick={() => pace({ name: "Easy", for_days: 1 })} style={{ fontSize: 12 }}>
              Easy today
            </button>
          )}
        </div>
      )}
      <div className="fr-row" style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", paddingTop: 16 }}>
        {away ? (
          <span className="fr-kicker" style={{ flex: 1, minWidth: 160 }}>
            {/* the break's own words, as its day's list has them (breaks/BreakDay.tsx) */}
            {`${away.name} · day ${away.day_n} of ${away.days} · ${away.mode === "off" ? "Off: nothing to do" : "whenever suits, no set times"}`}
          </span>
        ) : (
          <>
            <span className="fr-kicker">Pace today</span>
            {paces && <Seg options={Object.keys(paces.paces)} value={paces.now_label} onPick={(p) => pace({ name: p, for_days: 1 })} />}
            <span className="fr-kicker" style={{ flex: 1, minWidth: 160 }}>
              {brief?.pace ?? "Deadlines hold whatever you pick."}
            </span>
          </>
        )}
        <button className="btn btn-ghost" onClick={onClose}>
          See the plan
        </button>
        {first && starting?.alongside && (
          <button className="btn btn-secondary" onClick={() => (start({ id: first.item_id, alongside: true }), onClose())} title={`Times this too: ${otherTimed(status, first.item_id)} keeps going`}>
            <Icon name="plus" />
            Alongside
          </button>
        )}
        {first && starting && (
          <button className="btn btn-primary" onClick={() => (start({ id: first.item_id }), onClose())} title={starting.hint}>
            <Icon name="play" />
            {starting.alongside ? `Switch to ${first.title}` : `Start ${first.title}`}
          </button>
        )}
      </div>
      <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12, color: "var(--color-neutral-500)", cursor: "pointer" }}>
        <input
          type="checkbox"
          checked={auto ?? true}
          onChange={(e) => setAuto(e.target.checked)}
          style={{ accentColor: "var(--color-accent)" }}
        />
        Show this when I open Friday each morning
      </label>
    </Modal>
  )
}

/** Whether the brief should open by itself: once a morning on this device, while its switch is on. */
export function briefDue(today: string): boolean {
  try {
    if (localStorage.getItem("friday-brief-shown") === today) return false
    localStorage.setItem("friday-brief-shown", today)
  } catch {
    return false // storage blocked: don't open it on every load
  }
  return isMorning(new Date().getHours()) // not at 1am either: that's the end of the day before
}

/** An event you could skip (personal's Going | Skip switch, large): skipping keeps it on your calendar and only stops
 * it blocking time; Going means Friday stops asking about it. Either happens at once and says so on the row (30 Oct:
 * "when it says skip salsa... and it says going/skip, neither of those buttons work": Going waited on the options
 * being worked out again, and Skip only marked it for Apply). */
type Said = "working" | "skipped" | "going"
/** What Going means from then on (your answer, 19 Nov; 24 Dec, the audit: it said Friday won't suggest it again, and then
 * it did, for work that's pointless late). */
const GOING = "only suggested again for work that can’t be done late"
/** How much less late an option leaves things: "−3h", "−2 days". */
const savedSaid = (hours: number) => (hours > 0 ? `−${lateBy(hours)}` : "−0h")
function SkipRow({ option, said, onSkip, onGoing }: { option: Schemas["TriageOption"]; said?: Said; onSkip: () => void; onGoing: () => void }) {
  // one you've worked through before is offered to work through, not skip (30 Nov, your answer)
  const through = option.action.startsWith("Work through ")
  return (
    <div className="fr-hover" style={{ display: "flex", flexWrap: "wrap", gap: "8px 12px", alignItems: "center", padding: 12, borderRadius: "var(--radius-md)", background: said === "skipped" ? "color-mix(in srgb, var(--color-accent) 10%, transparent)" : undefined, opacity: said === "going" ? 0.6 : 1 }}>
      <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0, flex: "1 1 220px" }}>
        <span style={{ fontWeight: 500 }}>{option.action}</span>
        <span style={{ fontSize: 12, color: "var(--color-neutral-400)", textWrap: "pretty" }}>
          {said === "going" ? `You’re going: ${GOING}` : said === "skipped" ? (through ? "Working through it: Friday plans work in its time" : "Skipped: it stays on your calendar, and Friday plans work over it") : option.side_effects?.join("; ")}
        </span>
      </span>
      <span className="tnum" style={{ fontSize: 13, fontWeight: 500, color: "var(--color-accent-300)", whiteSpace: "nowrap" }}>
        {savedSaid(option.late_hours_saved)}
      </span>
      <span className="fr-seg big" role="group" aria-label={`Going to ${option.skip_title}?`}>
        <button aria-pressed={said === "going"} onClick={onGoing} disabled={!!said} title={`You go to it: ${GOING}`}>
          Going
        </button>
        <button aria-pressed={said === "skipped"} onClick={onSkip} disabled={!!said} title={through ? "Work through it this time: you're there, and Friday plans work in its time" : "Skip it this time: it stays on your calendar"}>
          {through ? "Work through" : "Skip"}
        </button>
      </span>
    </div>
  )
}

/** "Pick an event to work through…" (30 Nov, a tester: "ask if there is an event you can skip/work through"; your
 * answer): the events before the late work's due, each one click to work through. */
function PickEvent({ events }: { events: Schemas["TriageEvent"][] }) {
  const [open, setOpen] = useState(false)
  const client = useQueryClient()
  const toast = useToast()
  const [done, setDone] = useState<number[]>([])
  const pick = async ({ id, title }: Schemas["TriageEvent"]) => {
    const again = () => setDone((was) => was.filter((x) => x !== id))
    setDone((was) => [...was, id])
    const did = await runTogether(client, toast, [{ command: "event_choice", input: { id, choice: "through" } }])
    if (!did) return again() // refused: yours to press again
    // and undone too (24 Dec, the audit: it still read "Working through it", with nothing to press)
    toast({ message: saidOf(did, `Working through ${title}: Friday can plan work in its time`), action: { label: "Undo", run: async () => (await undoTogether(client, toast, did)) && again() } })
    client.invalidateQueries({ queryKey: ["triage"] })
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <button className="fr-plain fr-link" onClick={() => setOpen(!open)} aria-expanded={open} style={{ alignSelf: "flex-start", fontSize: 13 }}>
        Pick an event to work through…
      </button>
      {open &&
        events.map((e) => (
          <div key={e.id} style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: "6px 12px", borderRadius: "var(--radius-md)" }}>
            <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
              <span style={{ fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{e.title}</span>
              <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
                {weekday(e.start.slice(0, 10))} {clockSpan(e.start, e.end)}
              </span>
            </span>
            <button
              className="btn btn-secondary"
              disabled={done.includes(e.id)}
              onClick={() => pick(e)}
              style={{ fontSize: 12 }}
            >
              {done.includes(e.id) ? "Working through it" : "Work through"}
            </button>
          </div>
        ))}
    </div>
  )
}

/** An option by what it does, not only its words: two events of one name on one day read the same (24 Dec: ticking one
 * applied both, and skipping one marked the other skipped). */
const optionKey = (o: { action: string; steps: unknown }) => `${o.action} ${JSON.stringify(o.steps)}`

/** What an option sets: a command, the thing it changes, and what of it ("edit 5 due"). */
const sets = (o: Pickable) =>
  o.steps.flatMap(({ command, input }) => {
    const { id, date, ...rest } = (input ?? {}) as Record<string, unknown>
    return Object.keys(rest).map((what) => `${command} ${id ?? date} ${what}`)
  })
type Pickable = { action: string; steps: { command: string; input?: unknown }[] }

/** The options ticked once `o` is pressed. Two that set the same thing are one or the other, so ticking one unticks the
 * other (24 Dec, the audit: a due moved 3 days later and 1 day later, both ticked, said "On time" and ended 1 day on). */
function pressed(chosen: string[], options: Pickable[], o: Pickable): string[] {
  const key = optionKey(o)
  if (chosen.includes(key)) return chosen.filter((x) => x !== key)
  const mine = new Set(sets(o))
  const clash = new Set(options.filter((other) => sets(other).some((s) => mine.has(s))).map(optionKey))
  return [...chosen.filter((x) => !clash.has(x)), key]
}

/** An answer worked out since this window opened, never the last time's: its options stood ready to tick for the
 * seconds the new one takes, then changed under the pointer (23 Dec, the audit), and stayed there when the new one
 * couldn't be worked out (24 Dec, the audit). Later ones take its place where they are. */
function useSinceOpened<T>(key: QueryKey, answer: T | undefined): T | undefined {
  const answers = useQueryClient().getQueryState(key)?.dataUpdateCount ?? 0
  const [before] = useState(answers)
  return answers > before ? answer : undefined
}

/** What picking an option did, said, with its Undo: in What if it's tried, not made. */
function saidOf(did: Together, what: string): string {
  return did.staged.length && !did.ids.length ? `In What if: ${what}` : what
}

export function TriageDialog({ onClose }: { onClose: () => void }) {
  // Several quick replans on the server, so a few seconds.
  const triage = useQuery({ queryKey: ["triage"], queryFn: () => query("triage"), staleTime: 0 })
  const client = useQueryClient()
  const toast = useToast()
  const { today } = useShell()
  const [chosen, setChosen] = useState<string[]>([]) // options, by `optionKey`
  const [said, setSaid] = useState<Record<string, Said>>({}) // the events answered, by option
  const say = (o: Schemas["TriageOption"], to: Said | null) =>
    setSaid((was) => {
      const next = { ...was }
      if (to) next[optionKey(o)] = to
      else delete next[optionKey(o)]
      return next
    })
  const data = useSinceOpened(["triage"], triage.data)
  const close = useCloseMine(onClose)
  const working = triage.isFetching && !data
  const failed = triage.isError && !triage.isFetching
  // how long after its due each thing finishes, never hours of work (23 Dec, the audit: "45.5 h of work won't make it",
  // of a 30-minute report)
  const lateOnes = data?.late_items ?? []
  const late = lateOnes.reduce((s, i) => s + i.hours, 0)
  // past a due that can slip: never "Everything fits" (23 Dec, the audit)
  const slipping = data?.slipping ?? []
  const options = data?.options ?? []
  const picked = options.filter((o) => chosen.includes(optionKey(o))) // what's still offered of what you ticked
  const counted = options.filter((o) => picked.includes(o) || said[optionKey(o)] === "skipped")
  const saved = Math.min(late, counted.reduce((s, o) => s + o.late_hours_saved, 0))
  const best = options.reduce<Schemas["TriageOption"] | null>((b, o) => (!b || o.late_hours_saved > b.late_hours_saved ? o : b), null)
  // An option may take several commands (a night override per day); they apply, and undo, together.
  const [applying, setApplying] = useState(false)
  const apply = async () => {
    if (applying || !picked.length) return // a second click doesn't apply them twice
    setApplying(true)
    const did = await runTogether(client, toast, picked.flatMap((o) => o.steps))
    setApplying(false)
    if (!did) return
    toast({ message: saidOf(did, picked.map((o) => o.action).join(", ")), action: { label: "Undo", run: () => void undoTogether(client, toast, did) } })
    client.invalidateQueries()
    close()
  }
  const toggle = (o: Pickable) => setChosen(pressed(chosen, options, o))
  const leave = useCommand("late_accept", { label: (o) => o.result.message ?? "Left late" })
  // "I'm going". Said on the row at once, with an undo as Skip's (24 Dec, the audit: a wrong press couldn't be taken
  // back); the options are worked out again behind it.
  const going = async (o: Schemas["TriageOption"]) => {
    const again = () => void client.invalidateQueries({ queryKey: ["triage"] })
    say(o, "going")
    const did = await runTogether(client, toast, [{ command: "event_going", input: { title: o.skip_title } }])
    if (!did) return say(o, null)
    toast({ message: saidOf(did, `You’re going to ${o.skip_title}: ${GOING}`), action: { label: "Undo", run: async () => (await undoTogether(client, toast, did)) && (say(o, null), again()) } })
    again()
  }
  // Skipping it this time: done at once, with an undo.
  const skip = async (o: Schemas["TriageOption"]) => {
    say(o, "working")
    const did = await runTogether(client, toast, o.steps)
    if (!did) return say(o, null)
    say(o, "skipped")
    toast({ message: saidOf(did, `${o.action}: it stays on your calendar`), action: { label: "Undo", run: async () => (await undoTogether(client, toast, did)) && say(o, null) } })
    client.invalidateQueries({ queryKey: ["plan"] })
  }
  return (
    <Modal onClose={onClose} label="What gives when it can't all fit">
      <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
          <H size={26} style={{ lineHeight: 1.05 }}>
            {working ? "Working out what could give" : !data ? "Couldn’t work out what could give" : lateOnes.length > 1 ? `${lateOnes.length} things won’t make it` : late ? `${lateOnes[0].title} won’t make it` : slipping.length ? slippingSaid(slipping) : "Everything fits"}
          </H>
          <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>
            {late ? `Late now: ${lateOnes.map((i) => `${i.title} (${lateBy(i.hours)})`).join(", ")}. Each option was tried on a copy of your plan.` : working ? "Trying options…" : slipping.length ? "Nothing that has to be on time is late, so nothing has to give." : data ? "Nothing is going late." : ""}
          </span>
          {/* only when it's proven; when it can't be told, nothing is said (UI/least-late, the user's yes, 25 Dec) */}
          {late > 0 && data?.no_less_late && <span style={{ fontWeight: 600, marginTop: 4, textWrap: "pretty" }}>No plan can make this less late. Something has to give.</span>}
        </div>
        <Close onClose={onClose} />
      </div>
      {late > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <div className="tnum" style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
            <span style={{ color: "var(--color-neutral-300)" }}>{lateBy(late)} late {lateOnes.length > 1 ? "in all" : "now"}</span>
            <span style={{ color: saved >= late ? "var(--color-accent-300)" : "var(--fr-warn)" }}>{counted.length ? (saved < late ? `${lateBy(late - saved)} late after these` : "On time after these") : options.length ? "Pick what gives" : "Nothing to pick"}</span>
          </div>
          <div style={{ position: "relative", height: 8, borderRadius: 4, background: "color-mix(in srgb, var(--color-text) 8%, transparent)", overflow: "hidden" }}>
            <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${(saved / late) * 100}%`, background: saved >= late ? "var(--color-accent)" : "var(--fr-warn)" }} />
          </div>
        </div>
      )}
      {late > 0 && slipping.length > 0 && <span style={{ fontSize: 13, color: "var(--color-neutral-300)" }}>Also, {slippingSaid(slipping)}.</span>}
      {!late && slipping.length > 0 && (
        <ul style={{ display: "flex", flexDirection: "column", gap: 6, margin: 0, padding: 0, listStyle: "none" }}>
          {slipping.map((i) => (
            <li key={i.item_id} style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
              <span style={{ fontWeight: 500 }}>{i.title}</span>
              <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
                {slippingLine(i, today)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {failed && <NoAnswer error={triage.error} again={() => void triage.refetch()} />}
      {/* nothing tried helps: said so, and where to go from here (20 Nov, a user's notes: "Pick what gives" over nothing) */}
      {late > 0 && !options.length && (
        <span role="status" style={{ fontSize: 13, color: "var(--color-neutral-300)", textWrap: "pretty" }}>
          Nothing Friday tried gets this done in time: skipping an event, staying up later or getting up earlier, or other work waiting. In the Inbox, leave it late, move its due or drop it.
        </span>
      )}
      {options.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="fr-kicker" style={{ paddingBottom: 2 }}>
            Best options first. Pick one or combine them.
          </span>
          {options.map((o) =>
            o.skip_title ? (
              <SkipRow key={optionKey(o)} option={o} said={said[optionKey(o)]} onSkip={() => skip(o)} onGoing={() => going(o)} />
            ) : (
            <button
              key={optionKey(o)}
              onClick={() => toggle(o)}
              aria-pressed={chosen.includes(optionKey(o))}
              disabled={o.late_hours_saved <= 0}
              className="fr-plain fr-hover"
              style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: 12, borderRadius: "var(--radius-md)", background: chosen.includes(optionKey(o)) ? "color-mix(in srgb, var(--color-accent) 10%, transparent)" : undefined }}
            >
              <Box on={chosen.includes(optionKey(o))} />
              <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
                <span style={{ display: "flex", gap: 8, alignItems: "center", fontWeight: 500 }}>
                  {o.action}
                  {o === best && <span className="fr-tag accent">Best fit</span>}
                </span>
                <span style={{ fontSize: 12, color: "var(--color-neutral-400)", textWrap: "pretty" }}>{o.side_effects?.join("; ") || "Nothing else changes."}</span>
              </span>
              <span className="tnum" style={{ fontSize: 13, fontWeight: 500, color: o.late_hours_saved > 0 ? "var(--color-accent-300)" : "var(--color-neutral-500)", whiteSpace: "nowrap" }}>
                {savedSaid(o.late_hours_saved)}
              </span>
            </button>
            ),
          )}
        </div>
      )}
      {late > 0 && !!data?.events?.length && <PickEvent events={data.events} />}
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span className="fr-kicker" style={{ flex: "1 1 200px" }}>
          Every change can be undone from the plan.
        </span>
        <button className="btn btn-ghost" onClick={onClose}>
          Cancel
        </button>
        {/* always there (30 Nov, a tester's list of what late work should offer: "Leave it late") */}
        {late > 0 && !!data?.late_ids?.length && (
          <button className="btn btn-secondary" onClick={() => (leave({ item_ids: data.late_ids ?? [] }), onClose())}>
            Leave it late
          </button>
        )}
        <button className="btn btn-primary" onClick={apply} disabled={!picked.length || applying}>
          Apply {picked.length > 1 ? `${picked.length} changes` : ""}
        </button>
      </div>
    </Modal>
  )
}

/** Ways to plan less in a week (or a day) that holds more than your usual (15 Nov: the Load ahead's button opened what
 * gives when work is late, which said "Everything fits" while the week read over): flexible work there, started after
 * it, each tried on a copy of your plan and none making anything late. Picked ones apply together, with one Undo. */
export function LightenDialog({ start, days, label, planned, usual, late, onClose }: { start: string; days: 1 | 7; label: string; planned: number; usual: number; late: number; onClose: () => void }) {
  const { setDialog } = useShell()
  const ways = useQuery({ queryKey: ["lighten", start, days], queryFn: () => query("lighten", { start, days }), staleTime: 0 })
  const client = useQueryClient()
  const toast = useToast()
  const [chosen, setChosen] = useState<string[]>([])
  const [applying, setApplying] = useState(false)
  const data = useSinceOpened(["lighten", start, days], ways.data)
  const close = useCloseMine(onClose)
  const options = data?.options ?? []
  const picked = options.filter((o) => chosen.includes(optionKey(o)))
  const after = planned - picked.reduce((s, o) => s + o.hours_moved, 0)
  const toggle = (o: Pickable) => setChosen(pressed(chosen, options, o))
  const apply = async () => {
    if (applying || !picked.length) return // a second click doesn't apply them twice
    setApplying(true)
    const did = await runTogether(client, toast, picked.flatMap((o) => o.steps))
    setApplying(false)
    if (!did) return
    toast({ message: saidOf(did, picked.map((o) => o.action).join(", ")), action: { label: "Undo", run: () => void undoTogether(client, toast, did) } })
    client.invalidateQueries()
    close()
  }
  return (
    <Modal onClose={onClose} label={`Lighten ${label}`}>
      <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
          <H size={26} style={{ lineHeight: 1.05 }}>
            Lighten {label}
          </H>
          <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{overSentence(label, planned, usual, late)}</span>
        </div>
        <Close onClose={onClose} />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <div className="tnum" style={{ display: "flex", justifyContent: "space-between", gap: 12, fontSize: 12 }}>
          <span style={{ color: "var(--color-neutral-300)" }}>{hoursSaid(planned)} planned now</span>
          <span style={{ color: after <= usual + 0.05 ? "var(--color-accent-300)" : "var(--fr-warn)" }}>{picked.length ? `${hoursSaid(after)} after these, your usual ${hoursSaid(usual)}` : `Your usual ${hoursSaid(usual)}`}</span>
        </div>
        <div style={{ position: "relative", height: 8, borderRadius: 4, background: "color-mix(in srgb, var(--color-text) 8%, transparent)", overflow: "hidden" }}>
          <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${Math.min(100, (after / Math.max(planned, 0.1)) * 100)}%`, background: after <= usual + 0.05 ? "var(--color-accent)" : "var(--fr-warn)" }} />
          <div style={{ position: "absolute", top: 0, bottom: 0, left: `${Math.min(100, (usual / Math.max(planned, 0.1)) * 100)}%`, width: 2, background: "var(--color-text)" }} />
        </div>
      </div>
      {ways.isFetching && !data && <span style={{ color: "var(--color-neutral-400)" }}>Trying what could move…</span>}
      {ways.isError && !ways.isFetching && <NoAnswer error={ways.error} again={() => void ways.refetch()} />}
      {data && !options.length && (
        <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>
          Nothing there can move out without being late: the rest is due by then, or fixed in place.
        </span>
      )}
      {options.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="fr-kicker" style={{ paddingBottom: 2 }}>
            Each was tried on a copy of your plan: none makes anything late. Pick one or more.
          </span>
          {options.map((o) => (
            <button
              key={optionKey(o)}
              onClick={() => toggle(o)}
              aria-pressed={chosen.includes(optionKey(o))}
              className="fr-plain fr-hover"
              style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: 12, borderRadius: "var(--radius-md)", background: chosen.includes(optionKey(o)) ? "color-mix(in srgb, var(--color-accent) 10%, transparent)" : undefined }}
            >
              <Box on={chosen.includes(optionKey(o))} />
              <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
                <span style={{ fontWeight: 500, overflowWrap: "anywhere" }}>{o.action}</span>
                <span style={{ fontSize: 12, color: "var(--color-neutral-400)", textWrap: "pretty" }}>{o.side_effects?.join("; ") || "Nothing else changes."}</span>
              </span>
              <span className="tnum" style={{ fontSize: 13, fontWeight: 500, color: "var(--color-accent-300)", whiteSpace: "nowrap" }}>
                −{hoursSaid(o.hours_moved)}
              </span>
            </button>
          ))}
        </div>
      )}
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span className="fr-kicker" style={{ flex: 1 }}>
          Every change can be undone.
        </span>
        {late > 0 && (
          <button className="btn btn-ghost" onClick={() => (onClose(), setDialog("triage"))}>
            See what’s late
          </button>
        )}
        <button className="btn btn-ghost" onClick={onClose}>
          Cancel
        </button>
        <button className="btn btn-primary" onClick={apply} disabled={!picked.length || applying}>
          Apply {picked.length > 1 ? `${picked.length} changes` : ""}
        </button>
      </div>
    </Modal>
  )
}
