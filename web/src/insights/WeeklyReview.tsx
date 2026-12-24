// The week's look back (v22; Insights → This week since 27 Oct): where the time went by tag, what you finished, what
// carries over (keep, next week or drop), what's coming up, how the week felt, the pace for next week and a note for
// next Sunday. Choices apply when you finish.

import { type QueryClient, useQuery } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { query, type Schemas } from "@/api/client"
import { H, Icon, Seg } from "@/components/fr/controls"
import { Unread } from "@/components/fr/Unread"
import { useCommand } from "@/hooks/useCommand"
import { usePaces } from "@/hooks/queries"
import { monthDay, startWhen, weekday, when } from "@/lib/format"
import { addDays } from "@/lib/time"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { dockRoom } from "@/now/dockRoom"

const FEELS = ["Rough", "Heavy", "Fine", "Good", "Great"]
type Carry = "Keep" | "Next week" | "Drop"

export function WeeklyReview() {
  const { today } = useShell()
  const read = useQuery({ queryKey: ["week_review", today], queryFn: () => query("week_review", { date: today }) })
  const week = read.data
  if (!week) return <div className="fr-panel" style={{ padding: "28px 40px" }}>{read.isError && <Unread of="the week's review" error={read.error} />}</div>
  const full = { ...week, finished: week.finished ?? [], carried: week.carried ?? [], coming: week.coming ?? [], note: week.note ?? {}, last_note: week.last_note ?? {} }
  return <Week key={week.start} week={full} />
}

/** The pace a week's feel asks for next; null, your usual one. */
const paceFor = (feel: string | null) => (feel === "Rough" || feel === "Heavy" ? "Easy" : feel === "Great" ? "Push" : null)

/** Which pace is picked for next week and why, in place of a "suggested" mark beside one (22 Nov, as on the tab:
 * "suggested is super vague"). */
export function paceWords(picked: string | null, suggested: string, feel: string | null, usual: string): string {
  if (picked) return `${picked} for the seven days after you finish. Deadlines hold whatever you pick.`
  const felt = suggested === paceFor(feel) ? feel : null // a pace you deleted wasn't picked (24 Dec, the audit)
  if (felt === "Rough" || felt === "Heavy")
    return `${suggested} is picked because the week felt ${felt.toLowerCase()}: a lighter week to recover. Pick another to change it. Deadlines still hold.`
  if (felt === "Great") return `${suggested} is picked because the week felt great. Pick another to change it. Deadlines hold whatever you pick.`
  return `${usual}, your usual pace, is picked. Pick another to change it. It applies for seven days when you finish; deadlines hold whatever you pick.`
}

/** What the review is for and what to do in it, each step going to its choice (22 Nov: the tab's "suggested" was
 * "super vague - and i have no idea what it means or what i'm supposed to do"). */
function Steps({ end, carried }: { end: string; carried: number }) {
  const { today } = useShell()
  const go = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" })
  const steps = [
    ...(carried ? [{ id: "review-carried", label: "Decide what carries over", more: ": keep it, move it to next week or drop it" }] : []),
    { id: "review-feel", label: "Say how the week felt", more: "" },
    { id: "review-pace", label: "Pick next week's pace", more: "" },
  ]
  return (
    <div className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 10, padding: "16px 18px", borderRadius: "var(--radius-lg)", maxWidth: 640 }}>
      <span style={{ fontWeight: 500, textWrap: "pretty" }}>
        {end <= today ? "Your week ends today: see how it went and choose what changes next week." : `See how your week is going. On ${weekday(end)}, choose what changes next week.`}
      </span>
      <ol aria-label="What to do" style={{ margin: 0, paddingLeft: 22, listStyle: "decimal", display: "flex", flexDirection: "column", gap: 4, color: "var(--color-neutral-300)" }}>
        {steps.map((s) => (
          <li key={s.id}>
            <button className="fr-link" onClick={() => go(s.id)}>
              {s.label}
            </button>
            {s.more}
          </li>
        ))}
        <li>Then press Finish review and plan the week, at the bottom.</li>
      </ol>
    </div>
  )
}

type Full = Schemas["WeekOut"] & Required<Pick<Schemas["WeekOut"], "finished" | "carried" | "coming" | "note" | "last_note">>

/** The week's note, shown as it will be saved before the server answers. */
const noted = (client: QueryClient, input: Schemas["WeekNoteInput"]) =>
  client.setQueriesData<Schemas["WeekOut"]>({ queryKey: ["week_review"] }, (was) => {
    if (!was || was.start !== input.week) return was
    const note = { ...was.note }
    if (input.feel != null) note.feel = input.feel
    if (input.notes != null) note.notes = input.notes
    return { ...was, note }
  })

/** The note in its box: what's saved, until you type (24 Dec, the audit: undone, it stayed in the box and was saved
 * again). Saved on leaving the box, and as the page closes with it still being typed; one refused stays as you typed
 * it. Enter is a new line. */
function useNote(saved: string, save: (notes: string) => Promise<boolean>) {
  const [typed, show] = useState<string | null>(null)
  const now = useRef<string | null>(null) // the same, for the page's closing
  const type = (notes: string | null) => ((now.current = notes), show(notes))
  const sending = useRef<string | null>(null) // left the box, then the page: sent once
  const leave = useRef(async () => {})
  leave.current = async () => {
    const notes = now.current
    if (notes === null || notes === sending.current) return
    if (notes === saved) return type(null)
    sending.current = notes
    const kept = await save(notes)
    if (sending.current === notes) sending.current = null
    if (kept && now.current === notes) type(null)
  }
  useEffect(() => () => void leave.current(), [])
  return { value: typed ?? saved, type, leave: () => void leave.current() }
}

function Week({ week }: { week: Full }) {
  const { today } = useShell()
  const { color } = useLook()
  const navigate = useNavigate()
  const paces = usePaces().data
  const [carry, setCarry] = useState<Record<number, Carry>>({})
  const [sent, setSent] = useState<Record<number, Carry>>({}) // what Finish has done with each: only a change is sent again
  const feel = week.note.feel ?? null // as it's saved, so Undo shows here too
  const [picked, setPicked] = useState<string | null>(null)
  const [finished, setFinished] = useState(false) // a choice changed after it can be finished again (24 Dec, the audit)
  const note = useCommand("week_note", { label: () => "Saved", optimistic: noted })
  const notes = useNote(week.note.notes ?? "", async (text) => !!(await note({ week: week.start, notes: text })))
  const edit = useCommand("edit", { label: () => "Moved to next week" })
  const back = useCommand("edit", { label: () => "Back to this week" })
  const drop = useCommand("drop", { label: () => "Dropped" })
  const reopen = useCommand("reopen", { label: () => "Back on your list" })
  const setPaceCmd = useCommand("pace", { label: (o) => o.result.message })
  const groups = week.groups ?? []
  const planned = week.areas.reduce((s, a) => s + a.planned_h, 0)
  const actual = week.areas.reduce((s, a) => s + a.actual_h, 0)
  const top = Math.max(1, ...groups.map((g) => Math.max(g.planned_h, g.actual_h)))
  // only a pace you have (24 Dec, the audit: with Easy deleted, Finish did half its work and was refused)
  const have = (name: string | null) => (name !== null && (!paces || name in paces.paces) ? name : null)
  const usual = paces?.default ?? "Normal"
  const suggested = have(paceFor(feel)) ?? usual
  const pace = have(picked)
  const nextMonday = addDays(week.end, 1)
  // "Next week" starts it next Monday: only for work due after then (12 Nov: one due sooner was refused, and the
  // review still said it was done)
  const canWait = (c: { when: string }) => !c.when || c.when >= `${nextMonday}T00:00`
  // Once: a second click while it saves dropped and moved the same work again (audit, 12 Nov).
  const sending = useRef(false)
  const [busy, setBusy] = useState(false)
  const finish = async () => {
    if (sending.current) return
    sending.current = true
    setBusy(true)
    try {
      await finishWeek()
    } finally {
      sending.current = false
      setBusy(false)
    }
  }
  const finishWeek = async () => {
    let failed = false
    for (const c of changes) {
      const id = c.item_id
      const to = chosenFor(c)
      const done = to === "Drop" ? await drop({ id }) : to === "Next week" ? await edit({ id, release: `${nextMonday}T00:00` }) : sent[id] === "Drop" ? await reopen({ id }) : await back({ id, release: null })
      if (done) setSent((was) => ({ ...was, [id]: to }))
      else failed = true
    }
    const chosen = pace ?? suggested
    // next week's pace from next week (23 Nov: it started today, so the rest of the week reviewed ran at it), and
    // always: the same as this week's, it still has to carry on past Sunday
    const from = nextMonday > today ? nextMonday : today
    if (paces) failed = !(await setPaceCmd({ name: chosen, for_days: 7, start: from })) || failed
    if (!failed) setFinished(true) // a refusal is said in its toast; the review stays open to try again
  }
  // what Finish has still to do: carried work you chose something else for than was done with it
  const chosenFor = (c: { item_id: number; when: string }): Carry => (carry[c.item_id] === "Next week" && !canWait(c) ? "Keep" : (carry[c.item_id] ?? "Keep"))
  const changes = week.carried.filter((c) => chosenFor(c) !== (sent[c.item_id] ?? "Keep"))
  // "October 26 – November 1" across two months, "October 19–25" within one
  const range = week.start.slice(0, 7) === week.end.slice(0, 7) ? `${monthDay(week.start, { long: true })}–${Number(week.end.slice(8, 10))}` : `${monthDay(week.start, { long: true })} – ${monthDay(week.end, { long: true })}`
  return (
    <div className="fr-panel" style={{ overflowY: "auto" }}>
      <div className="fr-gutter" style={{ maxWidth: 1040, padding: `32px 40px ${dockRoom(150)}`, display: "flex", flexDirection: "column", gap: 34 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <H size={36}>Week of {range}</H>
          <span style={{ fontSize: 15, color: "var(--color-neutral-300)", textWrap: "pretty", maxWidth: 640 }}>
            You finished {week.finished.length} {week.finished.length === 1 ? "thing" : "things"} and worked {actual.toFixed(1)} of {planned.toFixed(1)} planned hours.
            {week.carried.length ? ` ${week.carried.length} ${week.carried.length === 1 ? "carries" : "carry"} over.` : " Nothing carries over."}
          </span>
        </div>
        {/* 23 Dec, the audit: "Notes show up at the top of next week's review", and it was never shown again */}
        {week.last_note.notes?.trim() && (
          <div className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 6, padding: "16px 18px", borderRadius: "var(--radius-lg)", maxWidth: 640 }}>
            <span style={{ fontWeight: 500 }}>Your note from last week</span>
            <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty", whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{week.last_note.notes.trim()}</span>
          </div>
        )}
        {!finished && <Steps end={week.end} carried={week.carried.length} />}
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <H size={18}>Where the time went</H>
            {/* 31 Oct: "it doesn't provide any info" — what the bars are, and what each row holds */}
            <span style={{ fontSize: 13, color: "var(--color-neutral-400)", textWrap: "pretty", maxWidth: 640 }}>
              {weekday(week.start)} to {week.end < today ? weekday(week.end) : "today"}: the filled bar is time you timed or marked done, the outline what Friday planned. A row is a tag, or the course a to-do's title names, or its kind.
            </span>
          </div>
          {groups.map((g) => {
            const c = color(g.area, g.preset)
            const listed = g.items.filter((i) => i.planned_h || i.actual_h) // under three minutes says nothing
            const shown = listed.slice(0, 3)
            return (
              <div key={`${g.by}:${g.name}`} style={{ display: "grid", gridTemplateColumns: "150px minmax(0,1fr) 110px", gap: "4px 16px", alignItems: "center" }}>
                <span style={{ display: "flex", gap: 8, alignItems: "center", minWidth: 0 }}>
                  <span className="fr-swatch" style={{ background: c }} />
                  <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{g.name}</span>
                </span>
                <div style={{ position: "relative", height: 10, borderRadius: 5, background: "color-mix(in srgb, var(--color-text) 6%, transparent)" }}>
                  <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${(g.planned_h / top) * 100}%`, borderRadius: 5, boxShadow: `inset 0 0 0 1px color-mix(in srgb, ${c} 45%, transparent)` }} />
                  <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${(g.actual_h / top) * 100}%`, borderRadius: 5, background: c }} />
                </div>
                <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)", textAlign: "right" }}>
                  {g.planned_h ? `${hours(g.actual_h)} of ${hours(g.planned_h)}` : `${hours(g.actual_h)} done`}
                </span>
                <span style={{ gridColumn: "2 / 4", fontSize: 12, color: "var(--color-neutral-500)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                  {shown.map((i, n) => (
                    <span key={i.item_id}>
                      {n > 0 && " · "}
                      <button className="fr-plain fr-hover-text" onClick={() => navigate(`/todo?item=${i.item_id}`)} style={{ font: "inherit", color: "var(--color-neutral-300)" }}>
                        {i.title}
                        {(i.count ?? 1) > 1 && ` ×${i.count}`}
                      </button>{" "}
                      <span className="tnum">{itemHours(i)}</span>
                    </span>
                  ))}
                  {listed.length > shown.length && ` · ${listed.length - shown.length} more`}
                </span>
              </div>
            )
          })}
          {!groups.length && <span className="fr-kicker">Nothing planned or recorded yet this week.</span>}
        </div>
        <div className="fr-stack" style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) minmax(0,1.3fr)", gap: 40, alignItems: "start" }}>
          <div style={{ display: "flex", flexDirection: "column" }}>
            <H size={18} style={{ paddingBottom: 8 }}>
              Finished
            </H>
            {week.finished.map((d) => (
              <div key={d.item_id} className="fr-row" style={{ display: "grid", gridTemplateColumns: "16px 3px minmax(0,1fr) auto", gap: 10, alignItems: "center", padding: "7px 0" }}>
                <Icon name="check" size={13} style={{ color: "var(--color-accent-300)" }} />
                <span style={{ alignSelf: "stretch", borderRadius: 2, background: color(d.area) }} />
                <span>{d.title}</span>
                <span className="tnum fr-kicker">{when(d.when, today)}</span>
              </div>
            ))}
            {!week.finished.length && <span className="fr-kicker">Nothing yet.</span>}
          </div>
          <div style={{ display: "flex", flexDirection: "column" }}>
            <H size={18} id="review-carried" style={{ paddingBottom: 8, scrollMarginTop: 16 }}>
              Carried over
            </H>
            {week.carried.map((c) => (
              <div key={c.item_id} className="fr-row" style={{ display: "grid", gridTemplateColumns: "3px minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: "10px 0" }}>
                <span style={{ alignSelf: "stretch", borderRadius: 2, background: color(c.area) }} />
                <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
                  <span style={{ fontWeight: 500 }}>{c.title}</span>
                  <span className="fr-kicker">
                    {c.note}
                    {c.when ? `, due ${when(c.when, today)}` : ""}
                  </span>
                </span>
                <Seg options={canWait(c) ? (["Keep", "Next week", "Drop"] as const) : (["Keep", "Drop"] as const)} value={chosenFor(c)} onPick={(v) => (setCarry({ ...carry, [c.item_id]: v }), setFinished(false))} size="small" onBg />
              </div>
            ))}
            {!week.carried.length && <span className="fr-kicker">Nothing.</span>}
            <H size={18} style={{ padding: "26px 0 8px" }}>
              Coming up
            </H>
            {week.coming.map((n) => (
              <div key={`${n.item_id}${n.when}`} className="fr-row" style={{ display: "grid", gridTemplateColumns: "3px minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: "8px 0" }}>
                <span style={{ alignSelf: "stretch", borderRadius: 2, background: color(n.area) }} />
                <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <Icon name={n.note === "fixed" ? "calendar-blank" : "flag"} size={12} style={{ color: "var(--color-neutral-400)" }} />
                  {n.title}
                </span>
                <span className="tnum" style={{ fontSize: 12, color: n.note === "due" ? "var(--fr-due)" : "var(--color-neutral-400)" }}>
                  {(n.note === "fixed" ? startWhen : when)(n.when, today)}
                </span>
              </div>
            ))}
            {!week.coming.length && <span className="fr-kicker">Nothing due or fixed next week yet.</span>}
          </div>
        </div>
        <div className="fr-row fr-stack" style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) minmax(0,1fr)", gap: 40, alignItems: "start", paddingTop: 8 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 12, paddingTop: 22 }}>
            <H size={18} id="review-feel" style={{ scrollMarginTop: 16 }}>
              How did the week feel?
            </H>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(5, minmax(0,1fr))", gap: 6 }}>
              {FEELS.map((f) => (
                <button
                  key={f}
                  onClick={() => (setFinished(false), note({ week: week.start, feel: f }))}
                  aria-pressed={feel === f}
                  className="fr-plain"
                  style={{
                    padding: "10px 6px",
                    textAlign: "center",
                    borderRadius: "var(--radius-md)",
                    fontSize: 12,
                    background: feel === f ? "color-mix(in srgb, var(--color-accent) 18%, transparent)" : "var(--color-bg)",
                    boxShadow: feel === f ? "inset 0 0 0 1px var(--color-accent-500)" : "0 0 0 1px color-mix(in srgb, var(--color-text) 7%, transparent)",
                    color: feel === f ? "var(--color-accent-200)" : "var(--color-text)",
                  }}
                >
                  {f}
                </button>
              ))}
            </div>
            <H size={18} id="review-pace" style={{ paddingTop: 12, scrollMarginTop: 16 }}>
              Pace for next week
            </H>
            {paces && (
              <Seg
                options={Object.keys(paces.paces).map((p) => ({ value: p, label: p }))}
                value={pace ?? suggested}
                onPick={(name) => (setPicked(name), setFinished(false))}
              />
            )}
            <span className="fr-kicker" style={{ textWrap: "pretty" }}>
              {paceWords(pace, suggested, feel, usual)}
            </span>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 12, paddingTop: 22 }}>
            <H size={18}>Anything to remember?</H>
            <textarea
              className="input"
              value={notes.value}
              onChange={(e) => notes.type(e.target.value)}
              onBlur={notes.leave}
              placeholder="A note for next Sunday, like what worked or what to drop"
              style={{ minHeight: 112, resize: "vertical", font: "inherit" }}
            />
            <span className="fr-kicker">Notes show up at the top of next week’s review.</span>
          </div>
        </div>
        {finished ? (
          <div style={{ display: "flex", gap: 14, alignItems: "center", padding: "16px 18px", borderRadius: "var(--radius-lg)", background: "color-mix(in srgb, var(--color-accent) 10%, var(--color-bg))", boxShadow: "0 0 0 1px color-mix(in srgb, var(--color-accent) 30%, transparent)" }}>
            <Icon name="check-circle" size={22} style={{ color: "var(--color-accent-300)" }} />
            <span style={{ flex: 1 }}>The week is reviewed. Friday has planned next week around what you chose.</span>
            <button className="btn btn-primary" onClick={() => navigate("/")}>
              See the plan
            </button>
          </div>
        ) : (
          <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <button className="btn btn-primary" onClick={finish} disabled={busy} style={{ padding: "10px 16px", fontSize: 14 }}>
              <Icon name="check" />
              Finish review and plan the week
            </button>
            <span className="fr-kicker">
              {changes.length} {changes.length === 1 ? "change" : "changes"} to carried work; pace {pace ?? suggested}
            </span>
          </div>
        )}
      </div>
    </div>
  )
}

function hours(h: number): string {
  return `${Number(h.toFixed(1))} h`
}

/** A to-do's share of the row: what was done of what was planned, or only the one there is. */
function itemHours(i: Schemas["TimeItem"]): string {
  if (i.actual_h && i.planned_h) return `${Number(i.actual_h.toFixed(1))} of ${hours(i.planned_h)}`
  return i.actual_h ? `${hours(i.actual_h)} done` : `${hours(i.planned_h)} planned`
}
