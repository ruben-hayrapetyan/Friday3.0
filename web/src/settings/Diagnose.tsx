// Settings → Advanced → Diagnose: what went wrong lately, in words, with the detail a bug report needs (3 Dec, a
// tester's screenshot: "Friday couldn't read Apple Reminders (FieldError) ... the details are in Settings → Advanced →
// Diagnose", and there was nothing there; the words date from 8 Nov). The user's choice: "What went wrong, in words",
// newest first, each detail behind a click, and one button copying them all with the last day's timeline for a report.

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { query, type Schemas } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { when } from "@/lib/format"
import { useShell } from "@/shell/ShellContext"

type Problem = Schemas["Problem"]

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

export function Diagnose() {
  const { today } = useShell()
  const toast = useToast()
  const problems = useQuery({ queryKey: ["problems"], queryFn: () => query("problems", { days: 14 }) }).data
  const [open, setOpen] = useState<number | null>(null)
  const copy = async () => {
    const timeline = await query("diagnose", { hours: 24 })
    await navigator.clipboard.writeText(reportText(problems ?? [], timeline))
    toast({ message: "Copied: paste it into your report" })
  }
  return (
    <div id="diagnose" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <span className="fr-kicker">What went wrong in the last two weeks, newest first. Click one for the detail a bug report needs.</span>
      {problems && problems.length === 0 && <span style={{ fontSize: 13 }}>Nothing has gone wrong in the last two weeks.</span>}
      <div role="list" aria-label="What went wrong" style={{ display: "flex", flexDirection: "column" }}>
        {(problems ?? []).map((p, i) => (
          <div key={`${p.at}${i}`} role="listitem" className="fr-row" style={{ padding: "6px 0" }}>
            <button
              className="fr-plain fr-hover"
              aria-expanded={open === i}
              onClick={() => setOpen(open === i ? null : i)}
              style={{ display: "grid", gridTemplateColumns: "minmax(96px, auto) minmax(0, 1fr) auto", gap: 10, width: "100%", textAlign: "left", alignItems: "baseline", padding: "4px 6px", borderRadius: 4 }}
            >
              <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)", whiteSpace: "nowrap" }}>{when(p.at, today)}</span>
              <span style={{ fontSize: 13, minWidth: 0 }}>
                <b style={{ fontWeight: 600 }}>{p.where}</b>: {p.what}
              </span>
              <Icon name={open === i ? "caret-up" : "caret-down"} />
            </button>
            {open === i && (
              <pre style={{ margin: "6px 6px 0", padding: 10, fontSize: 11.5, whiteSpace: "pre-wrap", wordBreak: "break-word", background: "var(--color-surface)", borderRadius: 6 }}>
                {p.detail || "No more detail than that."}
              </pre>
            )}
          </div>
        ))}
      </div>
      <span>
        <button className="btn btn-secondary" onClick={copy}>
          <Icon name="copy" /> Copy for a bug report
        </button>
      </span>
    </div>
  )
}
