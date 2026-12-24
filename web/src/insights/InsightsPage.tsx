// Insights (v22): the last few weeks in three numbers, how long things really take by kind (and whether Friday
// adjusts estimates for you), when you get things done, what Friday learned for you to approve (sleep and meals
// too), one comparison question, and the load ahead against what you can do. Sleep and Meals are tabs here, with
// their timelines, their switches and the nights and meals to log or put right (8 Nov: one cohesive page, where they
// had a page of their own). This week, the week's look back, moved here from Review (27 Oct); Insights opens on it on the
// week's last day, which it says inside (22 Nov: a "suggested" tag on the tab was "super vague"). The tab is in the address (`?tab=sleep`), so a link can open one.

import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { useSearchParams } from "react-router"
import { BodyTab } from "@/body/BodyPage"
import { query } from "@/api/client"
import { H, Icon, Seg, Switch } from "@/components/fr/controls"
import { Unread } from "@/components/fr/Unread"
import { useCommand } from "@/hooks/useCommand"
import { useLoad, useStatus } from "@/hooks/queries"
import { clockTime, dur, weekday } from "@/lib/format"
import { useShell } from "@/shell/ShellContext"
import { BeatPlan } from "./BeatPlan"
import { HowWell } from "./HowWell"
import { Learned } from "./Learned"
import { Section } from "./Section"
import { WeeklyReview } from "./WeeklyReview"
import { useSettings } from "@/hooks/queries"
import { addDays, shortHour } from "@/lib/time"
import { dockRoom } from "@/now/dockRoom"
import { LightenDialog } from "@/dialogs/Dialogs"
import { overSentence, weekLabel } from "@/lib/load"
import { switchWords } from "./lengthsWords"

export { Section }

const RANGES = [
  { value: 2, label: "2 weeks" },
  { value: 4, label: "4 weeks" },
  { value: 12, label: "12 weeks" },
]
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
const TABS = [
  { value: "trends", label: "Trends" },
  { value: "sleep", label: "Sleep" },
  { value: "meals", label: "Meals" },
  { value: "week", label: "This week" },
] as const
type Tab = (typeof TABS)[number]["value"]

export function InsightsPage() {
  const { today } = useShell()
  const settings = useSettings().data as Record<string, { week_start?: string }> | undefined
  const lastDay = weekday(addDays(today, 1)).toLowerCase() === (settings?.time?.week_start ?? "mon")
  const [params, setParams] = useSearchParams()
  const asked = params.get("tab")
  const tab: Tab = TABS.some((t) => t.value === asked) ? (asked as Tab) : lastDay ? "week" : "trends"
  const setTab = (next: Tab) => setParams({ tab: next }, { replace: true })
  const [weeks, setWeeks] = useState(4)
  const read = useQuery({ queryKey: ["insights", weeks], queryFn: () => query("insights", { weeks }), placeholderData: keepPreviousData }) // another period's figures stay until its own are in
  const data = read.data
  return (
    <>
      <div className="fr-page-head">
        <span className="fr-h fr-title">Insights</span>
        <Seg
          options={TABS.map((t) => ({ value: t.value, label: t.label }))}
          value={tab}
          onPick={setTab}
          label="Insights"
        />
        {/* one period for every tab's figures (30 Nov, the user: "from the period selected above") */}
        {tab !== "week" && <Seg options={RANGES} value={weeks} onPick={setWeeks} />}
        <div style={{ flex: 1 }} />
        <span className="fr-kicker fr-head-note" style={{ whiteSpace: "nowrap", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>
          {tab === "week" ? "Choices apply when you finish" : tab === "trends" && data ? `Based on ${data.done} finished ${data.done === 1 ? "thing" : "things"}` : ""}
        </span>
      </div>
      {tab === "week" ? (
        <WeeklyReview />
      ) : tab === "sleep" || tab === "meals" ? (
        <BodyTab tab={tab} weeks={weeks} />
      ) : (
      <div className="fr-panel" style={{ overflowY: "auto" }}>
        {!data && read.isError && <div className="fr-gutter" style={{ padding: "28px 40px" }}><Unread of="your insights" error={read.error} /></div>}
        {data && (
          <div className="fr-gutter" style={{ maxWidth: 1080, padding: `28px 40px ${dockRoom(120)}`, display: "flex", flexDirection: "column", gap: 28 }}>
            <div data-tour="insights" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 28 }}>
              <Big big={String(data.done)} line={`things finished in ${data.weeks} weeks`} />
              <Big big={`${data.hours} h`} line="of work recorded" />
              <Big big={data.estimate_ratio ? `${data.estimate_ratio}×` : "—"} line={data.estimate_ratio ? "how long things take against the estimate" : "Finish a few things to compare with estimates"} />
            </div>
            <Section title="How long things really take" note={`Actual time against the estimate, by kind. ${data.timed ?? 0} of ${data.done} finished ${data.done === 1 ? "thing was" : "things were"} timed; the rest were checked off without a time.`}>
              <Accuracy kinds={data.by_kind} />
            </Section>
            {data.lengths && (
              <Section title="How well it does" note="Friday’s lengths against the time things took you">
                <HowWell lengths={data.lengths} />
              </Section>
            )}
            <Section title="When you get things done" note={`Time worked in each hour, the last ${data.weeks} weeks together`} right={<Legend />}>
              <Heat heat={data.heat} hours={data.heat_hours ?? Array.from({ length: 16 }, (_, i) => i + 8)} weeks={data.weeks} />
              <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{data.best_hours ?? "Not enough recorded work yet to see a pattern."}</span>
            </Section>
            <Section title="What Friday learned" note="From how you actually work. A suggestion changes nothing until you approve it.">
              <Learned />
            </Section>
            <BeatPlan />
            <Section title="Load ahead" note="Planned hours per week against what you can do" right={<LoadLegend />}>
              <Load />
            </Section>
          </div>
        )}
      </div>
      )}
    </>
  )
}

function Big({ big, line }: { big: string; line: string }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <H size={40} style={{ fontVariantNumeric: "tabular-nums" }}>
        {big}
      </H>
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>{line}</span>
    </div>
  )
}

/** A ratio on a log scale: the middle is on estimate, either edge twice off. */
const place = (r: number) => Math.max(2, Math.min(98, 50 + Math.log2(r) * 48))

function Accuracy({ kinds }: { kinds: { kind: string; n: number; median: number; low: number; high: number }[] }) {
  const learning = useQuery({ queryKey: ["learning"], queryFn: () => query("learning") }).data
  const use = useCommand("learn_module", { label: (o) => o.result.message ?? "Saved" })
  const durations = learning?.durations as { in_use: boolean; n: number } | null | undefined
  const on = !!learning?.durations_wanted
  return (
    <>
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {kinds.map((k) => {
          const from = place(k.low)
          const to = place(k.high)
          const fill = k.median > 1.15 ? "var(--fr-warn)" : k.median < 0.85 ? "var(--color-accent)" : "var(--color-neutral-400)"
          const label = Math.abs(k.median - 1) < 0.08 ? "On estimate" : k.median > 1 ? `${k.median}× as long` : `${Math.round((1 - k.median) * 100)}% quicker`
          return (
            <div key={k.kind} className="fr-accuracy" style={{ display: "grid", gridTemplateColumns: "120px minmax(0,1fr) 150px", gap: 16, alignItems: "center" }}>
              <span>{k.kind}</span>
              <div className="fr-accuracy-bar" style={{ position: "relative", height: 22 }}>
                <div style={{ position: "absolute", left: "50%", top: -3, bottom: -3, width: 1, background: "var(--color-neutral-500)" }} />
                <div style={{ position: "absolute", top: 6, height: 10, borderRadius: 5, left: `${Math.min(from, to - 1)}%`, width: `${Math.max(2, to - from)}%`, background: fill }} />
              </div>
              <span className="tnum" style={{ fontSize: 12, color: fill === "var(--color-neutral-400)" ? "var(--color-neutral-400)" : fill, textAlign: "right" }}>
                {label} ({k.n})
              </span>
            </div>
          )
        })}
        {!kinds.length && <span className="fr-kicker">Nothing finished with an estimate yet.</span>}
        <div className="fr-accuracy fr-accuracy-axis" style={{ display: "grid", gridTemplateColumns: "120px minmax(0,1fr) 150px", gap: 16, fontSize: 11, color: "var(--color-neutral-500)" }}>
          <span />
          <span className="fr-accuracy-bar" style={{ display: "flex", justifyContent: "space-between" }}>
            <span>Quicker</span>
            <span>On estimate</span>
            <span>Longer</span>
          </span>
          <span />
        </div>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 12px", borderRadius: "var(--radius-md)", background: "var(--color-bg)" }}>
        {/* your choice, from the first click (Friday Notes, 23 Nov: it sprang back off with "Nothing learned yet") */}
        <Switch on={on} onToggle={() => use({ module: "durations", use: !on })} label="Learn lengths from what I timed" />
        <span style={{ display: "flex", flexDirection: "column" }}>
          <span>Learn lengths from what I timed</span>
          {learning && <span className="fr-kicker">{switchWords(on, durations)}</span>}
        </span>
      </div>
    </>
  )
}

function Legend() {
  return (
    <div style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 11, color: "var(--color-neutral-500)" }}>
      Less
      {[0.08, 0.25, 0.45, 0.7, 1].map((a) => (
        <span key={a} style={{ width: 14, height: 10, borderRadius: 3, background: `color-mix(in srgb, var(--color-accent) ${a * 100}%, transparent)` }} />
      ))}
      More
    </div>
  )
}

// the hours you work, 8am to 11pm at least: earlier, or past midnight, when you work then (20 Nov, a user's notes)
function Heat({ heat, hours, weeks }: { heat: number[][]; hours: number[]; weeks: number }) {
  const top = Math.max(1, ...heat.flat())
  return (
    <div style={{ display: "grid", gridTemplateColumns: `40px repeat(${hours.length}, minmax(0,1fr))`, gap: 3, alignItems: "center" }}>
      <span />
      {hours.map((h, i) => (
        <span key={h} className="tnum fr-heat-hour" data-between={i % 2 ? "" : undefined} style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>
          {shortHour(h)}
        </span>
      ))}
      {heat.map((row, d) => (
        <Row key={DAYS[d]} day={DAYS[d]} row={row} hours={hours} top={top} weeks={weeks} />
      ))}
    </div>
  )
}

/** An hour's cell says its weeks (16 Nov: "Mon 11pm, 357 min" was three Mondays added up, read as one hour). */
function Row({ day, row, hours, top, weeks }: { day: string; row: number[]; hours: number[]; top: number; weeks: number }) {
  return (
    <>
      <span style={{ fontSize: 11, color: "var(--color-neutral-400)" }}>{day}</span>
      {row.map((m, h) => (
        <span
          key={h}
          title={`${day} ${hours[h] < hours[0] ? "night, " : ""}${clockTime(`${String(hours[h]).padStart(2, "0")}:00`)}: ${m ? dur(m) : "nothing"} in the last ${weeks} weeks`}
          style={{ height: 22, borderRadius: 4, background: m ? `color-mix(in srgb, var(--color-accent) ${Math.round(8 + (m / top) * 92)}%, transparent)` : "color-mix(in srgb, var(--color-text) 4%, transparent)" }}
        />
      ))}
    </>
  )
}

function LoadLegend() {
  return (
    <span style={{ display: "flex", gap: 12, fontSize: 11, color: "var(--color-neutral-500)" }}>
      <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
        <span style={{ width: 14, height: 1, background: "var(--color-neutral-500)" }} />
        Capacity
      </span>
      <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
        <span style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--fr-due)" }} />
        Deadline
      </span>
    </span>
  )
}

function Load() {
  const weeks = useLoad(8).data ?? []
  const late = useStatus().data?.late_items?.length ?? 0
  const [lighten, setLighten] = useState<(typeof weeks)[number] | null>(null) // the week pressed, until it's closed (as the calendar's day: plan/PlanPage.tsx)
  const top = Math.max(1, ...weeks.map((w) => Math.max(w.hours, w.capacity)))
  const over = weeks.find((w) => w.hours > w.capacity + 0.5)
  // What could move out of it, asked as the banner shows (the dialog's own question, so it opens already answered).
  // 25 Nov: Friday keeps work that can wait out of a full week when a later one has room, so a week over your usual
  // nearly always held only work due in it, and the button opened onto "Nothing there can move out".
  const ways = useQuery({ queryKey: ["lighten", over?.start, 7], queryFn: () => query("lighten", { start: over!.start, days: 7 }), enabled: !!over, staleTime: 0 })
  const stuck = !late && ways.data !== undefined && !ways.data.options.length
  return (
    <>
      {/* One column a week, however many come back (this week and the eight after): they share the width, and on a
          phone the row scrolls sideways inside the section rather than wrapping. */}
      <div style={{ overflowX: "auto", margin: "0 -2px", padding: "0 2px" }}>
        <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.max(1, weeks.length)}, minmax(52px, 1fr))`, gap: 8, alignItems: "end" }}>
          {weeks.map((w) => {
            const heavy = w.hours > w.capacity
            return (
              <div key={w.start} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <div style={{ position: "relative", height: 140, borderRadius: 6, background: "var(--color-bg)" }}>
                  <div style={{ position: "absolute", left: 0, right: 0, bottom: `${(w.capacity / top) * 100}%`, height: 1, background: "var(--color-neutral-500)" }} />
                  <div style={{ position: "absolute", left: 6, right: 6, bottom: 0, height: `${(w.hours / top) * 100}%`, borderRadius: "4px 4px 0 0", background: heavy ? "var(--fr-warn)" : w.forecast ? "color-mix(in srgb, var(--color-accent) 45%, transparent)" : "var(--color-accent)" }} />
                  {w.due.length > 0 && (
                    <span title={w.due.map((d) => d.title).join(", ")} style={{ position: "absolute", top: 6, left: 6, display: "flex", gap: 3 }}>
                      {w.due.slice(0, 5).map((d) => (
                        <span key={d.item_id} style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--fr-due)" }} />
                      ))}
                    </span>
                  )}
                </div>
                <span className="tnum" style={{ fontSize: 11, whiteSpace: "nowrap", color: heavy ? "var(--fr-warn)" : "var(--color-neutral-300)" }}>
                  {weekday(w.start)} {Number(w.start.slice(8, 10))}
                </span>
                <span className="tnum" style={{ fontSize: 11, whiteSpace: "nowrap", color: "var(--color-neutral-500)" }}>
                  {w.hours.toFixed(0)} / {w.capacity.toFixed(0)} h
                </span>
              </div>
            )
          })}
        </div>
      </div>
      {over && (
        <div style={{ display: "flex", gap: 14, alignItems: "center", padding: "12px 14px", borderRadius: "var(--radius-md)", background: "color-mix(in srgb, var(--fr-mark) 9%, var(--color-bg))" }}>
          <Icon name="warning" size={18} style={{ color: "var(--fr-warn)" }} />
          {/* Over your usual isn't late (15 Nov: this said a week held more than you can do, and its button opened
              what gives when work is late, which said everything fits): it says both, and offers to lighten the week. */}
          <span style={{ flex: 1, textWrap: "pretty" }}>
            {overSentence(weekLabel(over.start, weekday), over.hours, over.capacity, late)}
            {stuck && " All of it is due that week or fixed in place: none of it can wait."}
          </span>
          {!stuck && (
            <button className="btn btn-secondary" onClick={() => setLighten(over)}>
              Lighten that week
            </button>
          )}
        </div>
      )}
      {lighten && <LightenDialog start={lighten.start} days={7} label={weekLabel(lighten.start, weekday)} planned={lighten.hours} usual={lighten.capacity} late={late} onClose={() => setLighten(null)} />}
    </>
  )
}
