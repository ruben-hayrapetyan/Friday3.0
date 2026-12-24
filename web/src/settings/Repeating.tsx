// Repeating (v22): everything that comes back, grouped (classes and commitments, habits and routines, from your
// calendars and feeds), each with a switch, how often, when next and where it came from.

import { useQuery } from "@tanstack/react-query"
import { useRef } from "react"
import { errorWords, query, type Schemas } from "@/api/client"
import { Unread } from "@/components/fr/Unread"
import { useToast } from "@/components/Toasts"
import { H, Icon, Menu, Switch } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { useAreas } from "@/hooks/queries"
import { startWhen, when } from "@/lib/format"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { useNavigate } from "react-router"
import { draftOf } from "@/shell/EventPane"
import { foundHref } from "@/todo/found"
import { EndsChoice, endOf } from "@/shell/EndsChoice"
import { RepeatImport } from "./RepeatImport"
import { SectionHead } from "./SettingsPage"

type Row = Schemas["SeriesRow"]

export function Repeating() {
  const read = useQuery({ queryKey: ["series_list"], queryFn: () => query("series_list") })
  const series = read.data ?? []
  const groups: [string, string, Row[]][] = [
    ["Classes and commitments", "At set times; Friday plans around them", series.filter((s) => s.fixed && s.source === "you" && !s.external)],
    ["Habits and routines", "Flexible; Friday finds the time", series.filter((s) => !s.fixed && s.source === "you" && !s.external)],
    ["From your calendars and feeds", "Kept up to date from the source", series.filter((s) => s.source !== "you" || s.external)],
  ]
  return (
    <>
      <SectionHead title="Repeating" note="Everything that comes back. Add one in the to-do box, like “gym 3x a week ~1h”." />
      <RepeatImport />
      {groups
        .filter(([, , rows]) => rows.length)
        .map(([name, desc, rows]) => (
          <div key={name} style={{ display: "flex", flexDirection: "column", paddingBottom: 18 }}>
            <div style={{ display: "flex", alignItems: "baseline", gap: 10, paddingBottom: 6 }}>
              <H size={18}>{name}</H>
              <span className="fr-kicker">{desc}</span>
            </div>
            {rows.map((r) => (
              <SeriesLine key={r.id} row={r} />
            ))}
          </div>
        ))}
      {/* only once it's known (24 Dec, the audit: said while they were read, and when they couldn't be) */}
      {read.data?.length === 0 && <span className="fr-kicker">Nothing repeats yet.</span>}
      {read.isError && !read.data && <Unread of="what repeats" error={read.error} />}
    </>
  )
}

function SeriesLine({ row }: { row: Row }) {
  const { today, setEvent } = useShell()
  const { color } = useLook()
  const stop = useCommand("series_stop", { label: () => `${row.title} stopped; future ones removed` })
  const resume = useCommand("series_resume", { label: () => `${row.title} repeats again` })
  const remove = useCommand("series_delete", { label: (o) => o.result.message ?? "Deleted" })
  const end = useCommand("series_end", { label: (o) => `${row.title} repeats ${o.result.description.replace(/^Every/, "every")}` })
  // Its tag, from today on (one from a calendar keeps its times there; 3 Nov: `series_edit` had no button)
  const retag = useCommand("series_edit", { label: () => `${row.title}: tag changed from today on` })
  const tags = (useAreas().data ?? []).filter((a) => !a.archived).map((a) => a.name)
  // Everything about a repeat is in its editor (8 Nov): an event's opens over the calendar, a task's in the to-do.
  const navigate = useNavigate()
  const toast = useToast()
  const open = async (r: Row) => {
    if (r.next_id == null) return
    if (!r.fixed) return navigate(foundHref(r.next_id))
    try {
      const found = await query("item", { id: r.next_id })
      navigate("/")
      setEvent(draftOf(found.item))
    } catch (error) {
      toast({ message: errorWords(error), tone: "error" }) // 24 Dec, the audit: the click did nothing and said nothing
    }
  }
  return (
    <div className="fr-row" style={{ display: "grid", gridTemplateColumns: "36px 10px minmax(0,1fr) minmax(0,max-content) 28px", gap: 12, alignItems: "center", padding: "10px 0", opacity: row.active ? 1 : 0.5 }}>
      <Switch on={row.active} onToggle={() => (row.active ? stop({ id: row.id }) : resume({ id: row.id }))} label={`${row.active ? "Stop" : "Start"} ${row.title}`} />
      <span style={{ width: 10, height: 10, borderRadius: 3, background: color(row.area) }} />
      <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
        {row.next_id != null ? (
          <button className="fr-link" onClick={() => open(row)} title={row.fixed ? "Open in its editor" : "Open it in the to-do"} style={{ fontWeight: 500, fontSize: "inherit", textAlign: "left", color: "var(--color-text)" }}>
            {row.title}
          </button>
        ) : (
          <span style={{ fontWeight: 500 }}>{row.title}</span>
        )}
        <span className="tnum fr-kicker" style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          {/* its times apart said in the repeat's own sentence (15 Nov, your choice on a client's notes):
              "Every week, at least 5 days after the last time" */}
          {row.fixed ? (
            <>
              {/* an event's stop date (4 Dec, the user's choice: "until …" here too), the rule's own end words dropped */}
              {row.pattern.replace(/ until [A-Z][a-z]{2} \d{1,2}|, \d+ times?/, "")} · ends
              <EndsChoice
                label={`Ends, ${row.title}`}
                end={endOf(row)}
                left={row.left}
                today={today}
                next={row.next}
                onPick={(e) => end({ id: row.id, last: e.last, times: e.times })}
              />
            </>
          ) : row.external ? (
            row.pattern
          ) : (
            <>
              {row.pattern},{" "}
              <TimesApart row={row} />
            </>
          )}{" "}
          ·
          <Menu label={`Tag for ${row.title}`} value={row.area ?? ""} onPick={(tag) => tag !== (row.area ?? "") && retag({ id: row.id, area: tag || null })} options={[{ value: "", label: "No tag" }, ...[...new Set([...tags, ...(row.area ? [row.area] : [])])].map((t) => ({ value: t, label: t }))]} />
        </span>
      </span>
      {/* at most a third of a phone's width: the repeat and its menus keep the rest (4 Dec, 390px: "From Cornell Classes;
          times follow the calendar" took the row, the menus squeezed to empty boxes) */}
      <span className="tnum" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 2, fontSize: 12, textAlign: "right", maxWidth: "max(120px, 32vw)" }}>
        <span style={{ color: "var(--color-neutral-300)" }}>
          {/* an event's next is its start, a habit's its due: the end of its day, which is 4am of the next (24 Dec, the
            audit: Monday's gym was "Next Tue 4am") */}
          {row.next ? `Next ${row.fixed ? startWhen(row.next, today) : when(row.next, today)}` : row.active ? "None coming up" : "Stopped"}
        </span>
        <span style={{ color: "var(--color-neutral-500)" }}>{row.source === "you" ? "Added by you" : row.external ? `From ${row.source}; times follow the calendar` : `From ${row.source}`}</span>
      </span>
      {row.external ? (
        <span />
      ) : (
        <button className="btn btn-ghost" onClick={() => remove({ id: row.id })} aria-label={`Delete ${row.title}`} title="Delete; what you did stays in your history" style={{ padding: "2px 6px", color: "var(--color-neutral-500)" }}>
          <Icon name="trash" />
        </button>
      )}
    </div>
  )
}

const GAPS = ["2", "3", "5", "7", "10", "14"]

/** "at least 5 days after the last time", the end of a repeat's sentence ("Every week, …"); 1 day as "1 day". */
export const afterLast = (days: string) => `at least ${days} ${days === "1" ? "day" : "days"} after the last time`

/** A repeat's times kept apart, counted from when you did the last one (C50: "laundry at least 7 days apart"): here
 * and in a repeating task's detail (8 Nov: one place for everything about a repeat). */
export function TimesApart({ row }: { row: Pick<Row, "id" | "title" | "min_gap_days"> }) {
  const picked = useRef<string>("")
  const space = useCommand("series_spacing", { label: () => `${row.title}: ${picked.current ? afterLast(picked.current) : "any gap"}` })
  const gap = row.min_gap_days ? String(row.min_gap_days) : ""
  return (
    <Menu
      label={`Days between ${row.title}`}
      value={gap}
      onPick={(days) => days !== gap && ((picked.current = days), space({ id: row.id, days: days ? Number(days) : null }))}
      options={[{ value: "", label: "any gap" }, ...[...GAPS, ...(gap && !GAPS.includes(gap) ? [gap] : [])].map((d) => ({ value: d, label: afterLast(d) }))]}
    />
  )
}

/** The repeat a task or event belongs to, as Settings → Repeating lists it. */
export function useSeriesRow(seriesId: number | null | undefined): Row | undefined {
  const rows = useQuery({ queryKey: ["series_list"], queryFn: () => query("series_list"), enabled: seriesId != null }).data
  return rows?.find((r) => r.id === seriesId)
}
