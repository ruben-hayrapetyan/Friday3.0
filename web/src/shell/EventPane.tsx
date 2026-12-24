// An event in the drawer (personal's inspector and new-event form): title, all day, date and times,
// a repeat for a new one, its pigment and notes. The dashed block on the grid is the same draft, so changing the
// times here moves it there. Return in the title saves; Escape closes. Under the times: whether you have time for a
// new or moved event, or to go to one you marked optional (`components/Fit.tsx`), with other times when it doesn't.

import { useQuery } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { query } from "@/api/client"
import { FitLine } from "@/components/Fit"
import { CalendarName } from "@/components/fr/CalendarName"
import { Icon, Menu, Seg, Switch } from "@/components/fr/controls"
import { useItem, useSettings } from "@/hooks/queries"
import { categoryPaint, newEventTargets } from "@/lib/calendars"
import { useCalendars, useMacCalendars } from "@/settings/Calendars"
import { useWhatIf, whatIf } from "@/whatif/store"
import { useCommand } from "@/hooks/useCommand"
import { placeEvent } from "@/hooks/useDrop"
import { PIGMENTS, pigment, UNMARKED } from "@/lib/pigments"
import { addDays, fromMin, toMin } from "@/lib/time"
import { useLook } from "@/theme/LookProvider"
import { alertSwitched, allOf, changedOf, refreshedDraft, restaged, saidTimes, withAllDay, withEnd } from "./eventDraft"
import { CUSTOM, dayOf, daysIn, LETTERS, movedRule, onDays, RRULE_DAYS, repeatChoices, sayRepeat, splitCount, withCount } from "./repeats"
import { EndsChoice, endOf } from "./EndsChoice"
import { type EventDraft, useShell } from "./ShellContext"
import { useSeriesRow } from "@/settings/Repeating"
import { TimeInput } from "@/components/fr/TimeInput"
import { keyWords, useOnLinux } from "@/host"
import { alertQuick, firstAlert, isQuick, otherAlerts } from "./alerts"

export { draftAt, draftOf } from "./eventDraft"

/** Whether a title has these words in it, as words: "gym" is in "Gym with Sam", "pe" isn't in "Open". */
export function hasWords(title: string, words: string): boolean {
  const escaped = words.trim().toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
  return !!escaped && new RegExp(`(?<![\\w])${escaped}(?![\\w])`).test(title.toLowerCase())
}

/** Do I have time for this? A new event, or one moved: what it would make late. One you marked optional ("Gym is
 * optional", "Climbing club only if I'm ahead"): whether you have time to go, as an event over its time would. */
function EventFit({ draft, onTime }: { draft: EventDraft; onTime: (start: string, end: string) => void }) {
  const trying = useWhatIf().on // What if says what it costs, in its own panel
  const saved = useItem(trying || (draft.id ?? 0) < 0 ? null : draft.id).data?.item
  const rules = (useSettings().data as { rules?: { type: string; enabled?: boolean; params?: { titles?: string[] } }[] } | undefined)?.rules ?? []
  if (trying || draft.allDay || !draft.title.trim() || toMin(draft.end) <= toMin(draft.start)) return null
  const optional = rules.some((r) => r.type === "skippable" && r.enabled !== false && (r.params?.titles ?? []).some((t) => hasWords(draft.title, t)))
  const times = { start: draft.start, end: draft.end }
  const moved = saved && (saved.start !== draft.start || saved.end !== draft.end)
  const check =
    draft.id === null
      ? { label: "Do I have time for this?", command: "add" as const, input: { title: draft.title.trim(), when: "fixed", ...times, ...(draft.every ? { every: draft.every } : {}) } } // all its times
      : moved
        ? { label: "Moved here", command: "edit" as const, input: { id: draft.id, ...times } }
        : optional
          ? { label: "Do I have time to go?", command: "add" as const, input: { title: `Going to ${draft.title.trim()}`, when: "fixed", ...times } }
          : null
  if (!check) return null
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span className="fr-eyebrow">{check.label}</span>
      <FitLine command={check.command} input={check.input} onTime={onTime} />
    </div>
  )
}

/** The event open in the drawer. Each opening is its own pane (keyed by `draft.opened`): what an earlier one was
 * asking or sending isn't this one's. */
export function EventPane({ draft }: { draft: EventDraft }) {
  const linux = useOnLinux()
  const { setEvent, closeEvent, today } = useShell()
  const { light } = useLook()
  const add = useCommand("add", { label: () => `Added ${draft.title || "the event"}`, optimistic: (c, input) => placeEvent(c, input, standIn()) })
  const edit = useCommand("edit", { label: () => `Saved ${draft.title}`, optimistic: placeEvent })
  const drop = useCommand("drop", { label: () => `Deleted ${draft.title}` })
  const skip = useCommand("skip", { label: () => "Deleted this one" })
  const deleteSeries = useCommand("series_delete", { label: (o) => o.result.message ?? "Deleted" })
  const repeat = useCommand("repeat", { label: (o) => `Repeats ${o.result.description.replace(/^Every/, "every")}` })
  const pattern = useSeriesPattern(draft.seriesId)
  const { rule: seriesRule, external } = useSeriesRule(draft.seriesId)
  const reshape = useCommand("series_edit", { label: (o) => `Repeats ${o.result.description.replace(/^Every/, "every")} from then on` })
  // A repeat's pattern changed here (8 Nov: everything about a repeat in its editor): from this time on, never this one
  // (its end is saved by itself, at once: SeriesEnds)
  const newPattern = draft.seriesId !== null && draft.every !== null && splitCount(draft.every).base !== (seriesRule ? splitCount(`rrule:${seriesRule}`).base : null)
  const [asking, setAsking] = useState(false)
  const [where, setWhere] = useState(false) // From this one on, for a calendar's own repeat: there too, or only here
  const asksWhere = !!draft.calendarRepeat && draft.savesToCalendar
  const [which, setWhich] = useState(false) // saving a change to a repeat: this time, or this and later (8 Nov)
  const title = useRef<HTMLInputElement>(null)
  const set = (change: Partial<EventDraft>) => setEvent({ ...draft, ...change })
  const isNew = draft.id === null
  // An event a change in What if made. When it's all that change made, or the panel's pencil opened it, saving puts the
  // change another way and Take out takes it out (`staged`). One time of a repeat it made is asked about like any other
  // repeat's, and what you choose is tried as a change of its own (24 Dec, the audit).
  const w = useWhatIf()
  const known = useSeriesRow(draft.seriesId) // a repeat that's saved; one only being tried isn't listed
  const madeIt = w.on ? (whatIf.madeBy(draft.id) ?? (draft.seriesId !== null && !known ? whatIf.touchedBy(draft.id) : null)) : null
  const staged = w.on ? whatIf.ownOf(draft.id) : null
  const whole = staged !== null && (draft.seriesId !== null || !!(w.changes[staged].input as { every?: string }).every)
  useEffect(() => {
    if (isNew) title.current?.focus()
  }, [isNew])
  // A change to this draft, for as long as it's the one open: an answer that comes after another was opened isn't about
  // that one (23 Dec, the audit: it closed the event opened meanwhile, with what was typed in it).
  const mine = (change: (now: EventDraft) => EventDraft | null) => setEvent((now) => (now?.opened === draft.opened ? change(now) : now))
  const sending = useRef(false) // ⌘↩ and a click, or two clicks, make one event
  // The event changed elsewhere while it's open: read since it was opened, as what's kept from before may be older.
  const since = useRef(Date.now())
  const saved = useItem(w.on || (draft.id ?? 0) < 0 ? null : draft.id)
  const fresh = saved.dataUpdatedAt > since.current ? saved.data?.item : undefined
  useEffect(() => {
    // not while saving: what's shown then is this draft's own, taken back if it's refused
    if (fresh && !sending.current) setEvent((now) => (now?.id === fresh.id ? refreshedDraft(now, fresh) : now))
  }, [fresh, setEvent])
  const day = draft.start.slice(0, 10)
  const lastDay = draft.allDay ? addDays(draft.end.slice(0, 10), -1) : day
  // Where a new event is saved (26 Oct: they stayed only in Friday, and wore no color): your choice here, else
  // Settings' "New events go to". It wears that calendar's color until a category or a color of its own says else.
  const settings = useSettings().data as { gcal?: { new_events_to?: string | null }; categories?: { categories?: { color: string; pattern: string }[] }; calendar_look?: { colors?: Record<string, string> } } | undefined
  // Google's calendars and the Mac's, each once, the way Friday reads it (lib/calendars.ts): your Gmail calendar comes
  // in through the Mac, so a new event goes there through the Mac app (27 Oct).
  // each in the color you gave it in Settings, as its events wear it (the phone's list too: moving.calendar_targets)
  const chosen = settings?.calendar_look?.colors ?? {}
  const writable = newEventTargets(useCalendars().data ?? [], useMacCalendars().data ?? []).map((c) => ({ ...c, color: chosen[c.name] ?? c.color }))
  const accounts = new Set(writable.map((c) => c.account)).size
  // An event you have can move to another calendar: one only in Friday, or on a calendar Friday writes to (and not a
  // calendar's own repeat, which moves in its calendar). The same list as a new event's.
  const here = writable.find((c) => c.name === draft.calendar)
  const move = useCommand("event_calendar", { label: (o) => o.result.message })
  const saveTo = draft.saveTo ?? settings?.gcal?.new_events_to ?? ""
  const savingTo = writable.find((c) => c.id === saveTo)
  const auto = draft.auto ?? (isNew && savingTo?.color ? { color: savingTo.color, from: savingTo.name } : undefined)
  // What it wears the moment it's saved: its category's paint, else the calendar it's going to.
  const standIn = () => ({ category_color: categoryPaint(draft.title, settings?.categories?.categories ?? []), calendar_color: savingTo?.color ?? null })
  const autoName = auto?.color ? `${PIGMENTS.find((p) => p.id === auto?.color)?.name ?? auto.color}, ${auto.from}` : `Unmarked, ${auto?.from ?? "no category matches"}`
  const valid = draft.title.trim() !== "" && (draft.allDay ? lastDay >= day : toMin(draft.end) > toMin(draft.start))
  // What its calendar has of it that another service's can't take along ("Its 3 guests and video call stay behind"),
  // said under each of those before you pick one (24 Dec, the user's answer)
  const behind = saved.data?.stays_behind ?? undefined
  const staysBehind = (calendar: string) => (saved.data?.whole_to?.includes(calendar) ? undefined : behind)
  const close = () => closeEvent(draft.opened)
  // A calendar's own repeat changes there: this time only, never asked (review, 8 Nov)
  const repeating = !isNew && draft.seriesId !== null && staged === null && !external
  const movable = !isNew && draft.id != null && madeIt === null && !external && (!draft.calendar || (!!here && !!draft.savesToCalendar))
  // `scope`: for a repeat, this time only or this one and every later one (8 Nov: "ask on save"); asked first.
  const save = async (scope?: "one" | "later") => {
    if (!valid || sending.current) return
    const changed = changedOf(draft)
    const toRepeat = !isNew && !!draft.every && draft.seriesId === null // one you made once, made to repeat here
    if (!isNew && staged === null && !toRepeat && !newPattern && !Object.keys(changed).length) return close()
    if (repeating && !scope) return setWhich(true)
    sending.current = true
    try {
      if (staged !== null) {
        const first = w.made[staged]?.[0] // the pencil opens it by the change's place, not by its number
        const made = first === undefined ? undefined : w.answer?.out.changes.find((c) => c.created?.includes(first))
        whatIf.replace(staged, restaged(w.changes[staged].input as Record<string, unknown>, draft, made))
        return close()
      }
      // An event you made once can be made to repeat here too, from its own date and time (`repeat`).
      if (toRepeat) {
        const kept = !Object.keys(changed).length || (await edit({ id: draft.id as number, ...changed }))
        if (kept && (await repeat({ id: draft.id as number, every: draft.every as string }))) close()
        return
      }
      const later = scope === "later" ? { from_date: (draft.was?.start ?? draft.start).slice(0, 10) } : {}
      if (scope === "later" && newPattern && draft.seriesId !== null && draft.every) {
        // one command: the new pattern with what else you changed, from this one on (an edit first split it twice, 8
        // Nov); this one's own time or name, moved or renamed alone, isn't every later one's
        if (await reshape({ id: draft.seriesId, every: draft.every, ...changed, ...later })) close()
        return
      }
      const done = isNew
        ? await add({ ...allOf(draft), title: draft.title.trim(), when: "fixed", ...(draft.saveTo !== undefined ? { calendar: savingTo ? saveTo : "" } : {}), ...(draft.every ? { every: draft.every } : {}) })
        : await edit({ id: draft.id as number, ...changed, ...later })
      if (done) close()
    } finally {
      sending.current = false
    }
  }
  const remove = async (how: "one" | "all" | "calendar") => {
    if (draft.id === null || sending.current) return
    if (staged !== null) return (whatIf.remove(staged), close())
    // never `series_delete`: the number a tried repeat has is only the try's, so the change that made it goes instead
    if (how !== "one" && madeIt !== null) return (whatIf.remove(madeIt), close())
    // "From this one on": this time and every one after it; the ones before stay (1 Dec, the user); "calendar": on its
    // calendar too, for a calendar's own repeat (6 Dec, "Ask each time")
    sending.current = true // two clicks delete it once
    try {
      const done = how !== "one" && draft.seriesId !== null ? await deleteSeries({ id: draft.seriesId, from_id: draft.id, ...(how === "calendar" ? { from_calendar: true } : {}) }) : draft.seriesId !== null ? await skip({ id: draft.id }) : await drop({ id: draft.id })
      if (done) close()
    } finally {
      sending.current = false
    }
  }
  // Times are kept as local wall time; moving the date keeps the times, moving the start keeps the length.
  const setDay = (next: string) => {
    if (!next) return
    const length = toMin(draft.end) - toMin(draft.start)
    const start = `${next}T${draft.start.slice(11, 16)}`
    set({ start, end: fromMin(toMin(start) + length), every: movedRule(draft.every, draft.start, start) })
  }
  const setStart = (time: string) => {
    if (!time) return
    const length = toMin(draft.end) - toMin(draft.start)
    const start = `${day}T${time}`
    set({ start, end: fromMin(toMin(start) + length) })
  }
  const setEnd = (time: string) => {
    if (!time) return
    set(withEnd(draft, time))
  }
  const setAllDay = (on: boolean) => set({ ...withAllDay(draft, on), ...alertSwitched(draft, on) })
  const alert = draft.alert === undefined ? firstAlert(draft.allDay) : draft.alert
  return (
    <div className="fr-scroll-column"
      onKeyDown={(e) => {
        if (e.key === "Escape") (e.stopPropagation(), asking ? (setAsking(false), setWhere(false)) : which ? setWhich(false) : close()) // the "which ones?" first
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) save()
      }}
      style={{ display: "flex", flexDirection: "column", gap: 14, minHeight: 0, overflowY: "auto", overflowX: "hidden", paddingBottom: 24 }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8, height: 32 }}>
        <span className="fr-h" style={{ fontSize: 20, lineHeight: 1, flex: 1 }}>
          {isNew ? "New event" : staged !== null ? "Tried event" : "Event"}
        </span>
        <button className="btn btn-icon btn-ghost" onClick={close} aria-label="Close" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
          <Icon name="x" />
        </button>
      </div>
      {draft.calendar && (
        <span className="fr-kicker" style={{ display: "flex", gap: 6, alignItems: "center", marginTop: -6 }}>
          <Icon name={draft.savesToCalendar ? "cloud-check" : "lock-simple"} size={13} />
          {draft.savesToCalendar ? `From ${draft.calendar}; changes are saved there too.` : `From ${draft.calendar}, which Friday doesn't change: edits stay here until the calendar changes it.`}
        </span>
      )}
      <input
        ref={title}
        className="input"
        value={draft.title}
        onChange={(e) => set({ title: e.target.value })}
        onKeyDown={(e) => e.key === "Enter" && !e.metaKey && !e.ctrlKey && save()}
        placeholder="Title"
        aria-label="Title"
        style={{ fontSize: 16, fontWeight: 500 }}
      />
      <Row label="All day">
        <Switch on={draft.allDay} onToggle={() => setAllDay(!draft.allDay)} label="All day" />
      </Row>
      <Row label={draft.allDay ? "From" : "Day"}>
        <input className="input tnum" type="date" value={day} onChange={(e) => setDay(e.target.value)} aria-label="Day" style={field} />
      </Row>
      {draft.allDay ? (
        <Row label="To">
          <input
            className="input tnum"
            type="date"
            value={lastDay}
            min={day}
            onChange={(e) => e.target.value && set({ end: `${addDays(e.target.value, 1)}T00:00` })}
            aria-label="Last day"
            style={field}
          />
          {lastDay < day && <span style={{ gridColumn: 2, fontSize: 12, color: "var(--fr-warn)" }}>Its last day is before its first</span>}
        </Row>
      ) : (
        <Row label="Time">
          <span style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center", minWidth: 0 }}>
            <TimeInput className="input tnum" step={300} value={draft.start.slice(11, 16)} onChange={setStart} label="Starts" style={field} />
            <span style={{ color: "var(--color-neutral-500)" }}>–</span>
            <TimeInput className="input tnum" step={300} value={draft.end.slice(11, 16)} onChange={setEnd} label="Ends" expect={{ after: draft.start.slice(11, 16) }} style={field} />
          </span>
        </Row>
      )}
      <span className="tnum fr-kicker" style={{ marginTop: -6 }}>
        {saidTimes(draft)}
        {draft.every ? ` · ${sayRepeat(draft.every, draft.start).replace(/^Every/, "every")}` : ""}
      </span>
      {isNew || (draft.seriesId === null && !draft.calendar && staged === null) ? (
        <>
          <Row label="Repeats">
            <RepeatChoice every={draft.every} start={draft.start} onChange={(every) => set({ every })} />
          </Row>
          {draft.every && (
            <Row label="Ends">
              {/* a new repeat's end goes with its rule (4 Dec: a repeating event's stop date) */}
              <EndsChoice
                end={{ last: splitCount(draft.every).until, times: splitCount(draft.every).count }}
                today={today}
                first={draft.start}
                onPick={(end) => set({ every: withCount(splitCount(draft.every ?? "").base, end.times, end.last) })}
              />
            </Row>
          )}
        </>
      ) : whole ? (
        <span style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)" }}>
          <Icon name="repeat" size={13} />
          Changes every time of it.
        </span>
      ) : draft.seriesId !== null ? (
        <>
          {!draft.calendar && seriesRule && (
            <Row label="Repeats">
              <RepeatChoice every={draft.every ?? `rrule:${seriesRule}`} start={draft.start} onChange={(every) => set({ every })} repeats />
            </Row>
          )}
          {/* a new pattern picked and not saved yet ends then too: it was saved with the end from before (24 Dec, the audit) */}
          <SeriesEnds seriesId={draft.seriesId} calendar={draft.calendar} saves={draft.savesToCalendar} onPick={(e) => mine((now) => (now.every ? { ...now, every: withCount(splitCount(now.every).base, e.times, e.last) } : now))} />
          <span style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)" }}>
            <Icon name="repeat" size={13} />
            {external ? `${pattern ? `Repeats ${pattern.replace(/^Every/, "every")} in` : "Repeats in"} ${draft.calendar ?? "your calendar"}: changes here are to this time only.` : "Saving asks: this time, or this and later."}
          </span>
        </>
      ) : draft.calendar ? (
        <span style={{ fontSize: 12, color: "var(--color-neutral-500)" }}>To repeat it, make it repeat in {draft.calendar}.</span>
      ) : null}
      <EventFit draft={draft} onTime={(start, end) => set({ start, end, every: movedRule(draft.every, draft.start, start) })} />
      {!isNew && madeIt === null && <WorkMayTake title={(draft.was?.title ?? draft.title).trim()} allDay={draft.allDay} />}
      <Row label="Where">
        {/* Where it is (27 Oct): the calendar's, read with it, and saved back with it when it saves there. */}
        <input className="input" value={draft.location} onChange={(e) => set({ location: e.target.value })} placeholder="Add a place" aria-label="Where" style={{ ...field, maxWidth: 260 }} />
      </Row>
      <Row label="Calendar">
        {isNew ? (
          <Menu
            label="Calendar"
            value={savingTo ? saveTo : ""}
            onPick={(id) => set({ saveTo: id })}
            options={[
              { value: "", label: <CalendarName name="Only Friday" light={light} hollow />, hint: "Not saved to a calendar" },
              ...writable.map((c) => ({ value: c.id, label: <CalendarName name={c.name} color={c.color} light={light} />, hint: accounts > 1 && c.account && c.account !== c.name ? c.account : undefined })),
            ]}
          />
        ) : movable ? (
          // An event moved to another calendar, as Calendar's Calendar row moves it (11 Dec, the user: "there is no way
          // to easily change the clanedar of an event in friday"): the event itself, not a copy.
          <Menu
            label="Calendar"
            value={here?.id ?? ""}
            onPick={(id) => {
              if (id === (here?.id ?? "") || draft.id == null) return
              const to = writable.find((c) => c.id === id)
              set({ calendar: to?.name ?? null, savesToCalendar: !!to })
              // refused (its calendar is gone, or only read now): it's where it was, and Friday said why
              move({ id: draft.id, calendar: id }).then((done) => done || mine((now) => ({ ...now, calendar: draft.calendar, savesToCalendar: draft.savesToCalendar })))
            }}
            options={[
              { value: "", label: <CalendarName name="Only Friday" light={light} hollow />, hint: "Taken off its calendar, kept here", note: behind },
              ...writable.map((c) => ({ value: c.id, label: <CalendarName name={c.name} color={c.color} light={light} />, hint: accounts > 1 && c.account && c.account !== c.name ? c.account : undefined, note: staysBehind(c.id) })),
            ]}
          />
        ) : (
          <span style={{ fontSize: 13, color: "var(--color-neutral-300)" }} title={external ? "It repeats in its calendar: change its calendar there" : draft.calendar && !draft.savesToCalendar ? "Changes here stay in Friday: switch on “Save changes” for this calendar in Settings → Calendars" : undefined}>
            {draft.calendar ?? "Only Friday"}
            {draft.calendar && !draft.savesToCalendar && <span style={{ color: "var(--color-neutral-500)" }}> · changes stay in Friday</span>}
            {external && <span style={{ color: "var(--color-neutral-500)" }}> · its repeat's calendar is changed there</span>}
          </span>
        )}
      </Row>
      <Row label="Alert">
        {/* Its alert, set only here, as in Apple's Calendar (21 Dec, approved: UI/goals-4-2/notifications.html). */}
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
          <Seg
            label="Alert"
            size="small"
            options={alertQuick(draft.allDay)}
            value={isQuick(alert, draft.allDay) ? (alert === null ? "none" : String(alert)) : "other"}
            onPick={(v) => {
              if (v !== "other") return set({ alert: v === "none" ? null : Number(v) })
              if (isQuick(alert, draft.allDay)) set({ alert: draft.allDay ? 2340 : 15 }) // Other… starts at its list's usual one
            }}
          />
          {!isQuick(alert, draft.allDay) && <Menu label="Alert time" value={String(alert)} onPick={(v) => set({ alert: Number(v) })} options={otherAlerts(alert, draft.allDay)} />}
        </div>
      </Row>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-eyebrow">Color</span>
        {/* Chroma's picker: rounded squares that wrap, Automatic first, the choice named underneath. */}
        <div role="radiogroup" aria-label="Color" style={{ display: "grid", gridTemplateColumns: "repeat(6, 24px)", gap: 8, padding: 3 }}>
          <button
            className="fr-plain"
            role="radio"
            onClick={() => set({ color: null })}
            title={`Automatic: ${autoName}`}
            aria-label="Automatic"
            aria-checked={draft.color === null}
            style={{ ...swatch, background: pigment(auto?.color, light) ?? UNMARKED, boxShadow: ring(draft.color === null), display: "grid", placeItems: "center" }}
          >
            <span style={{ fontSize: 11, fontWeight: 700, color: "#fff", lineHeight: 1 }}>A</span>
          </button>
          {PIGMENTS.map((p) => (
            <button key={p.id} className="fr-plain" role="radio" onClick={() => set({ color: p.id })} title={p.name} aria-label={p.name} aria-checked={draft.color === p.id} style={{ ...swatch, background: pigment(p.id, light) ?? undefined, boxShadow: ring(draft.color === p.id) }} />
          ))}
        </div>
        <span className="fr-kicker">{draft.color ? (PIGMENTS.find((p) => p.id === draft.color)?.name ?? draft.color) : `Automatic: ${autoName}`}</span>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-eyebrow">Notes</span>
        <textarea className="input" value={draft.notes} onChange={(e) => set({ notes: e.target.value })} aria-label="Notes" style={{ minHeight: 70, fontSize: 13 }} />
        {/* "changes are saved there too", at the top, isn't so of these (23 Dec, the audit) */}
        {!isNew && draft.calendar && draft.savesToCalendar && <span className="fr-kicker">Notes stay in Friday.</span>}
      </div>
      {which ? (
        <div role="group" aria-label="Change which times" style={{ display: "flex", flexDirection: "column", gap: 8, padding: 10, borderRadius: 8, border: "1px solid var(--color-border)" }}>
          <span style={{ fontSize: 13, fontWeight: 500 }}>Change which times of {draft.title.trim() || "it"}?</span>
          <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className="btn btn-primary" onClick={() => save("one")} autoFocus={!newPattern} disabled={newPattern} title={newPattern ? "A new way of repeating changes this time and the later ones" : undefined}>
              This time only
            </button>
            <button className="btn btn-secondary" onClick={() => save("later")}>
              This and later times
            </button>
            <button className="btn btn-ghost" onClick={() => setWhich(false)}>
              Back
            </button>
          </span>
        </div>
      ) : null}
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", ...(which ? { display: "none" } : {}) }}>
        <button className="btn btn-primary" onClick={() => save()} disabled={!valid}>
          <Icon name="check" />
          {isNew ? "Add" : staged !== null ? "Update" : "Save"}
        </button>
        <button className="btn btn-secondary" onClick={close}>
          Cancel
        </button>
        {!isNew &&
          (asking && where ? (
            <span style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }} role="group" aria-label="Delete it from your calendar too?">
              <span style={{ fontSize: 12, color: "var(--color-neutral-300)" }}>Delete it from {draft.calendar ?? "your calendar"} too?</span>
              <button className="btn btn-ghost" onClick={() => remove("all")} title="It stays on your calendar; Friday stops showing it">
                Only in Friday
              </button>
              <button className="btn btn-ghost" onClick={() => remove("calendar")} title={`Deleted from ${draft.calendar ?? "your calendar"} too, from this one on`} style={{ color: "var(--fr-due)" }}>
                On your calendar too
              </button>
            </span>
          ) : asking ? (
            <span style={{ marginLeft: "auto", display: "flex", gap: 6 }}>
              <button className="btn btn-ghost" onClick={() => remove("one")}>
                Just this one
              </button>
              <button className="btn btn-ghost" onClick={() => (asksWhere ? setWhere(true) : remove("all"))} style={{ color: "var(--fr-due)" }} title={madeIt !== null ? "Takes what you tried out of What if, every time of it" : undefined}>
                {madeIt !== null ? "The whole change" : "From this one on"}
              </button>
            </span>
          ) : (
            <button className="btn btn-ghost" onClick={() => (draft.seriesId !== null && staged === null ? setAsking(true) : remove("one"))} style={{ marginLeft: "auto", color: "var(--fr-due)" }}>
              <Icon name={staged !== null ? "x" : "trash"} />
              {staged !== null ? "Take out" : "Delete"}
            </button>
          ))}
      </div>
      <span className="fr-kicker">{keyWords("⌘↩", linux)} saves · Esc closes</span>
    </div>
  )
}

/** A labeled line of the drawer; `stack`: the label above, for a control that needs the drawer's whole width. */
function Row({ label, children, stack }: { label: string; children: React.ReactNode; stack?: boolean }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: stack ? "minmax(0,1fr)" : "64px minmax(0,1fr)", gap: stack ? 6 : 10, alignItems: "center" }}>
      <span className="fr-eyebrow">{label}</span>
      {children}
    </div>
  )
}

const field = { minHeight: 0, padding: "4px 6px", fontSize: 13, width: "auto", maxWidth: "100%" }
const swatch = { width: 24, height: 24, borderRadius: 4, flex: "none" } as const
const ring = (on: boolean) => (on ? "0 0 0 2px var(--color-surface), 0 0 0 3.5px color-mix(in srgb, var(--color-text) 75%, transparent)" : "none")

/** How a repeating event repeats, in words ("every Friday"), from Settings → Repeating's list. */
/** How a repeat repeats, as its rule (`FREQ=WEEKLY;BYDAY=MO`), for its editor's Repeats; null for one a calendar
 * repeats, whose times are the calendar's to change. */
export function useSeriesRule(seriesId: number | null | undefined): { rule: string | null; external: boolean } {
  const series = useQuery({ queryKey: ["series_list"], queryFn: () => query("series_list"), enabled: seriesId != null }).data
  const row = series?.find((r) => r.id === seriesId)
  return { rule: row && !row.external ? row.rule || null : null, external: !!row?.external }
}

export function useSeriesPattern(seriesId: number | null | undefined): string | null {
  const series = useQuery({ queryKey: ["series_list"], queryFn: () => query("series_list"), enabled: seriesId != null }).data
  return series?.find((r) => r.id === seriesId)?.pattern ?? null
}

/** A saved repeat's Ends: changed at once for the whole repeat (`series_end`), not a time's edit saved with the rest.
 * A calendar's own repeat stops in Friday from that day. */
function SeriesEnds({ seriesId, calendar, saves, onPick }: { seriesId: number; calendar: string | null; saves: boolean; onPick: (end: { last: string | null; times: number | null }) => void }) {
  const { today } = useShell()
  const row = useSeriesRow(seriesId)
  const end = useCommand("series_end", { label: (o) => `${row?.title ?? "It"} repeats ${o.result.description.replace(/^Every/, "every")}` })
  if (!row) return null
  return (
    <>
      <Row label="Ends">
        <EndsChoice
          end={endOf(row)}
          left={row.left}
          today={today}
          next={row.next}
          onPick={(e) => (onPick(e), void end({ id: seriesId, last: e.last, times: e.times }).then((done) => done || onPick(endOf(row))))} // refused: the end it had
        />
      </Row>
      {/* a calendar's own repeat: its end saved there too where Friday saves changes (4 Dec), else Friday's only */}
      {row.external && (
        <span className="fr-kicker">
          {saves && calendar
            ? `Ends is for every time, and is saved to ${calendar} too.`
            : `Ends is for every time: Friday stops showing it after that day${calendar ? `, while ${calendar} still repeats it` : ""}.`}
        </span>
      )}
    </>
  )
}

/** Repeats: the choices with the event's own day, "Certain days…" with a button a day, and how many times. One that
 * `repeats` already isn't offered "Doesn't repeat" (24 Dec, the audit: picked, it changed nothing): Ends and Delete do
 * that. */
function RepeatChoice({ every, start, onChange, repeats = false }: { every: string | null; start: string; onChange: (every: string | null) => void; repeats?: boolean }) {
  const choices = repeatChoices(start).filter((c) => c.value || !repeats)
  const { base, count, until } = splitCount(every ?? "")
  const known = choices.some((c) => c.value === base)
  const [custom, setCustom] = useState(!!every && !known && daysIn(base) !== null)
  // A rule from before (the old list's "Every week") is shown in words rather than as nothing.
  const other = every && !known && daysIn(base) === null ? [{ value: base, label: sayRepeat(base, start) }] : []
  const options = [...choices, ...other, { value: CUSTOM, label: "Certain days…" }]
  const days = daysIn(base) ?? [dayOf(start)]
  return (
    <span style={{ display: "flex", flexDirection: "column", gap: 8, minWidth: 0 }}>
      <Menu
        options={options}
        value={custom ? CUSTOM : every ? base : ""}
        onPick={(v) => {
          setCustom(v === CUSTOM)
          onChange(v === CUSTOM ? withCount(onDays(days), count, until) : v ? withCount(v, count, until) : null)
        }}
        label="Repeats"
      />
      {custom && (
        <span role="group" aria-label="On these days" style={{ display: "flex", gap: 4 }}>
          {LETTERS.map((letter, d) => {
            const on = days.includes(d)
            return (
              <button
                key={d}
                type="button"
                aria-pressed={on}
                aria-label={RRULE_DAYS[d]}
                onClick={() => {
                  const next = on ? days.filter((x) => x !== d) : [...days, d]
                  if (next.length) onChange(withCount(onDays(next), count, until))
                }}
                style={{ width: 28, height: 28, border: 0, borderRadius: "50%", font: "inherit", fontSize: 12, cursor: "pointer", background: on ? "var(--color-accent)" : "transparent", color: on ? "var(--fr-ink)" : "var(--color-text)", boxShadow: on ? "none" : "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 12%, transparent)" }}
              >
                {letter}
              </button>
            )
          })}
        </span>
      )}
    </span>
  )
}

const MODES = [
  { value: "kept", label: "No" },
  { value: "optional", label: "If work needs it" },
  { value: "ahead", label: "If I'm ahead" },
] as const

/** Whether work may take this event's time (8 Nov: everything about an event in its editor, a rule naming it shown
 * and changed here): never, only when work would be late otherwise, or only when you're ahead. A broader rule that
 * still reaches it ("gym is optional" for "Gym with Sam") is said, with the way to it. */
function WorkMayTake({ title, allDay = false }: { title: string; allDay?: boolean }) {
  const navigate = useNavigate()
  const { setEvent } = useShell()
  const mode = useQuery({ queryKey: ["event_mode", title], queryFn: () => query("event_mode", { title }), enabled: !!title && !allDay }).data
  const choose = useCommand("event_optional", { label: (o) => o.result.message ?? "Saved" })
  // a whole-day event never keeps work off its day (it doesn't take its hours), so there's nothing to make optional
  // (27 Nov, a user's notes: a birthday's "No: Work keeps off it" read as no tasks that day)
  if (allDay)
    return (
      <Row label="Optional" stack>
        <span className="fr-kicker">An all-day event doesn't keep work off its day.</span>
      </Row>
    )
  if (!title || !mode) return null
  return (
    <Row label="Optional" stack>
      <span style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 0 }}>
        <Seg options={MODES} value={mode.mode} onPick={(m) => m !== mode.mode && choose({ title, mode: m })} label={`Can work take ${title}'s time?`} size="small" />
        <span className="fr-kicker">
          {mode.mode === "kept" ? "Work keeps off it." : mode.mode === "optional" ? "Friday uses its time only when work would be late otherwise, and says so." : "Friday leaves it free when you're ahead, and plans work there when you're behind."}
          {mode.rule ? ` From your rule “${mode.rule}”.` : ""}
        </span>
        {mode.covered_by.length > 0 && (
          <span className="fr-kicker" style={{ color: "var(--fr-warn)" }}>
            Your rule “{mode.covered_by[0]}” also reaches it.{" "}
            <button className="fr-link" onClick={() => (setEvent(null), navigate("/rules"))} style={{ fontSize: 12 }}>
              Change it in Rules
            </button>
          </span>
        )}
      </span>
    </Row>
  )
}
