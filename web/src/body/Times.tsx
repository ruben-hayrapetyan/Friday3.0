// What a meal's and a night's editors share (27 Oct: editing one was a click on small text that turned into bare time
// boxes and unlabeled icons): a labeled time with a way to clear it, and the card it sits in, opened under the row
// you clicked, with Save, a way to delete and Cancel in words.

import type { ReactNode } from "react"
import { Icon } from "@/components/fr/controls"
import { TimeInput } from "@/components/fr/TimeInput"
import type { Expect } from "@/lib/ampm"
import { dur } from "@/lib/format"

export function TimeField({ label, value, onChange, onClear, expect }: { label: string; value: string; onChange: (v: string) => void; onClear?: () => void; expect?: Expect }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11, color: "var(--color-neutral-400)" }}>
      {label}
      <span style={{ display: "flex", alignItems: "center", gap: 2 }}>
        <TimeInput label={label} value={value} onChange={onChange} expect={expect} style={{ width: 118, padding: "4px 8px", minHeight: 0, fontSize: 13 }} />
        {onClear && value && (
          <button type="button" className="btn btn-icon btn-ghost" onClick={onClear} aria-label={`Clear ${label.toLowerCase()}`} title="Clear" style={{ width: 22, height: 22 }}>
            <Icon name="x" size={11} />
          </button>
        )}
      </span>
    </label>
  )
}

export function EditCard(props: { title: string; said?: ReactNode; children: ReactNode; saveLabel: string; canSave: boolean; busy: boolean; onSave: () => void; onCancel: () => void; extra?: ReactNode }) {
  const { title, said, children, saveLabel, canSave, busy, onSave, onCancel, extra } = props
  return (
    <div
      className="fr-well"
      role="group"
      aria-label={title}
      // Enter in a time saves; on a button it's that button's (audit, 12 Nov: Enter on Cancel or Delete saved too)
      onKeyDown={(e) => (e.key === "Escape" ? onCancel() : e.key === "Enter" && !(e.target instanceof HTMLButtonElement) && canSave && !busy && onSave())}
      style={{ display: "flex", flexDirection: "column", gap: 10, padding: "12px 14px", margin: "4px 0 8px" }}
    >
      <div style={{ display: "flex", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
        <span style={{ fontWeight: 600 }}>{title}</span>
        {said && <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>{said}</span>}
      </div>
      <div style={{ display: "flex", alignItems: "flex-end", gap: 14, flexWrap: "wrap" }}>{children}</div>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <button className="btn btn-primary fr-press" disabled={!canSave || busy} onClick={onSave} style={{ fontSize: 12 }}>
          {busy ? <span className="fr-spinner" /> : <Icon name="check" />}
          {saveLabel}
        </button>
        <button className="btn btn-ghost" disabled={busy} onClick={onCancel} style={{ fontSize: 12 }}>
          Cancel
        </button>
        <span style={{ flex: 1 }} />
        {extra}
      </div>
    </div>
  )
}

const LONGEST_MIN = 4 * 60 // a meal or a nap, as Friday takes one (commands/eating.py, commands/sleeping.py)

/** Whether a meal or a nap this long can be saved. */
export const saveable = (minutes: number | null): boolean => minutes === null || (minutes > 0 && minutes <= LONGEST_MIN)

/** How long a meal or a nap was, or why it can't be saved as typed (24 Dec, the audit: Save was grey over "4h 30m" or
 * "23h 30m", with no word why). */
export function lengthSaid(minutes: number | null, what: "a meal" | "a nap"): string | undefined {
  if (minutes === null) return undefined
  if (minutes === 0) return "The end must come after the start"
  if (minutes > 12 * 60) return "The end comes before the start"
  return minutes > LONGEST_MIN ? `${dur(minutes)}: ${what} is at most 4 hours` : dur(minutes)
}

/** Minutes from one "HH:MM" to the next, over midnight when it ends earlier. */
export function minutesBetween(from: string, to: string): number | null {
  if (!from || !to) return null
  const m = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
  return (m(to) - m(from) + 1440) % 1440
}
