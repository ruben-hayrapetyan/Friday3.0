// What only you can decide (27 Oct: "remove notifications and put that under review… decisions but in the inbox with
// a notification symbol and a way to let the user know to actually go check it"): late work, locks that make work
// late, and what Friday learned against a rule of yours, first among the Inbox's messages (29 Oct). Nothing waits on
// an answer: the plan keeps your locks meanwhile. What waits in the Inbox, all of it, is counted on the Inbox in the
// sidebar, as a tray in the calendar's title row and in the window's title; the Mac's Dock icon counts these.

import { useEffect } from "react"
import { useNavigate } from "react-router"
import type { Schemas } from "@/api/client"
import { useCommand } from "@/hooks/useCommand"
import { lateBy, when } from "@/lib/format"
import { useShell } from "@/shell/ShellContext"
import { Actions, After, Pane } from "./Pane"
import { useInboxCount } from "./queries"
import { BREAK_ICON } from "@/breaks/words"

export { useDecisions } from "./queries"

type Decision = Schemas["Decision"]
type Done = (sent?: Promise<unknown>) => void

/** The count on a warm dot: what waits for you. */
export function DecisionCount({ n, style }: { n: number; style?: React.CSSProperties }) {
  return (
    <span className="tnum" aria-hidden style={{ minWidth: 16, height: 16, padding: "0 4px", borderRadius: 8, background: "var(--fr-warn)", color: "var(--fr-ink)", fontSize: 11, fontWeight: 600, lineHeight: "16px", textAlign: "center", ...style }}>
      {n}
    </span>
  )
}

/** The window's title says it too, "(2) Friday", so it shows in the tab and the Dock's window list. */
export function useDecisionsTitle() {
  const n = useInboxCount()
  useEffect(() => {
    const base = document.title.replace(/^\(\d+\) /, "")
    document.title = n ? `(${n}) ${base}` : base
  }, [n])
}

const KICKER: Record<string, string> = { late: "Will be late", lock: "A lock makes work late", learned: "What Friday learned, against a rule of yours", break: "A break, from your calendar", length: "A length, when it matters" }
const ICON: Record<string, string> = { late: "clock-countdown", lock: "lock-simple", learned: "scales", break: BREAK_ICON, length: "hourglass-medium" }

/** A decision opened: what it is, and its answers; `onDone` the moment you answer. */
export function DecisionPane({ decision, onDone }: { decision: Decision; onDone: Done }) {
  return (
    <Pane icon={ICON[decision.kind] ?? "hand-pointing"} kicker={`To decide · ${KICKER[decision.kind] ?? "Only you can say"}`} title={decision.title} warn>
      {decision.kind === "lock" ? <Lock decision={decision} onDone={onDone} /> : decision.kind === "learned" ? <Learned decision={decision} onDone={onDone} /> : decision.kind === "break" ? <Break decision={decision} onDone={onDone} /> : decision.kind === "length" ? <Length decision={decision} onDone={onDone} /> : <Late decision={decision} onDone={onDone} />}
    </Pane>
  )
}

function Lock({ decision, onDone }: { decision: Decision; onDone: Done }) {
  const keep = useCommand("lock_keep", { label: (o) => o.result.message ?? "Kept" })
  const unlock = useCommand("resolve", { label: () => "Unlocked; it can move now" })
  const pin = decision.pin_id as number
  return (
    <>
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{decision.detail}</span>
      <Actions>
        <button className="btn btn-primary" onClick={() => onDone(unlock({ unlock_pin_ids: [pin] }))}>
          Let it move
        </button>
        <button className="btn btn-secondary" onClick={() => onDone(keep({ pin_ids: [pin] }))}>
          Keep it
        </button>
      </Actions>
    </>
  )
}

/** A break Friday saw coming (breaks/): take it as it is, look at it first, or say it isn't one. */
function Break({ decision, onDone }: { decision: Decision; onDone: Done }) {
  const { setBreakEdit } = useShell()
  const answer = useCommand("break_suggestion", { label: (o) => o.result.message ?? "Done" })
  return (
    <>
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{decision.detail}</span>
      <Actions>
        <button className="btn btn-primary" onClick={() => onDone(answer({ key: decision.key, take: true }))}>
          Make it a break
        </button>
        <button className="btn btn-secondary" onClick={() => setBreakEdit({ start: decision.start ?? undefined, end: decision.end ?? undefined, name: decision.name ?? undefined })}>
          Change it first
        </button>
        <button className="btn btn-ghost" onClick={() => onDone(answer({ key: decision.key, take: false }))}>
          Not a break
        </button>
      </Actions>
    </>
  )
}

type Waiting = NonNullable<Schemas["LateItem"]["waiting"]>[number]
/** What waits for it as a project's steps or waits you set, and the long-term work Short term before long term holds. */
const steps = (i: { waiting?: Waiting[] }) => (i.waiting ?? []).filter((w) => w.why !== "short_term")
const longTerm = (i: { waiting?: Waiting[] }) => (i.waiting ?? []).filter((w) => w.why === "short_term")

// The waits it can take off: a project's order and those you set. Not the parts of a set or a repeat's times kept apart,
// whose order isn't yours to change here (23 Dec, the audit: the button only gave an error).
const YOURS = new Set<string | undefined>(["step", "yours", undefined])

/** "Step 3", "Step 3 and Step 4", "Step 3, Step 4 and 2 more". */
const listed = (names: string[]) => (names.length <= 2 ? names.join(" and ") : `${names[0]}, ${names[1]} and ${names.length - 2} more`)

function Late({ decision, onDone }: { decision: Decision; onDone: Done }) {
  const { today, setDialog } = useShell()
  const navigate = useNavigate()
  const leave = useCommand("late_accept", { label: (o) => o.result.message ?? "Left late" })
  const goOn = useCommand("go_on_without", { label: (o) => o.result.message ?? "They go on without it" })
  const drop = useCommand("drop", { label: () => "Dropped" })
  const items = decision.items ?? []
  return (
    <>
      <div style={{ display: "flex", flexDirection: "column" }}>
        {items.map((i) => (
          <div key={i.item_id} style={{ display: "flex", flexDirection: "column" }}>
            <button className="fr-plain fr-hover fr-row" onClick={() => navigate(`/todo?item=${i.item_id}`)} style={{ display: "flex", flexWrap: "wrap", gap: "2px 10px", alignItems: "baseline", textAlign: "left", padding: "8px 2px" }}>
              {/* its due under it where they don't fit side by side (25 Dec: in a narrow window "gym" was under its due) */}
              <span style={{ flex: "1 1 auto", minWidth: 0, fontWeight: 500 }}>{i.title}</span>
              <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
                {i.due ? `due ${when(i.due, today)}, ` : ""}{i.planned === false ? "not planned" : `about ${lateBy(i.hours)} late`}
              </span>
            </button>
            {/* steps waiting for it while it has no room (19 Nov: "keep them waiting, both ask in inbox and also say
                why"): named, with letting them go on without it, or dropping it */}
            {steps(i).length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: "0 2px 8px" }}>
                <span style={{ fontSize: 13, color: "var(--color-neutral-300)", textWrap: "pretty" }}>
                  {listed(steps(i).map((w) => w.title))} {steps(i).length === 1 ? "waits" : "wait"} for it: it has no room before its due, so {steps(i).length === 1 ? "it isn't" : "they aren't"} planned.
                </span>
                <span style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  {steps(i).some((w) => YOURS.has(w.why)) && (
                    <button className="btn btn-secondary" onClick={() => goOn({ id: i.item_id })} style={{ fontSize: 12 }}>
                      Let {steps(i).length === 1 ? "it" : "them"} go on without it
                    </button>
                  )}
                  <button className="btn btn-ghost" onClick={() => drop({ id: i.item_id })} style={{ fontSize: 12 }}>
                    Drop {i.title}
                  </button>
                </span>
              </div>
            )}
            {/* long-term work your "Short term before long term" holds back: not its steps, so said as what it is, with
                where that's set (4 Dec, the user: "those are long term things with no due date. why do they have
                anything to do with a project", "this is very poorly worded") */}
            {longTerm(i).length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: "0 2px 8px" }}>
                <span style={{ fontSize: 13, color: "var(--color-neutral-300)", textWrap: "pretty" }}>
                  Your long-term work ({listed(longTerm(i).map((w) => w.title))}) waits until this week’s short-term work is done, as “Short term before long term” says. This one has no room before its due, so {longTerm(i).length === 1 ? "it isn’t" : "they aren’t"} planned until then.
                </span>
                <span style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button className="btn btn-secondary" onClick={() => navigate("/settings/tags")} style={{ fontSize: 12 }}>
                    Change it in Settings
                  </button>
                  <button className="btn btn-ghost" onClick={() => drop({ id: i.item_id })} style={{ fontSize: 12 }}>
                    Drop {i.title}
                  </button>
                </span>
              </div>
            )}
          </div>
        ))}
      </div>
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{decision.detail}</span>
      <Actions>
        <button className="btn btn-primary" onClick={() => setDialog("triage")}>
          See options
        </button>
        <button className="btn btn-secondary" onClick={() => onDone(leave({ item_ids: items.map((i) => i.item_id) }))}>
          Leave it late
        </button>
      </Actions>
    </>
  )
}

/** Where a question comes from, as an email's header lines show what it answers (23 Nov: "include evidence (like in
 * emails) of the two rules that conflict and when"): each line a label and what it says. */
function Evidence({ lines }: { lines: { label: string; text: string }[] }) {
  if (!lines.length) return null
  return (
    <dl data-evidence style={{ display: "grid", gridTemplateColumns: "max-content minmax(0,1fr)", gap: "4px 12px", margin: 0, padding: "10px 12px", borderRadius: "var(--radius-md)", background: "var(--color-bg)", fontSize: 13 }}>
      {lines.map((l) => (
        <div key={l.label} style={{ display: "contents" }}>
          <dt style={{ color: "var(--color-neutral-400)" }}>{l.label}</dt>
          <dd style={{ margin: 0, color: "var(--color-neutral-200)", textWrap: "pretty", overflowWrap: "anywhere" }}>{l.text}</dd>
        </div>
      ))}
    </dl>
  )
}

/** How long a to-do is, asked once when the range Friday gave decides whether something is late (24 Dec, change 7): a
 * length pressed is yours; "Not sure" keeps the most likely one. */
function Length({ decision, onDone }: { decision: Decision; onDone: Done }) {
  const resolve = useCommand("conflict_resolve", { label: (o) => o.result.message ?? "Done" })
  return (
    <>
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{decision.detail}</span>
      <Actions>
        {(decision.options ?? []).map((o) => (
          <button key={o.id} className={`btn ${o.id === "unsure" ? "btn-ghost" : "btn-secondary"}`} onClick={() => onDone(resolve({ key: decision.key, option: o.id }))}>
            {o.label}
          </button>
        ))}
      </Actions>
      <After>Leave it and Friday plans the most likely length.</After>
    </>
  )
}

/** What Friday learned against a rule of yours (29 Oct: "make sure that there is guards against any of friday's
 * learned behaviors and the rules contradicting (and whether the rules need to be updated or the behaviors)"): which
 * side Friday would change, and each answer with what it does. */
function Learned({ decision, onDone }: { decision: Decision; onDone: Done }) {
  const resolve = useCommand("conflict_resolve", { label: (o) => o.result.message ?? "Done" })
  const options = decision.options ?? []
  return (
    <>
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{decision.detail}</span>
      <Evidence lines={decision.evidence ?? []} />
      <span style={{ fontSize: 13, color: "var(--color-neutral-400)" }}>{decision.update === "rule" ? "Friday would update the rule." : "Friday would keep your rule and change what it learned."}</span>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {options.map((o) => (
          <span key={o.id} style={{ fontSize: 13, color: "var(--color-neutral-400)", textWrap: "pretty" }}>
            <b style={{ fontWeight: 500, color: "var(--color-neutral-200)" }}>{o.label}:</b> {o.detail}
          </span>
        ))}
      </div>
      <Actions>
        {options.map((o) => (
          <button key={o.id} className={`btn ${o.recommended ? "btn-primary" : "btn-secondary"}`} onClick={() => onDone(resolve({ key: decision.key.replace(/^learned:/, ""), option: o.id }))}>
            {o.label}
          </button>
        ))}
      </Actions>
      <After>Nothing waits on your answer: the plan goes on meanwhile.</After>
    </>
  )
}
