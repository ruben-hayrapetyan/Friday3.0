// The parts of a reading you can correct under the rule box: what, when, which days, how many hours.

import { Icon, Seg } from "@/components/fr/controls"
import { TimeInput } from "@/components/fr/TimeInput"

const DAY_OPTS: { value: string; label: string; days: string[] | null }[] = [
  { value: "every", label: "Every day", days: null },
  { value: "weekdays", label: "Weekdays", days: ["mon", "tue", "wed", "thu", "fri"] },
  { value: "weekends", label: "Weekends", days: ["sat", "sun"] },
]

export interface Reading {
  kind: string
  subject: string
  rel: string | null
  at: string | null
  until: string | null
  days: string[] | null
  amount: number | null
}

/** What's in a box, letter for letter, and whether it says something the rule can have. */
export type TypedIn = Record<string, { as: string; fits: boolean }>

/** The parts of a reading you can correct: what, when and which days. */
export function Fields(props: { reading: Reading; overrides: Record<string, unknown>; typedIn: TypedIn; onSet: (changes: Record<string, unknown>) => void; onType: (part: string, as: string, value: string | number | null) => void; onReset: () => void }) {
  const { reading, overrides, typedIn, onSet, onType, onReset } = props
  const pin = (k: string) => k in overrides && <Icon name="push-pin" size={12} style={{ color: "var(--color-accent-300)" }} />
  // a rule about whole days keeps something off them, so "every day" would keep it off none (23 Dec, the audit)
  const dayOpts = reading.kind === "days" ? DAY_OPTS.filter((o) => o.days) : DAY_OPTS
  const dayValue = DAY_OPTS.find((o) => JSON.stringify(o.days) === JSON.stringify(reading.days))?.value ?? null
  const rels = reading.kind === "window" ? ["before", "after", "between", { value: "not_between", label: "not between" }] : []
  if (reading.kind === "exam_focus")
    return (
      <div className="fr-row" style={{ display: "grid", gridTemplateColumns: "84px minmax(0,1fr)", gap: "8px 12px", alignItems: "center", paddingTop: 8 }}>
        <span className="fr-kicker">Days before</span>
        <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <DaysBefore typed={typedIn.amount?.as ?? String(reading.amount ?? 3)} onType={(as, n) => onType("amount", as, n)} />
          {pin("amount")}
        </span>
      </div>
    )
  return (
    <div className="fr-row" style={{ display: "grid", gridTemplateColumns: "56px minmax(0,1fr)", gap: "8px 12px", alignItems: "center", paddingTop: 8 }}>
      {/* time kept free is free of all work, whatever is typed here (24 Dec, the audit: its words stayed the same) */}
      {reading.kind !== "free" && (
        <>
          <span className="fr-kicker">What</span>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <input className="input" value={typedIn.subject?.as ?? reading.subject} onChange={(e) => onType("subject", e.target.value, e.target.value.trim().toLowerCase() || null)} aria-label="What" style={{ width: 180, padding: "4px 8px", fontSize: 12, minHeight: 0 }} />
            {pin("subject")}
            {typedIn.subject?.fits === false && <span className="fr-kicker" style={{ color: "var(--fr-warn)" }}>say what the rule is about</span>}
          </div>
        </>
      )}
      {rels.length > 0 && (
        <>
          <span className="fr-kicker">When</span>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            {/* between starts with an end two hours on (23 Dec, the audit: "between 9pm and None"), and a cleared time is
                put back: a rule about a time always has one */}
            <Seg options={rels} value={reading.rel} onPick={(rel) => onSet({ rel, ...(/between/.test(rel) && !reading.until && reading.at ? { until: laterBy(reading.at, 120) } : {}) })} onBg />
            <TimeInput step={900} value={reading.at ?? ""} onChange={(at) => at && onSet({ at })} label="At" style={{ width: 110, padding: "4px 8px", fontSize: 12, minHeight: 0 }} />
            {(reading.rel === "between" || reading.rel === "not_between") && (
              <TimeInput step={900} value={reading.until ?? ""} onChange={(until) => until && onSet({ until })} label="Until" expect={{ after: reading.at ?? undefined }} style={{ width: 110, padding: "4px 8px", fontSize: 12, minHeight: 0 }} />
            )}
            {pin("at")}
          </div>
        </>
      )}
      {reading.kind === "cap" && (
        <>
          <span className="fr-kicker">Hours</span>
          <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <input type="number" min={1} max={16} step={0.5} className="input" aria-label="Hours" value={typedIn.amount?.as ?? String(reading.amount ?? 6)} onChange={(e) => onType("amount", e.target.value, inRange(e.target.value, 1, 16))} style={{ width: 90, padding: "4px 8px", fontSize: 12, minHeight: 0 }} />
            {typedIn.amount?.fits === false && <span className="fr-kicker" style={{ color: "var(--fr-warn)" }}>hours: from 1 to 16</span>}
          </span>
        </>
      )}
      {!["cap", "early", "after", "spread", "cluster"].includes(reading.kind) && (
        <>
          <span className="fr-kicker">Days</span>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Seg options={dayOpts} value={dayValue} onPick={(v) => onSet({ days: DAY_OPTS.find((o) => o.value === v)?.days ?? null })} onBg />
            {pin("days")}
            {(Object.keys(overrides).length > 0 || Object.keys(typedIn).length > 0) && (
              <button className="fr-link" style={{ fontSize: 12 }} onClick={onReset}>
                Use Friday’s reading
              </button>
            )}
          </div>
        </>
      )}
    </div>
  )
}

/** A number typed into a box, when it's one the rule can have. */
const inRange = (typed: string, low: number, high: number): number | null => (typed.trim() && Number(typed) >= low && Number(typed) <= high ? Number(typed) : null)

/** "21:00" and 120 → "23:00", round midnight. */
function laterBy(at: string, minutes: number): string {
  const m = (Number(at.slice(0, 2)) * 60 + Number(at.slice(3, 5)) + minutes) % 1440
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`
}

/** Exam focus's days, 0 to 14 (0: the exam's own day, until it starts; 19 Nov): what you type shows as typed, and
 * counts once it's a whole number in range. */
function DaysBefore({ typed, onType }: { typed: string; onType: (as: string, n: number | null) => void }) {
  const whole = (t: string) => (Number.isInteger(Number(t)) ? inRange(t, 0, 14) : null)
  const n = whole(typed)
  return (
    <>
      <input type="number" min={0} max={14} step={1} className="input" aria-label="Days before" value={typed} onChange={(e) => onType(e.target.value, whole(e.target.value))} style={{ width: 90, padding: "4px 8px", fontSize: 12, minHeight: 0 }} />
      <span className="fr-kicker" style={{ color: n === null ? "var(--fr-warn)" : undefined }}>{n === null ? "days: from 0 (its own day) to 14" : n === 0 ? "its own day, until it starts" : n === 1 ? "day" : "days"}</span>
    </>
  )
}
