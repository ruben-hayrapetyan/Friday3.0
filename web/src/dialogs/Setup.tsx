// Setup: the questions when Friday first opens, so the defaults fit you instead of being changed one by one in
// Settings. Each starts from what Friday does now; Skip keeps those. All the answers are saved together at the end
// (`setup_save`, one change you can undo), and the tour follows. Again from Settings, search or the Help menu. Near
// the end the AI is chosen and things are brought in (Google Calendar, course feeds, a syllabus, Gmail), each
// optional and done the moment you do it, with the same controls as Settings → Integrations.
//
// 29 Oct, after a pixel game, Opal, a realistic street and "make it a little less realistic... revert back to doing
// some pixel sprite thing but make it more engaging not just a sprite going from left to right - make the sprite a lot
// better": a walk through your week. A small college town in late October, drawn as pixel art (walk/World.ts), and
// someone who walks you through it (walk/character.ts): up in their room when the alarm goes, at the library, at the
// notice board, home on the sofa, asleep, in the park, at the café, at the post office. Each question is asked where
// it happens, in a game's dialog box, and the place shows your answer: the clock, the books, the essay's day. Next stop
// walks on (the hours pass in the sky as they go); the end is the town at dusk and your week. No gradients (29 Oct:
// "i don't want gradients in the startup page"): every color flat.

import "./setup.css"
import "@fontsource/pixelify-sans/500.css"
import "@fontsource/pixelify-sans/600.css"
import "@fontsource/pixelify-sans/700.css"
import "./walkDigits"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { type CSSProperties, type ReactNode, type RefObject, useCallback, useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { query, type Schemas } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { useInbox } from "@/inbox/InboxPage"
import { SLEEP_HOURS } from "@/lib/ampm"
import { inAnotherDialog, keepTabInside } from "@/lib/focusTrap"
import { clockTime, dur, parseLength } from "@/lib/format"
import { AiConnect, CHOOSE_AI, NoAi, useAi, useLocal } from "@/settings/AiConnect"
import { CHOICES, choiceOf, fromChoice, saying } from "@/settings/calendarChoice"
import { ConnectedAccounts } from "@/settings/GoogleAccounts"
import { APP_PASSWORDS, GmailAppForm } from "@/settings/GmailAppForm"
import { ConnectGoogle, GmailConnect, GmailSwitch, googleWay, useGoogleAccess } from "@/settings/GoogleConnect"
import { AddFeed, Documents, Upload } from "@/settings/Integrations"
import { Accounts, ACCOUNTS, LibraryNeeded, PRIVACY, inMacApp } from "@/settings/MacAccounts"

export { byAccount, inMacApp } from "@/settings/MacAccounts"
import { Count } from "./onboard/Visuals"
import { forget, keep, resumed } from "./setupKept"
import { Unsaved } from "./unsaved"
import { Choices, HourBar, Other, Source, TimeCard } from "./SetupParts"
import { ALL_EVENING, ALL_WEEKEND, bedOf, freeOf, shift, sleepHours, underBar, VIEW, wakeOf, weekOf } from "./setupWeek"
import { isHere, useOnLinux } from "@/host"
import { clockFace, STOPS } from "./walk/stops"
import type { World } from "./walk/World"

export { shift }
export type Answers = Schemas["SetupInput"]
type Calendar = Schemas["SetupCalendar"]

const vars = (v: Record<string, string | number | undefined>) => v as CSSProperties

export const useSetup = () => useQuery({ queryKey: ["setup"], queryFn: () => query("setup") })

/** Hours typed any way: "6" is 6 hours here (a question about hours), "6.5h", "1h30", "90 min", "an hour and a
 * half"; to the nearest quarter hour. Null when it can't be read. */
export function readHours(text: string): number | null {
  const t = text.trim()
  if (!t) return null
  const minutes = /^\d+(\.\d+)?$/.test(t) ? Number(t) * 60 : parseLength(t)
  return minutes === null ? null : Math.round(minutes / 15) / 4
}

/** Whole days typed: "2", "2 days", "a day", "4 days early" as the box itself says it; null otherwise. */
export function readDays(text: string): number | null {
  const m = /^\s*(\d+|a|one|an)\s*(days?)?\s*(early)?\s*$/i.exec(text)
  return m ? (/^\d+$/.test(m[1]) ? Number(m[1]) : 1) : null
}

/** "6h", "1.5h", "45m". */
export function hoursLabel(v: number): string {
  return v < 1 ? `${Math.round(v * 60)}m` : `${v}h`
}

/** "an hour", "1.5 hours", "45 minutes": an amount as Friday says it. */
export function hoursWords(v: number): string {
  if (v < 1) return `${Math.round(v * 60)} minutes`
  return v === 1 ? "an hour" : `${v} hours`
}

/** A time of day from minutes past midnight: "11pm". */
const clockOf = (t: number) => clockTime(`${String(Math.floor(t / 60) % 24).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`)

const daysEarly = (d: number) => (d === 0 ? "on the day" : d === 1 ? "a day early" : `${d} days early`)

/** The draft with calendars Friday has come to read since setup opened (connected a moment ago, in Bring things in)
 * added, as the server would first set them; the ones already there keep what you chose. */
export function withCalendars(draft: Answers, listed: Calendar[] | null | undefined): Answers {
  const have = new Set((draft.calendars ?? []).map((c) => c.name))
  const fresh = (listed ?? []).filter((c) => !have.has(c.name))
  return fresh.length ? { ...draft, calendars: [...(draft.calendars ?? []), ...fresh] } : draft
}

// In the order the walk goes: hello; a Monday from getting up, through work, focus and a deadline, to the evening and
// bed; Saturday; a morning's brief; the AI and where your things are (the calendars after bringing them in, and only
// when there are some); then Friday builds the week, shows it, and you start.
const STORY = ["hello", "school", "wake", "work", "heavy", "focus", "deadline", "evening", "bed", "weekend", "brief", "ai", "bring", "calendars", "reveal", "start"]

/** The screens for these answers. */
export function storyFor(answers: Answers): string[] {
  return STORY.filter((id) => isHere(id) && (id !== "calendars" || (answers.calendars ?? []).length > 0))
}

/** Your answers as the end shows them, each a way back to where it was asked. */
export function badgesOf(a: Answers): { label: string; value: string; step: string }[] {
  const free = a.evening_free <= 0 ? "none" : a.evening_free >= ALL_EVENING ? `from ${clockTime(a.evening_from)}` : `${hoursLabel(a.evening_free)} from ${clockTime(a.evening_from)}`
  const weekend = a.weekend_free <= 0 ? "none" : a.weekend_free >= ALL_WEEKEND ? "all day" : `${hoursLabel(a.weekend_free)} a day`
  return [
    { label: "Up", value: clockTime(a.wake), step: "wake" },
    { label: "Bed", value: clockTime(a.bedtime), step: "bed" },
    { label: "Work", value: hoursLabel(a.normal_hours), step: "work" },
    { label: "Heavy days", value: `up to ${hoursLabel(a.most_hours)}`, step: "heavy" },
    { label: "Focus", value: hoursLabel(a.focus_hours), step: "focus" },
    { label: "Done", value: daysEarly(a.finish_early_days), step: "deadline" },
    { label: "Evenings free", value: free, step: "evening" },
    { label: "Weekends free", value: weekend, step: "weekend" },
    { label: "Morning brief", value: a.brief ? "yes" : "no", step: "brief" },
    { label: "In school", value: a.school === false ? "no" : "yes", step: "school" },
  ]
}

/** The question an answer changed at the end opens, asked before going back there: a normal day now past the most a
 * heavy one could take (the most went up with it). */
export function followUp(before: Answers, now: Answers): string | null {
  return now.normal_hours > before.most_hours ? "heavy" : null
}

/** Your week in four numbers, for the reveal: sleep a night, work a week, hours kept yours, and done early. */
export function numbersOf(a: Answers): { sleep: number; work: number; free: number; early: number } {
  const span = (s: [number, number] | null) => (s ? (s[1] - s[0]) / 60 : 0)
  return {
    sleep: sleepHours(a).weekday,
    work: weekOf(a, "ready").workHours,
    free: Math.round((span(freeOf(a, 0)) * 5 + span(freeOf(a, 5)) * 2) * 2) / 2,
    early: a.finish_early_days,
  }
}

/** Whether the weekend has times of its own, or goes by the weekday's. */
interface Own {
  wake: boolean
  bed: boolean
}

interface Ctx {
  events: Record<string, number>
  go: (id: string) => void
  chooseAi: () => void // where an AI is chosen: Setup's own step, or Settings for one question alone
  own: Own
  setOwn: (change: Partial<Own>) => void
}

interface Step {
  title: (a: Answers) => string
  note?: (a: Answers) => string
  control?: (a: Answers, set: (change: Partial<Answers>) => void, ctx: Ctx) => ReactNode
  /** The other answers this one bears on, put right once you leave it (never on the way to it: 23 Dec, the audit: a
   * heavy day typed as "10.5h" passed through 1, and the normal day was left at 1 hour). */
  leave?: (a: Answers) => Answers
  go?: string
  wide?: boolean // the answer needs the room
}

const WAKES = ["06:30", "07:00", "07:30", "08:00", "08:30", "09:00"]
const BEDS = ["22:30", "23:00", "23:30", "00:00", "00:30", "01:00"]
const FOCUS_PICKS = [0.75, 1, 1.5, 2, 3, 4]
const FOCUS_NOTES: Record<number, string> = { 0.75: "Short sprints, many breaks", 1: "About a lecture's length", 1.5: "Most of a problem set", 2: "A long sitting", 3: "Deep work, few breaks", 4: "As long as it takes" }
const EARLY_TITLES = ["On the day", "A day early", "2 days early", "3 days early"]
const EARLY_NOTES = ["Done by the deadline itself", "A day spare for surprises", "Room for a bad day", "Done well ahead"]
const EVENINGS = ["17:00", "18:00", "19:00", "20:00"]

/** A time to pick: a row of the usual ones, and the exact one stepped or typed. */
function TimePick({ value, presets, label, glyph, expect, onPick }: { value: string; presets: string[]; label: string; glyph: string; expect: { hours: readonly [string, string] }; onPick: (t: string) => void }) {
  return (
    <div className="st-group">
      <div className="st-chips" role="radiogroup" aria-label={`${label}: the usual times`}>
        {presets.map((t) => (
          <button key={t} type="button" role="radio" aria-checked={value === t} className="st-chip" onClick={() => onPick(t)}>
            {clockTime(t)}
          </button>
        ))}
      </div>
      <TimeCard glyph={<Icon name={glyph} fill size={22} />} hue="var(--ob-gold)" label={label} value={value} expect={expect} onPick={onPick} />
    </div>
  )
}

/** The weekend's time for one thing, getting up or going to bed, on its own (30 Oct: "one click shouldn't
 * encompass both sleep and wake up"): the same as weekdays, or another time, picked like the weekday one. Which of
 * the two is what you chose, not whether the times happen to be equal (23 Dec, the audit: a weekday time stepped
 * through the weekend's took the weekend's along from there). */
function WeekendTime({ label, glyph, other, value, weekday, later, expect, own, onOwn, onPick }: { label: string; glyph: string; other: string; value: string; weekday: string; later: number; expect: { hours: readonly [string, string] }; own: boolean; onOwn: (own: boolean) => void; onPick: (t: string) => void }) {
  const same = !own
  return (
    <div className="wk-weekend">
      <div className="wk-weekend-row">
        <span className="st-label">Weekends</span>
        <span className="st-chips" role="radiogroup" aria-label={label}>
          <button type="button" role="radio" aria-checked={same} className="st-chip" onClick={() => (onOwn(false), onPick(weekday))}>
            Same
          </button>
          <button type="button" role="radio" aria-checked={!same} className="st-chip" onClick={() => same && (onOwn(true), onPick(shift(weekday, later)))}>
            {other}
          </button>
        </span>
      </div>
      {!same && <TimeCard glyph={<Icon name={glyph} fill size={20} />} hue="var(--ob-gold)" label={label} value={value} expect={expect} onPick={onPick} />}
    </div>
  )
}

const STEPS: Record<string, Step> = {
  hello: {
    title: () => "Let's walk through your week.",
    note: () => "A few questions on the way, from getting up to going to bed, and Friday plans your first week around your answers. About two minutes.",
    go: "Start walking",
  },
  wake: {
    title: () => "When do you usually get up?",
    control: (a, set, { own, setOwn }) => (
      <div className="st-group">
        <TimePick value={a.wake} presets={WAKES} label="Up at" glyph="sun-horizon" expect={{ hours: SLEEP_HOURS.up }} onPick={(wake) => set(own.wake ? { wake } : { wake, weekend_wake: wake })} />
        <WeekendTime label="Up at on weekends" glyph="sun-horizon" other="Later" value={a.weekend_wake} weekday={a.wake} later={90} expect={{ hours: SLEEP_HOURS.up }} own={own.wake} onOwn={(wake) => setOwn({ wake })} onPick={(weekend_wake) => set({ weekend_wake })} />
      </div>
    ),
  },
  bed: {
    title: () => "When do you go to bed?",
    note: () => "Friday never plans anything while you sleep.",
    control: (a, set, { own, setOwn }) => (
      <div className="st-group">
        <TimePick value={a.bedtime} presets={BEDS} label="Bed at" glyph="moon-stars" expect={{ hours: SLEEP_HOURS.bed }} onPick={(bedtime) => set(own.bed ? { bedtime } : { bedtime, weekend_bedtime: bedtime })} />
        <WeekendTime label="Bed at on weekends" glyph="moon-stars" other="Later" value={a.weekend_bedtime} weekday={a.bedtime} later={60} expect={{ hours: SLEEP_HOURS.bed }} own={own.bed} onOwn={(bed) => setOwn({ bed })} onPick={(weekend_bedtime) => set({ weekend_bedtime })} />
      </div>
    ),
  },
  work: {
    title: () => "How much work fits in a normal day?",
    note: () => "Friday aims for this, and goes past it only when deadlines need it.",
    leave: (a) => ({ ...a, most_hours: Math.max(a.most_hours, a.normal_hours) }),
    control: (a, set) => (
      <div className="st-group">
        <HourBar label="On a normal day" value={a.normal_hours} min={1} segments={12} say={hoursLabel} onPick={(normal_hours) => set({ normal_hours })} />
        <Other value={a.normal_hours} picked={Number.isInteger(a.normal_hours)} read={readHours} say={hoursLabel} min={1} max={16} example="6.5h or 90 min" ask="Type an amount" label="A normal day, typed" onPick={(normal_hours) => set({ normal_hours })} />
      </div>
    ),
  },
  heavy: {
    title: () => "And when deadlines pile up?",
    note: () => "The most work Friday will put in one day.",
    leave: (a) => ({ ...a, normal_hours: Math.min(a.normal_hours, a.most_hours) }),
    control: (a, set) => (
      <div className="st-group">
        <HourBar label="At most, on a heavy day" value={a.most_hours} min={1} segments={16} base={a.normal_hours} say={hoursLabel} onPick={(most_hours) => set({ most_hours })} />
        <Other value={a.most_hours} picked={Number.isInteger(a.most_hours)} read={readHours} say={hoursLabel} min={1} max={16} example="10.5h" ask="Type an amount" label="At most, typed" onPick={(most_hours) => set({ most_hours })} />
      </div>
    ),
  },
  focus: {
    title: () => "How long can you work in one go?",
    control: (a, set) => (
      <>
        <Choices label="Longest stretch" value={FOCUS_PICKS.includes(a.focus_hours) ? a.focus_hours : null} onPick={(focus_hours) => set({ focus_hours })} choices={FOCUS_PICKS.map((v) => ({ value: v, title: hoursWords(v).replace(/^an/, "An"), note: FOCUS_NOTES[v] }))} />
        <Other value={a.focus_hours} picked={FOCUS_PICKS.includes(a.focus_hours)} read={readHours} say={hoursLabel} min={0.5} max={12} example="2.5h or 100 min" ask="Another length" label="Longest stretch, typed" onPick={(focus_hours) => set({ focus_hours })} />
      </>
    ),
  },
  deadline: {
    title: () => `An essay's due Friday at ${clockTime("17:00")}. When do you want it done?`,
    note: () => "Exam prep always goes in the days just before the exam.",
    control: (a, set) => (
      <>
        <Choices label="Finish work" value={[0, 1, 2, 3].includes(a.finish_early_days) ? a.finish_early_days : null} onPick={(finish_early_days) => set({ finish_early_days })} choices={[0, 1, 2, 3].map((d) => ({ value: d, title: EARLY_TITLES[d], note: EARLY_NOTES[d] }))} />
        <Other value={a.finish_early_days} picked={[0, 1, 2, 3].includes(a.finish_early_days)} read={readDays} say={(d) => `${d} day${d === 1 ? "" : "s"} early`} min={0} max={14} example="5 days" ask="Further ahead" label="Days early, typed" onPick={(finish_early_days) => set({ finish_early_days })} />
      </>
    ),
  },
  evening: {
    title: () => "How much of each evening stays yours?",
    note: () => "Time Friday keeps clear of work when it can. A deadline can still need it.",
    control: (a, set) => (
      <div className="st-group">
        <HourBar label="Of each weekday evening" value={a.evening_free} min={0} segments={ALL_EVENING} names={{ 0: "None", [ALL_EVENING]: "All of it" }} hue="var(--ob-free)" say={hoursLabel} onPick={(evening_free) => set({ evening_free })} />
        {a.evening_free > 0 && (
          <div className="st-chips" role="radiogroup" aria-label="Evenings start at">
            <span className="st-label">From</span>
            {EVENINGS.map((t) => (
              <button key={t} type="button" role="radio" aria-checked={a.evening_from === t} className="st-chip" onClick={() => set({ evening_from: t })}>
                {clockTime(t)}
              </button>
            ))}
          </div>
        )}
      </div>
    ),
  },
  weekend: {
    title: () => "And of each weekend day?",
    control: (a, set) => <HourBar label="Of each weekend day" value={a.weekend_free} min={0} segments={ALL_WEEKEND} names={{ 0: "None", [ALL_WEEKEND]: "All of it" }} hue="var(--ob-free)" say={hoursLabel} onPick={(weekend_free) => set({ weekend_free })} />,
  },
  // C97: Friday is for more than students; out of school, its kinds are Tasks, Work tasks and errands, never schoolwork.
  school: {
    title: () => "Are you in school?",
    note: () => "So Friday knows which kinds of work to expect. Change it any time in Settings → Tags/Kinds.",
    control: (a, set) => (
      <Choices
        one
        label="In school"
        value={a.school === false ? "no" : "yes"}
        onPick={(v) => set({ school: v === "yes" })}
        choices={[
          { value: "yes", title: "Yes, I'm a student", note: "Classes, assignments, readings and exam prep." },
          { value: "no", title: "No", note: "Tasks, work and errands; nothing about school." },
        ]}
      />
    ),
  },
  brief: {
    title: () => "Want a morning brief?",
    note: () => "The first time you open Friday each day, one short page before your plan, like this. Change it any time in Settings.",
    control: (a, set) => (
      <div className="st-group">
        <BriefExample on={a.brief} />
        <Choices
          one
          label="Morning brief"
          value={a.brief ? "on" : "off"}
          onPick={(v) => set({ brief: v === "on" })}
          choices={[
            { value: "on", title: "Yes, every morning", note: "What matters today and when you'll do it, then your plan." },
            { value: "off", title: "No thanks", note: "Straight to your plan." },
          ]}
        />
      </div>
    ),
  },
  ai: {
    title: () => "Which AI should Friday read with?",
    note: () => "It reads syllabi and mail and understands what you type. Friday plans without one, so you can skip this.",
    control: () => <AiConnect compact />,
    wide: true,
  },
  bring: {
    title: () => "Where are your classes and deadlines now?",
    note: () => "Each happens right away and is optional; they're all in Settings → Integrations too.",
    control: (_a, _set, ctx) => <BringIn chooseAi={ctx.chooseAi} />,
    wide: true,
  },
  calendars: {
    title: () => "What should Friday do with each calendar?",
    note: () => "Plan around its events, just show them, or hide it.",
    control: (a, set, ctx) => (
      <div className="st-group">
        {(a.calendars ?? []).map((c, i) => (
          <CalendarCard key={c.name} c={c} events={ctx.events[c.name] ?? 0} i={i} onChange={(change) => set({ calendars: (a.calendars ?? []).map((x) => (x.name === c.name ? { ...x, ...change } : x)) })} />
        ))}
      </div>
    ),
    wide: true,
  },
  reveal: { title: () => "Here's your week.", note: () => "Press an answer to change it.", go: "Continue" },
  start: { title: () => "Ready when you are.", note: () => "Your week is planned. Change anything here later in Settings.", go: "Start planning" },
}

/** Where and when a step is, as the box's top line says it: "Monday · 7:30 AM · Your room". */
export function whereOf(id: string, a: Answers): string | null {
  const stop = STOPS[id]
  if (!stop) return null
  return [stop.day, clockFace(stop.at(a)), id === "hello" ? null : stop.title].filter(Boolean).join(" · ")
}

/** Whether two sets of answers say the same. */
const sameAnswers = (a: Answers, b: Answers) => (Object.keys({ ...a, ...b }) as (keyof Answers)[]).every((k) => JSON.stringify(a[k]) === JSON.stringify(b[k]))

const still = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches

/** The town, drawn when its code has loaded; null until then, or for good where WebGL can't draw it. */
function useWorld(canvas: RefObject<HTMLCanvasElement | null>, stage: RefObject<HTMLDivElement | null>) {
  const [world, setWorld] = useState<World | null>(null)
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let gone = false
    let made: World | null = null
    let watch: ResizeObserver | null = null
    import("./walk/World")
      .then(({ World }) => {
        if (gone || !canvas.current || !stage.current) return
        made = new World(canvas.current, { still: still(), onReady: () => !gone && setReady(true) })
        const box = stage.current
        const fit = () => {
          const { width, height } = box.getBoundingClientRect()
          made?.resize(width, height)
          // beside the box on a wide screen; above it on a narrow one
          if (width > 820) made?.setShift(Math.min(0.24, 260 / width), 0)
          else made?.setShift(0, 0.22)
        }
        fit()
        watch = new ResizeObserver(fit)
        watch.observe(box)
        setWorld(made)
      })
      .catch(() => {}) // no WebGL: the box alone, on its plain backdrop
    return () => {
      gone = true
      watch?.disconnect()
      made?.dispose()
    }
  }, [canvas, stage])
  return { world, ready }
}

/** `only`: one question, to change that answer alone (8 Nov: "users' only way to change calendar settings is to redo
 * the setup"), saved with Save; the others keep theirs. */
export function SetupDialog({ onClose, only = null }: { onClose: () => void; only?: string | null }) {
  const at = useRef(only ?? "hello")
  // Read again every few seconds while things are brought in: a calendar connected then is asked about next.
  const setup = useQuery({ queryKey: ["setup"], queryFn: () => query("setup"), refetchInterval: () => (at.current === "bring" ? 3000 : false) }).data
  const save = useCommand("setup_save", { label: (o) => o.result.message ?? "Saved" })
  const [draft, setDraft] = useState<Answers | null>(null)
  // While building it (`pnpm dev` only), ?step=focus opens at that screen.
  const jump = import.meta.env.DEV ? new URLSearchParams(location.search).get("step") : null
  // where you are, by step: a step that comes or goes before it (calendars, once one's connected) doesn't move you
  const [pos, setPos] = useState({ id: only ?? "hello", n: 0 })
  const [back, setBack] = useState(false)
  const [saving, setSaving] = useState(false)
  const [own, setOwn] = useState<Own>({ wake: false, bed: false })
  // an answer pressed at the end (24 Dec): what the answers were, and the questions asked since; then straight back
  const [visit, setVisit] = useState<{ before: Answers; asked: string[] } | null>(null)
  const [leaving, setLeaving] = useState(false) // closing, with answers changed: whether to save them
  const opened = useRef<Answers | null>(null) // the answers it opened with
  const canvas = useRef<HTMLCanvasElement>(null)
  const stage = useRef<HTMLDivElement>(null)
  const go = useRef<HTMLButtonElement>(null)
  const { world, ready } = useWorld(canvas, stage)
  useEffect(() => {
    if (!setup) return
    const listed = setup.answers.calendars as Calendar[]
    if (opened.current) {
      opened.current = withCalendars(opened.current, listed)
      return setDraft((d) => d && withCalendars(d, listed))
    }
    const now = setup.answers as unknown as Answers
    opened.current = now
    const kept = only || setup.done ? null : resumed(now)
    const answers = kept?.answers ?? now
    setDraft(answers)
    setOwn({ wake: answers.weekend_wake !== answers.wake, bed: answers.weekend_bedtime !== answers.bedtime })
    const n = kept ? storyFor(answers).indexOf(kept.id) : -1
    if (kept && n > 0) setPos({ id: kept.id, n })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [setup])
  useEffect(() => {
    if (jump && draft) setPos({ id: jump, n: Math.max(0, storyFor(draft).indexOf(jump)) })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [!!draft])
  const ids = draft ? storyFor(draft) : STORY
  const n = ids.includes(pos.id) ? ids.indexOf(pos.id) : Math.min(pos.n, ids.length - 1)
  const id = ids[n]
  at.current = id
  const step = STEPS[id]
  const done = !!setup?.done
  const first = !!setup && !done && !only
  useEffect(() => {
    if (first && draft && !saving) keep({ id: visit ? "reveal" : id, answers: draft })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [first, id, draft, visit])
  // the walk goes where the question is, and shows the answers as they change
  useEffect(() => {
    if (world && draft) world.go(id, draft, back)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [world, id, !!draft])
  useEffect(() => {
    if (world && draft) world.update(draft)
  }, [world, draft])
  // the last step's buttons went with its card: the keys carry on from the next one's
  useEffect(() => {
    const now = document.activeElement
    if (!now || now === document.body || !now.isConnected) go.current?.focus({ preventScroll: true })
  }, [id, !!draft, leaving])
  // the AI you chose shows on the post office's screen; something being read, they take a letter from a box
  const ai = useAi()
  const llmKnown = !!useInbox().data?.llm
  const local = useLocal(ai.provider === "local").data
  const docs = useQuery({ queryKey: ["documents"], queryFn: () => query("documents"), refetchInterval: (q) => (at.current === "bring" || q.state.data?.some((d) => d.status === "reading" && !d.error) ? 3000 : false) }).data
  const reading = !!docs?.some((d) => d.status === "reading" && !d.error) // one with an error waits for an AI
  // all that's been brought in, so one more (an upload, a calendar link, the Mac's calendars, a Google account) is a
  // letter in the walk's mailbox
  const sources = useInbox().data?.sources ?? []
  const mac = useQuery({ queryKey: ["mac_calendars"], queryFn: () => query("mac_calendars"), refetchInterval: () => (at.current === "bring" ? 3000 : false) }).data ?? []
  const accounts = useGoogleAccess()?.accounts ?? []
  const brought = (docs?.length ?? 0) + sources.length + mac.filter((c) => c.on).length + accounts.length
  useEffect(() => {
    const download = local?.download
    const coming = download?.status === "downloading" ? download : null
    // while one downloads, the picture shows that one, not the model or the AI Friday reads with until it's here
    const now = coming
      ? { provider: "local", name: ai.name, ready: false, model: coming.name, progress: coming.total ? coming.completed / coming.total : 0 }
      : { provider: ai.provider, name: ai.name, ready: ai.ready, model: ai.model, progress: null }
    world?.setExtra({ ai: llmKnown ? now : null, reading, brought })
  }, [world, llmKnown, ai.provider, ai.name, ai.ready, ai.model, local, reading, brought])
  const client = useQueryClient()
  const navigate = useNavigate()
  const settled = (a: Answers) => step.leave?.(a) ?? a
  // What the step's own boxes hold that isn't saved (dialogs/unsaved.ts), and that said, once it kept you here
  const held = useRef(new Map<string, string>())
  const [stay, setStay] = useState<string | null>(null)
  const tell = useCallback((box: string, words: string | null) => {
    if (words) held.current.set(box, words)
    else held.current.delete(box)
    setStay(null)
  }, [])
  const stays = () => {
    const [words] = held.current.values()
    setStay(words ?? null)
    return !!words
  }
  const finish = async (answers: Answers) => {
    if (stays()) return
    setSaving(true)
    const out = await save(settled(answers))
    setSaving(false)
    if (!out) return
    if (!only) forget()
    // done, before it closes: the shell opens setup again while it reads "not done" (setup comes back if anything
    // takes its place), and the setup it holds is read again only after
    client.setQueryData<Schemas["SetupOut"]>(["setup"], (was) => was && { ...was, done: true })
    onClose()
  }
  const to = (next: number) => {
    if (stays()) return
    const i = Math.max(0, Math.min(ids.length - 1, next))
    setBack(i < n)
    setPos({ id: ids[i], n: i })
    if (draft) setDraft(settled(draft))
  }
  /** From the last page to an answer's question, and back there: that question's gold button, Back and Return alike (24
   * Dec, the user's answer: it walked on from there through every question after it). */
  const change = (s: string) => {
    if (draft) setVisit({ before: draft, asked: [s] })
    to(ids.indexOf(s))
  }
  const home = () => {
    if (!visit || !draft || stays()) return
    const more = followUp(visit.before, settled(draft))
    const ask = more && !visit.asked.includes(more) ? more : null
    setVisit(ask ? { ...visit, asked: [...visit.asked, ask] } : null)
    to(ids.indexOf(ask ?? "reveal"))
  }
  /** Close, or Escape: a Setup gone through again asks about what you changed first (23 Dec, the audit: it was all
   * dropped without a word); the first time's Skip saves it, and one question has its own Cancel. */
  const leave = () => {
    if (stays()) return
    if (only || !draft || !opened.current || sameAnswers(draft, opened.current)) return onClose()
    setLeaving(true)
  }
  const next = () => (visit ? home() : only && draft ? finish(draft) : id === "start" && draft ? finish(draft) : to(n + 1))
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      // Setup covers the page, so Tab stays in it
      if (stage.current && !inAnotherDialog(stage.current)) keepTabInside(e, stage.current)
      if (e.key === "Escape" && leaving) return setLeaving(false)
      // Escape in a box clears or leaves the box, not the whole setup
      if (e.key === "Escape" && done && !target?.closest("input, textarea, select, [contenteditable]")) return leave()
      if (e.key !== "Enter" || e.shiftKey || e.metaKey || e.ctrlKey || e.altKey || saving) return
      if (target?.closest("input, textarea, select, button, a, [contenteditable]")) return // they answer Return themselves
      e.preventDefault()
      if (leaving && draft) finish(draft)
      else next()
    }
    window.addEventListener("keydown", key)
    return () => window.removeEventListener("keydown", key)
  })
  const set = (change: Partial<Answers>) => draft && setDraft({ ...draft, ...change })
  const chooseAi = () => {
    if (!only) return to(ids.indexOf("ai"))
    if (!stays()) (onClose(), navigate(CHOOSE_AI))
  }
  const ctx: Ctx = { events: setup?.events ?? {}, go: change, chooseAi, own, setOwn: (change) => setOwn((o) => ({ ...o, ...change })) }
  const title = leaving ? "Save what you changed?" : id === "hello" && done ? "Fit Friday to your week again." : step.title(draft ?? ({} as Answers))
  const note = leaving ? undefined : id === "hello" && done ? "Your answers are filled in: change what's different." : draft ? step.note?.(draft) : undefined
  return (
    <div ref={stage} className="wk-stage" role="dialog" aria-modal="true" aria-labelledby="wk-title" data-screen={id} data-ready={ready || undefined}>
      <canvas ref={canvas} className="wk-world" aria-hidden />
      <header className="wk-top">
        <span className="wk-brand">Friday</span>
        {!only && (
          <ol className="wk-stops" aria-label={`Step ${n + 1} of ${ids.length}`}>
            {ids.map((s, i) => (
              <li key={s} data-done={i < n || undefined} data-here={i === n || undefined} />
            ))}
          </ol>
        )}
        <button type="button" className="wk-skip" onClick={() => (done ? leave() : setup && finish(draft ?? (setup.answers as unknown as Answers)))} disabled={saving || !setup || leaving}>
          {done ? "Close" : "Skip"}
        </button>
      </header>
      {draft && setup && (
        <aside key={leaving ? "leaving" : id} className="wk-card" data-back={back || undefined} data-wide={(!leaving && step.wide) || undefined}>
          {!leaving && whereOf(id, draft) && <div className="wk-where">{whereOf(id, draft)}</div>}
          <h1 id="wk-title" className="wk-title" data-big={(!leaving && (id === "hello" || id === "start")) || undefined}>
            <Typed text={title} />
          </h1>
          {note && <p className="wk-note">{note}</p>}
          {!leaving && step.control && (
            <Unsaved.Provider value={tell}>
              <div className="wk-control" onInput={() => setStay(null)}>
                {step.control(draft, set, ctx)}
              </div>
            </Unsaved.Provider>
          )}
          {stay && <p className="st-problem" role="alert">{stay}</p>}
          {!leaving && id === "reveal" && <Reveal a={draft} go={ctx.go} />}
          {leaving ? (
            <footer className="wk-foot">
              <button type="button" className="wk-back" onClick={() => setLeaving(false)} disabled={saving}>
                Back
              </button>
              <button type="button" className="wk-skip-all" onClick={onClose} disabled={saving}>
                Don't save
              </button>
              <button ref={go} type="button" className="wk-go" onClick={() => finish(draft)} disabled={saving}>
                Save
                <i aria-hidden />
              </button>
            </footer>
          ) : only ? (
            <footer className="wk-foot">
              <button type="button" className="wk-back" onClick={onClose} disabled={saving}>
                Cancel
              </button>
              <button ref={go} type="button" className="wk-go" onClick={() => finish(draft)} disabled={saving}>
                Save
                <i aria-hidden />
              </button>
            </footer>
          ) : (
            <footer className="wk-foot">
              {n > 0 && (
                <button type="button" className="wk-back" onClick={() => (visit ? home() : to(n - 1))} disabled={saving}>
                  Back
                </button>
              )}
              {id === "hello" && !done && (
                <button type="button" className="wk-skip-all" onClick={() => finish(setup.answers as unknown as Answers)} disabled={saving}>
                  Skip: keep Friday's guesses
                </button>
              )}
              <button ref={go} type="button" className="wk-go" onClick={next} disabled={saving}>
                {visit ? "Back to your week" : (step.go ?? "Next stop")}
                <i aria-hidden />
              </button>
            </footer>
          )}
        </aside>
      )}
    </div>
  )
}

/** The question typed out a letter at a time, as a game's text box does; all at once with reduced motion. */
function Typed({ text }: { text: string }) {
  const [shown, setShown] = useState(still() ? text.length : 0)
  useEffect(() => {
    if (still()) return setShown(text.length)
    setShown(0)
    let i = 0
    const timer = setInterval(() => {
      i += 1
      setShown(i)
      if (i >= text.length) clearInterval(timer)
    }, 24)
    return () => clearInterval(timer)
  }, [text])
  return (
    <>
      <span aria-hidden>{text.slice(0, shown)}</span>
      <span className="sr-only" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>
        {text}
      </span>
      {shown >= text.length && <span className="wk-caret" aria-hidden />}
    </>
  )
}

/** Your week in numbers, counted up, and what your answers make of a day; your answers below, each a way back. */
function Reveal({ a, go }: { a: Answers; go: (step: string) => void }) {
  const k = numbersOf(a)
  const tiles: [ReactNode, string, string][] = [
    [<Count key="w" to={k.work} suffix="h" />, "of work a week, each with a time", "var(--ob-work)"],
    [<Count key="f" to={k.free} suffix="h" />, "kept yours, evenings and weekends", "var(--ob-free)"],
    [<Count key="s" to={k.sleep} suffix="h" say={(h) => dur(h * 60)} />, "of sleep a night, never planned over", "var(--ob-class)"],
    [k.early ? <Count key="e" to={k.early} suffix={k.early === 1 ? " day" : " days"} /> : "0", "spare before every deadline", "var(--ob-gold)"],
  ]
  return (
    <div className="ob-reveal">
      <div className="ob-tiles">
        {tiles.map(([big, line, tint], i) => (
          <div key={line} className="ob-tile st-rise" style={vars({ "--i": i, "--tint": tint })}>
            <b>{big}</b>
            <span>{line}</span>
          </div>
        ))}
      </div>
      <YourDays a={a} />
      <div className="ob-answers">
        {badgesOf(a).map((b) => (
          <button key={b.label} type="button" onClick={() => go(b.step)} title="Change it">
            {b.label} <b>{b.value}</b>
          </button>
        ))}
      </div>
    </div>
  )
}

/** What your answers make of a day, a weekday's and a weekend's (31 Oct: "the boxes don't mean anything", of the
 * week drawn here before, made-up classes and work in unlabeled colors): from 6 AM to 2 AM, each stretch named. */
function YourDays({ a }: { a: Answers }) {
  const pct = (t: number) => ((Math.min(Math.max(t, VIEW.from), VIEW.to) - VIEW.from) / (VIEW.to - VIEW.from)) * 100
  return (
    <div className="ob-days">
      {(["Weekdays", "Weekends"] as const).map((label, row) => {
        const day = row === 0 ? 0 : 5
        const wake = wakeOf(a, day)
        const bed = bedOf(a, day)
        const free = freeOf(a, day)
        const workFrom = Math.min(wake + 60, bed)
        const upTo = free ? Math.min(workFrom, Math.max(wake, free[0])) : workFrom // a day all yours is yours from getting up
        const workTo = Math.max(workFrom, free ? Math.min(free[0], bed - 60) : bed - 60)
        const parts: { from: number; to: number; kind: string; name: string }[] = [
          { from: VIEW.from, to: wake, kind: "sleep", name: "Asleep" },
          { from: wake, to: upTo, kind: "up", name: a.brief ? "Brief" : "Up" },
          { from: workFrom, to: workTo, kind: "work", name: row === 0 ? `Work, up to ${hoursLabel(a.normal_hours)}` : "Work if needed" },
          { from: workTo, to: free ? free[0] : bed, kind: "wind", name: "Evening" },
          ...(free ? [{ from: free[0], to: free[1], kind: "free", name: "Yours" }] : []),
          ...(free && free[1] < bed ? [{ from: free[1], to: bed, kind: "wind", name: "Evening" }] : []),
          { from: bed, to: VIEW.to, kind: "sleep", name: "Asleep" },
        ].filter((p) => pct(p.to) - pct(p.from) > 0.5)
        return (
          <div key={label} className="ob-day">
            <span className="ob-day-name">{label}</span>
            <div className="ob-day-bar">
              {parts.map((p, i) => {
                const width = pct(p.to) - pct(p.from)
                return (
                  <i key={i} data-kind={p.kind} title={`${p.name}, ${clockOf(p.from)} to ${clockOf(p.to)}`} style={{ left: `${pct(p.from)}%`, width: `${width}%` }}>
                    {width >= 13 ? p.name : ""}
                  </i>
                )
              })}
            </div>
            <span className="ob-day-times">
              <span style={underBar(pct(wake))}>Up {clockOf(wake)}</span>
              <span style={underBar(pct(bed))}>Bed {clockOf(bed)}</span>
            </span>
          </div>
        )
      })}
      <div className="ob-day-key" aria-hidden>
        {[["sleep", "Asleep"], ["up", a.brief ? "Brief" : "Up"], ["work", "Work"], ["free", "Yours"], ["wind", "Evening"]].map(([kind, name]) => (
          <span key={kind}>
            <i data-kind={kind} />
            {name}
          </span>
        ))}
      </div>
    </div>
  )
}

/** What a morning brief looks like (30 Oct: "its unclear what the daily brief is"): a made-up Tuesday, in the same
 * three parts the real one has. Faded when you say no. */
function BriefExample({ on }: { on: boolean }) {
  return (
    <div className="wk-brief" data-off={!on || undefined} aria-label="An example morning brief">
      <span className="wk-brief-day">Tuesday</span>
      <b className="wk-brief-hello">Good morning</b>
      <span className="wk-brief-head">What matters today</span>
      <span className="wk-brief-row">
        <i style={{ background: "var(--wk-work)" }} />
        Problem set 6 <em>10:30–12:00</em>
      </span>
      <span className="wk-brief-row">
        <i style={{ background: "var(--wk-work)" }} />
        Essay draft <em>1:00–2:30</em>
      </span>
      <span className="wk-brief-head">Fixed today</span>
      <span className="wk-brief-row">
        <i style={{ background: "var(--wk-class)" }} />
        Chem lecture <em>9:00</em>
      </span>
      <span className="wk-brief-head">Heads up</span>
      <span className="wk-brief-row">
        <i style={{ background: "var(--wk-gold)" }} />
        Lab report: start by Thursday
      </span>
    </div>
  )
}

/** Bringing things in, simplest first (29 Oct: "i also don't love the more technical aspects of the setup - eg the
 * google calendar implementation. also is there a way not to use the api"). In the Mac app every calendar on the Mac
 * comes in, so Google is added to the Mac, as your own Friday reads your Gmail calendar; elsewhere a calendar's
 * private link does it. Google's own connection, a key file from Google Cloud, is only for Gmail, under More. Each is
 * done the moment you do it, not with the answers. */
function BringIn({ chooseAi }: { chooseAi: () => void }) {
  const mac = useQuery({ queryKey: ["mac_calendars"], queryFn: () => query("mac_calendars"), refetchInterval: 3000 }).data ?? []
  const feeds = (useInbox().data?.sources ?? []).filter((s) => s.kind === "ics")
  const access = useGoogleAccess()
  const accounts = access?.accounts ?? []
  // Only your own Friday carries Google's client; a download's Google comes in through the Mac and its Gmail with an
  // app password (C77, 9 Nov: everyone else who pressed Google's own Connect was told "Access blocked").
  const way = googleWay(!!access?.client_file)
  const direct = way.direct
  const [more, setMore] = useState(accounts.length > 0)
  const onMac = inMacApp() || mac.length > 0
  // Friday for Linux: the desktop's own calendars first, where it has them (Linux/calendars.py), then Google's own
  // sign-in in a build that carries Google's client (H253), then a private link
  const linux = useOnLinux()
  return (
    <div className="st-group">
      {!onMac && linux && direct ? (
        <Source icon="google-logo" hue="var(--px-class)" title="Google Calendar" note="Sign in with Google: Friday reads the calendars you choose, and the events you make in Friday go on them too. Google warns that it hasn't verified Friday: choose Advanced, then Go to Friday." i={0}>
          <ConnectedAccounts accounts={accounts} />
          <ConnectGoogle why={accounts.length ? "Google's page asks which account." : undefined} done="Choose the calendars it reads in Settings → Integrations." />
        </Source>
      ) : linux && onMac ? (
        <Source icon="calendar-dots" hue="var(--px-class)" title="The calendars on this computer" note="Friday reads every calendar your desktop has: Google, Microsoft, Nextcloud, your school's. To bring in Google, add your Google account to this computer." i={0}>
          <Accounts calendars={mac} />
          <span className="st-source-note">In Settings → Online Accounts choose Google, sign in, and keep Calendar on. Its calendars appear here within a minute.</span>
        </Source>
      ) : onMac ? (
        <Source icon="calendar-dots" hue="var(--px-class)" title="The calendars on this Mac" note="Friday reads every calendar the Mac's Calendar has: iCloud, Google, Outlook, your school's. To bring in Google, add your Google account to the Mac." i={0}>
          {mac.length > 0 && <Accounts calendars={mac} />}
          <span className="st-chips">
            <a className="st-chip st-chip-link" href={ACCOUNTS}>
              <Icon name="plus" size={14} /> Add an account to this Mac…
            </a>
          </span>
          <span className="st-source-note">In System Settings choose Google, sign in, and keep Calendars on. Its calendars appear here within a few seconds.</span>
          {mac.length === 0 && (
            <span className="st-source-note">
              Nothing here yet? Friday needs your permission to see them: <a className="st-link" href={PRIVACY}>Privacy & Security → Calendars</a>.
            </span>
          )}
        </Source>
      ) : (
        <Source icon="google-logo" hue="var(--px-class)" title="Google Calendar" note="Paste your calendar's private link: in Google Calendar's settings, choose your calendar, then copy “Secret address in iCal format”. Friday reads it; it can't change it." i={0}>
          <a className="st-link" href="https://calendar.google.com/calendar/r/settings" target="_blank" rel="noreferrer">
            Open Google Calendar's settings
          </a>
          <AddFeed trusted />
          <LibraryNeeded className="st-source-note" />
        </Source>
      )}
      <Source icon="link-simple" hue="var(--px-free)" title="A calendar link" note="From Canvas, your school or Outlook: paste its address, and new dates go to your Inbox." i={1}>
        <AddFeed />
        {feeds.length > 0 && <span className="st-source-note">Added: {feeds.map((f) => f.name).join(", ")}</span>}
      </Source>
      <Source icon="file-pdf" hue="var(--px-work)" title="Syllabus" note="A PDF or a course page becomes classes, readings, assignments and exam prep, in your Inbox." i={2}>
        <span>
          <Upload />
        </span>
        <NoAi onChoose={chooseAi}>No AI is chosen, so it waits unread.</NoAi>
        <Documents compact />
      </Source>
      {!direct && (
        // Gmail in the list, its form right here (C81, 9 Nov: a user found only Google Calendar to connect)
        <Source icon="envelope-simple" hue="var(--px-gold)" title="Gmail" note="Friday suggests due dates and events from your mail (it never sends or deletes). Any Gmail works, with an app password: not your usual password, a 16-letter one Google makes for Friday." i={3}>
          <span className="st-chips">
            <a className="st-chip st-chip-link" href={APP_PASSWORDS} target="_blank" rel="noreferrer">
              <Icon name="key" size={14} /> Make an app password…
            </a>
          </span>
          <span className="st-source-note">Name it Friday (Google asks for 2-Step Verification first, if it isn't on), then paste it here with your address.</span>
          <GmailAppForm />
          <NoAi onChoose={chooseAi}>No AI is chosen, so mail waits unread.</NoAi>
        </Source>
      )}
      {direct && (
        <button type="button" className="st-link st-rise" style={{ ["--i" as string]: 3 }} onClick={() => setMore(!more)} aria-expanded={more}>
          {more ? "Fewer options" : way.setupMore}
        </button>
      )}
      {more && direct && (
        <Source icon="envelope-simple" hue="var(--px-gold)" title="Gmail, and Google's own connection" note={`Friday can suggest due dates and events from your mail (it never sends or deletes). Any Gmail can be read with an app password, in Settings → Integrations → Gmail. Google's own connection, below, lets in only the accounts its Google Cloud project lists; it also reads Google Calendar${linux ? "" : " without the Mac"}.`} i={0}>
          <ConnectedAccounts accounts={accounts} />
          <ConnectGoogle why={accounts.length ? "Google's page asks which account." : undefined} done="Choose the calendars it reads in Settings → Integrations." />
          <GmailSwitch />
          <GmailConnect />
        </Source>
      )}
    </div>
  )
}

function CalendarCard({ c, events, onChange, i }: { c: Calendar; events: number; onChange: (change: Partial<Calendar>) => void; i: number }) {
  return (
    <div className="st-calendar st-rise" style={{ ["--i" as string]: i }}>
      <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
        <span className="st-source-title" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={c.name}>
          {c.name}
        </span>
        <span className="st-source-note">
          {events ? `${events} event${events === 1 ? "" : "s"} in the next two weeks` : "Nothing in the next two weeks"} · {saying(c.shown !== false, c.busy !== false)}
        </span>
      </span>
      <span className="st-chips" role="radiogroup" aria-label={`${c.name} on your calendar`}>
        {CHOICES.map((o) => (
          <button key={o.value} type="button" role="radio" aria-checked={choiceOf(c.shown !== false, c.busy !== false) === o.value} className="st-chip" onClick={() => onChange(fromChoice(o.value))}>
            {o.label}
          </button>
        ))}
      </span>
    </div>
  )
}
