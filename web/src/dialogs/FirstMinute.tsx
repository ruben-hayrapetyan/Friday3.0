// The first minute (change 1, drawn 25 Dec): one box, a line for each thing, in place of Setup's fifteen screens where
// Friday runs in a page. What each line reads as stands beside it as you type (plate_line, commands/plate.py), with a
// question where only you can tell; then all of it is added with your hours, in one change you can undo. Colors, your AI
// and the rest wait in Settings.
import "./firstMinute.css"
import { useQueries, useQueryClient } from "@tanstack/react-query"
import { useDeferredValue, useEffect, useRef, useState } from "react"
import { useLocation } from "react-router"
import { query, type Schemas } from "@/api/client"
import { H, Menu } from "@/components/fr/controls"
import { TimeInput } from "@/components/fr/TimeInput"
import { FROM_THE_BUILD } from "@/api/wire"
import { useStatus } from "@/hooks/queries"
import { useToast } from "@/components/Toasts"
import { Join } from "@/devices/Join"
import { useCommand } from "@/hooks/useCommand"
import { keepTabInside } from "@/lib/focusTrap"
import { SLEEP_HOURS } from "@/lib/ampm"
import { useShell } from "@/shell/ShellContext"
import { type Day, DayAsked, saidOf } from "./PlateLine"
import { ForMac, HomeScreenFirst, safariHere } from "./SafariFirst"
import { useSetup } from "./Setup"

type Line = Schemas["PlateLineOut"]
const GROUPS: { kind: Line["kind"]; name: string }[] = [
  { kind: "every", name: "Every week" },
  { kind: "once", name: "On a day" },
  { kind: "plan", name: "To plan" },
]
/** What you've written, on this device until it's added: closing the page part way keeps it. */
type Written = { text: string; days: Record<string, Day> }
const KEY = "friday-plate"
function written(): Written {
  try {
    return { text: "", days: {}, ...(JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Written>) }
  } catch {
    return { text: "", days: {} }
  }
}
function keep(what: Written): Written {
  try {
    localStorage.setItem(KEY, JSON.stringify(what))
  } catch {
    // no storage here: it's asked again next time
  }
  return what
}
function forget(): void {
  try {
    localStorage.removeItem(KEY)
  } catch {
    // none here
  }
}

const EXAMPLE = "Statistics MWF 10-10:50\nHistory essay 3h due Friday\nDentist Tuesday 2"
const MOST = [2, 3, 4, 5, 6, 7, 8, 10, 12].map((h) => ({ value: String(h), label: `${h} hours a day` }))
const COUNTED = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]

export function FirstMinute({ onClose }: { onClose: () => void }) {
  const { today } = useShell()
  const client = useQueryClient()
  const setup = useSetup().data
  const loading = useStatus().dataUpdatedAt === FROM_THE_BUILD
  const [{ text, days }, setWritten] = useState(written)
  const write = (change: Partial<Written>) => setWritten((was) => keep({ ...was, ...change }))
  const [up, setUp] = useState<string | null>(null)
  const [bed, setBed] = useState<string | null>(null)
  const [most, setMost] = useState("6")
  const toast = useToast()
  const plan = useCommand("plate_save", { label: (o) => o.result.message ?? "Added" })
  const skipIt = useCommand("setup_save", { quiet: true })
  const [saving, setSaving] = useState(false)
  const scanned = (useLocation().state as { words?: string } | null)?.words
  const [joining, setJoining] = useState(!!scanned) // this device joins your others instead
  const [safari, setSafari] = useState(() => (text ? null : safariHere())) // with something written, you've gone on already
  const stage = useRef<HTMLElement>(null)

  // Each line is asked about once: typing on asks only about the line you're changing.
  const typed = useDeferredValue(text)
  const lines = typed.split("\n").map((l) => l.trim()).filter(Boolean)
  const read = useQueries({
    queries: lines.map((line) => ({
      queryKey: ["plate_line", line, days[line] ?? null],
      queryFn: () => query("plate_line", { text: line, day: days[line] }),
      enabled: !loading, // else every letter typed meanwhile is a line to read
      staleTime: Infinity,
      retry: false,
    })),
  })
  const known = read.flatMap((r, i) => (r.data ? [{ ...r.data, line: lines[i], key: `${i} ${lines[i]}` }] : []))
  const open = known.filter((l) => l.doubt).length
  const waiting = typed !== text || read.some((r) => r.isPending)

  const answers = setup?.answers as Schemas["SetupInput"] | undefined
  const hours = { wake: up ?? answers?.wake ?? "", bedtime: bed ?? answers?.bedtime ?? "", most }

  // the shell opens this again while setup reads "not done", so that's said before it closes
  const done = () => (forget(), client.setQueryData<Schemas["SetupOut"]>(["setup"], (was) => was && { ...was, done: true }), onClose())
  const save = async (run: () => Promise<unknown>) => {
    setSaving(true)
    if (await run()) done()
    else setSaving(false)
  }
  const planIt = () => save(() => plan({ lines: lines.map((line) => ({ text: line, day: days[line] })), hours: { ...hours, most: Number(hours.most) } }))
  const skip = () => answers && save(() => skipIt(answers))

  useEffect(() => {
    const key = (e: KeyboardEvent) => stage.current && keepTabInside(e, stage.current) // it covers the page
    window.addEventListener("keydown", key)
    return () => window.removeEventListener("keydown", key)
  }, [])

  if (safari === "phone")
    return (
      <section ref={stage} className="fm" role="dialog" aria-modal="true" aria-labelledby="fm-title">
        <HomeScreenFirst joining={!!scanned} onGoOn={() => setSafari(null)} />
      </section>
    )
  if (joining)
    return (
      <section ref={stage} className="fm" role="dialog" aria-modal="true" aria-label="Join your other device">
        <div className="fm-in fm-join">
          <Join start={scanned} onJoined={() => (toast({ message: "You're in step: this device has the whole week now" }), done())} />
          <button type="button" className="btn btn-ghost" onClick={() => setJoining(false)}>
            Back
          </button>
        </div>
      </section>
    )
  return (
    <section ref={stage} className="fm" role="dialog" aria-modal="true" aria-labelledby="fm-title">
      <div className="fm-in">
        {safari === "mac" && <ForMac onGoOn={() => setSafari(null)} />}
        <div className="fm-sides">
          <div className="fm-write">
            <H size={26} id="fm-title">
              What's on your plate?
            </H>
            <textarea className="input fm-box" autoFocus spellCheck={false} aria-labelledby="fm-title" placeholder={EXAMPLE} value={text} onChange={(e) => write({ text: e.target.value })} />
            <span className="fr-kicker fm-loading">{loading ? "Friday is loading: type away" : ""}</span>
          </div>
          <div className="fm-got" aria-live="polite">
            {GROUPS.map(({ kind, name }) => {
              const of = known.filter((l) => l.kind === kind)
              return of.length ? (
                <section key={kind} aria-label={name}>
                  <span className="fr-kicker">{name}</span>
                  {of.map((l) => (
                    <div key={l.key}>
                      <div className="fm-line" data-kind={kind}>
                        <i />
                        <span>{l.title}</span>
                        <span className="fm-said">{l.doubt ? "" : saidOf(l, today)}</span>
                      </div>
                      {l.doubt && <DayAsked doubt={l.doubt} onPick={(day) => write({ days: { ...days, [l.line]: day } })} />}
                    </div>
                  ))}
                </section>
              ) : null
            })}
            {!known.length && <span className="fm-said">Classes, homework, appointments: one on each line.</span>}
          </div>
        </div>
        <div className="fm-hours">
          <label>
            Up at
            <TimeInput value={hours.wake} onChange={setUp} expect={{ hours: SLEEP_HOURS.up }} label="Up at" />
          </label>
          <label>
            In bed by
            <TimeInput value={hours.bedtime} onChange={setBed} expect={{ hours: SLEEP_HOURS.bed }} label="In bed by" />
          </label>
          <span>
            Work at most
            <Menu label="Work at most" options={MOST} value={hours.most} onPick={setMost} />
          </span>
          <button type="button" className="btn btn-ghost" onClick={() => setJoining(true)}>
            Already use Friday on another device?
          </button>
          <span className="fm-go">
            <button type="button" className="btn btn-ghost" onClick={skip} disabled={saving || !answers}>
              Skip
            </button>
            <button type="button" className="btn btn-primary" onClick={planIt} disabled={saving || waiting || !!open || !lines.length || !answers}>
              {open ? `${COUNTED[open] ?? open} question${open === 1 ? "" : "s"} first` : "Plan my week"}
            </button>
          </span>
        </div>
      </div>
    </section>
  )
}
