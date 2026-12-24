// The card atop Repeating (v22): repeating events found in your calendars (Google's, the Mac's, a link's), each to come
// in as one repeat with a tag and a kind you pick. "Not now" hides the card on this device until another repeating
// event turns up.

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { query, type Schemas } from "@/api/client"
import { Box, Icon, Menu } from "@/components/fr/controls"
import { useAreas, useSettings } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { usePresets } from "@/todo/AddBox"
import { useOnce } from "./Held"

type Found = Schemas["RepeatFound"]
interface Pick {
  on: boolean
  area: string
  kind: string
}

const HIDDEN = "friday.repeats.notNow"

export const useCalendarRepeats = () => useQuery({ queryKey: ["calendar_repeats"], queryFn: () => query("calendar_repeats") })

function hiddenSet(): string {
  try {
    return localStorage.getItem(HIDDEN) ?? ""
  } catch {
    return "" // storage blocked: the card shows every time
  }
}

export function RepeatImport() {
  const found = useCalendarRepeats().data ?? []
  const [picks, setPicks] = useState<Record<string, Pick>>({})
  const [hidden, setHidden] = useState(hiddenSet)
  const run = useCommand("repeats_import", { label: (o) => o.result.message ?? "Imported" })
  const [busy, once] = useOnce() // pressed twice, the second found nothing waiting and said so (23 Dec, the audit)
  const key = found.map((f) => f.batch).join(",")
  // whole while each was here when you said so (24 Dec, the audit: it was back once one of them was dealt with elsewhere)
  const kept = new Set(hidden.split(","))
  if (found.every((f) => kept.has(f.batch))) return null
  const pickOf = (f: Found): Pick => picks[f.batch] ?? { on: true, area: f.tag ?? "", kind: f.kind }
  const chosen = found.filter((f) => pickOf(f).on)
  const notNow = () => {
    try {
      localStorage.setItem(HIDDEN, key)
    } catch {
      // storage blocked: hidden until the page reloads
    }
    setHidden(key)
  }
  // the tag shown is the one it gets; "" is No tag, picked over one, which null let Friday tag again (23 Dec, the audit)
  const importChosen = () =>
    once(() => run({ repeats: chosen.map((f) => ({ batch: f.batch, area: pickOf(f).area || (f.tag ? "" : null), kind: pickOf(f).kind === f.kind ? null : pickOf(f).kind })) }))
  return (
    <div className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 4, padding: "16px 18px", marginBottom: 24, borderRadius: "var(--radius-lg)" }}>
      <div style={{ display: "flex", gap: 12, alignItems: "center", paddingBottom: 8 }}>
        <Icon name="calendar-dots" size={20} />
        <span style={{ flex: 1, display: "flex", flexDirection: "column", gap: 2 }}>
          <span style={{ fontWeight: 500 }}>
            {found.length} repeating {found.length === 1 ? "event" : "events"} in your calendars
          </span>
          <span style={{ fontSize: 12, color: "var(--color-neutral-500)" }}>Each series comes in as one repeat. Pick its tag and kind.</span>
        </span>
      </div>
      {found.map((f) => (
        <Line key={f.batch} found={f} pick={pickOf(f)} onChange={(p) => setPicks({ ...picks, [f.batch]: p })} />
      ))}
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", paddingTop: 10 }}>
        <button className="btn btn-ghost" onClick={notNow}>
          Not now
        </button>
        <button className="btn btn-primary" onClick={importChosen} disabled={!chosen.length || busy}>
          {busy ? "Importing…" : `Import ${chosen.length === found.length ? (found.length === 1 ? "it" : `all ${found.length}`) : chosen.length}`}
        </button>
      </div>
    </div>
  )
}

function Line({ found, pick, onChange }: { found: Found; pick: Pick; onChange: (p: Pick) => void }) {
  const known = (useAreas().data ?? []).filter((a) => !a.archived).map((a) => a.name)
  const areas = found.tag && !known.includes(found.tag) ? [...known, found.tag] : known // a course's own tag, new until imported
  const presets = (useSettings().data as { presets?: Record<string, { when?: string }> } | undefined)?.presets ?? {}
  const fixed = presets[found.kind]?.when === "fixed"
  const offered = usePresets() // out of school, none of its kinds; the one it came with stays (24 Dec, the audit)
  const kinds = Object.keys(presets).filter((k) => (presets[k].when === "fixed") === fixed && (offered.includes(k) || k === found.kind))
  return (
    <div className="fr-row fr-import" style={{ padding: "8px 0", opacity: pick.on ? 1 : 0.55 }}>
      <div className="fr-import-row">
        <button className="fr-plain" onClick={() => onChange({ ...pick, on: !pick.on })} aria-label={`Include ${found.title}`} aria-pressed={pick.on}>
          <Box on={pick.on} />
        </button>
        <span style={{ display: "flex", flexDirection: "column", gap: 1, minWidth: 0 }}>
          <span style={{ fontWeight: 500, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{found.title}</span>
          <span className="fr-kicker" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
            {found.pattern} · {found.calendar}
          </span>
        </span>
        <span className="fr-import-menus">
          <Menu options={[{ value: "", label: "No tag" }, ...areas.map((a) => ({ value: a, label: a }))]} value={pick.area} onPick={(area) => onChange({ ...pick, area })} label={`Tag for ${found.title}`} disabled={!pick.on} />
          <Menu options={kinds.map((k) => ({ value: k, label: k }))} value={pick.kind} onPick={(kind) => onChange({ ...pick, kind })} label={`Kind for ${found.title}`} disabled={!pick.on} />
        </span>
        <span className="tnum fr-kicker" style={{ textAlign: "right" }}>
          {found.count}×
        </span>
      </div>
    </div>
  )
}
