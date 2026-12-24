// Settings → Advanced → Diagnose: what went wrong lately, in words, with the detail a bug report needs (3 Dec, a
// tester's screenshot: "Friday couldn't read Apple Reminders (FieldError) ... the details are in Settings → Advanced →
// Diagnose", and there was nothing there; the words date from 8 Nov). The user's choice: "What went wrong, in words",
// newest first, each detail behind a click, and one button copying them all with the last day's timeline for a report.

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { errorWords, query, type Schemas } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { Unread } from "@/components/fr/Unread"
import { useToast } from "@/components/Toasts"
import { when } from "@/lib/format"
import { useShell } from "@/shell/ShellContext"
import { useOnce } from "./Held"

type Problem = Schemas["Problem"]
const DAYS = 14

/** A plain text report: what went wrong, then everything Friday did in the last day, for a bug report. */
export function reportText(problems: Problem[], timeline: { at: string; kind: string; summary: string }[]): string {
  const wrong = problems.map((p) => `${p.at}  ${p.where}: ${p.what}${p.detail ? `\n${p.detail.replace(/^/gm, "    ")}` : ""}`)
  const happened = timeline.map((h) => `${h.at}  ${h.kind}  ${h.summary}`)
  return [
    "What went wrong (the last two weeks)",
    ...(wrong.length ? wrong : ["Nothing."]),
    "",
    "What Friday did (the last day)",
    ...(happened.length ? happened : ["Nothing."]),
  ].join("\n")
}

/** Each problem's own key, twins counted, so the one you opened stays it when a newer one comes above (23 Dec, the audit:
 * kept by its place in the list, it turned into the one before). Counted from the oldest: that's where none are added. */
export function problemKeys(problems: Pick<Problem, "at" | "where" | "what">[]): string[] {
  const seen = new Map<string, number>()
  return [...problems]
    .reverse()
    .map((p) => {
      const key = `${p.at}|${p.where}|${p.what}`
      const n = (seen.get(key) ?? 0) + 1
      seen.set(key, n)
      return `${key}|${n}`
    })
    .reverse()
}

export function Diagnose() {
  const { today } = useShell()
  const toast = useToast()
  const read = useQuery({ queryKey: ["problems"], queryFn: () => query("problems", { days: DAYS }) })
  const problems = read.data
  const [open, setOpen] = useState<string | null>(null)
  const keys = problemKeys(problems ?? [])
  const [byHand, setByHand] = useState<string | null>(null) // the report, when it couldn't be copied for you
  const [busy, once] = useOnce()
  // 23 Dec, the audit: when it couldn't, the button did nothing and said nothing. What went wrong is asked now, with the
  // rest (24 Dec, the audit: copied before the list was in, or when it couldn't be read, the report said "Nothing.").
  const copy = () =>
    once(async () => {
      let report: string
      try {
        report = reportText(...(await Promise.all([query("problems", { days: DAYS }), query("diagnose", { hours: 24 })])))
      } catch (error) {
        return toast({ message: errorWords(error), tone: "error" })
      }
      try {
        await navigator.clipboard.writeText(report)
        setByHand(null)
        toast({ message: "Copied: paste it into your report" })
      } catch {
        setByHand(report)
      }
    })
  return (
    <div id="diagnose" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <span className="fr-kicker">What went wrong in the last two weeks, newest first. Click one for the detail a bug report needs.</span>
      {read.isError && !problems && <Unread of="what went wrong" error={read.error} />}
      {problems && problems.length === 0 && <span style={{ fontSize: 13 }}>Nothing has gone wrong in the last two weeks.</span>}
      <div role="list" aria-label="What went wrong" style={{ display: "flex", flexDirection: "column" }}>
        {(problems ?? []).map((p, i) => (
          <div key={keys[i]} role="listitem" className="fr-row" style={{ padding: "6px 0" }}>
            <button
              className="fr-plain fr-hover"
              aria-expanded={open === keys[i]}
              onClick={() => setOpen(open === keys[i] ? null : keys[i])}
              style={{ display: "grid", gridTemplateColumns: "minmax(96px, auto) minmax(0, 1fr) auto", gap: 10, width: "100%", textAlign: "left", alignItems: "baseline", padding: "4px 6px", borderRadius: 4 }}
            >
              <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)", whiteSpace: "nowrap" }}>{when(p.at, today)}</span>
              <span style={{ fontSize: 13, minWidth: 0 }}>
                <b style={{ fontWeight: 600 }}>{p.where}</b>: {p.what}
              </span>
              <Icon name={open === keys[i] ? "caret-up" : "caret-down"} />
            </button>
            {open === keys[i] && (
              <pre style={{ margin: "6px 6px 0", padding: 10, fontSize: 11.5, whiteSpace: "pre-wrap", wordBreak: "break-word", background: "var(--color-surface)", borderRadius: 6 }}>
                {p.detail || "No more detail than that."}
              </pre>
            )}
          </div>
        ))}
      </div>
      <span>
        <button className="btn btn-secondary" onClick={copy} disabled={busy}>
          <Icon name="copy" /> Copy for a bug report
        </button>
      </span>
      {byHand !== null && (
        <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span className="fr-kicker">Friday couldn't copy it here: copy it from this box.</span>
          <textarea
            readOnly
            value={byHand}
            aria-label="The report"
            spellCheck={false}
            autoFocus
            onFocus={(e) => e.currentTarget.select()}
            style={{ width: "100%", height: 180, fontFamily: "var(--fr-mono, ui-monospace, monospace)", fontSize: 11, lineHeight: 1.4, padding: 8, borderRadius: "var(--radius-md)", background: "var(--color-bg)", color: "var(--color-text)", border: "1px solid color-mix(in srgb, var(--color-text) 12%, transparent)", resize: "vertical" }}
          />
        </label>
      )}
    </div>
  )
}
