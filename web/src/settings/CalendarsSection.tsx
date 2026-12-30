// Calendars: what counts as busy when Friday plans, the time kept free around
// events (to get there and back), each calendar's pigment and its
// button in the title row (under its Google account's address when there are several), and the categories that color
// events by their titles, with the filter that hides the ones you'd rather not see (office hours).

import { Fragment, useRef, useState } from "react"
import { CalendarName } from "@/components/fr/CalendarName"
import { Chip, Icon, Menu, MenuChoice, Switch, useListKeys, useMenuClose } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { useTogether } from "./together"
import { useSettings } from "@/hooks/queries"
import { whose } from "@/lib/aiName"
import { mergeTargets } from "@/lib/categories"
import { PIGMENTS, pigment } from "@/lib/pigments"
import { useLook } from "@/theme/LookProvider"
import { CalendarChoice, saying } from "./calendarChoice"
import { useAi } from "./AiConnect"
import { Calendars, useCalendarTargets, useCalendars, useCalendarsElsewhere, useMacCalendars } from "./Calendars"
import { accountName, useGoogleAccess } from "./GoogleConnect"
import { IN_PAGE, IN_THE_APP } from "@/api/wire"
import { computerWords, keyWords, leftOut, useOnLinux } from "@/host"
import { Field, SectionHead } from "./SettingsPage"

export interface Category {
  name: string
  slug: string
  color: string
  pattern: string
  note?: string | null
}
export interface CategorySettings {
  categories: Category[]
  filter: { label: string; pattern: string; except_: string[] } | null
}
interface Busy {
  count_filtered: boolean
  count_free: boolean
  count_reminders: boolean
  calendars: Record<string, boolean>
}
interface CalendarLook {
  colors: Record<string, string>
  toolbar: string[]
}

type Reading = { id: string; name: string; color?: string | null }

interface Gap {
  before_min: number
  after_min: number
}

const ROOMS = /\b(rooms?|bookings?|reservations?)\b/i
const KINDS = [
  ["class", "Classes"],
  ["meeting", "Meetings"],
  ["exam", "Exams"],
  ["other", "Everything else"],
] as const
const GAPS = [0, 5, 10, 15, 20, 30, 45, 60]
const gapLabel = (m: number) => (m ? `${m} min` : "None")

/** Time kept free of work before and after events, to get there and away: the same for all, or kind by kind. */
function AroundEvents({ kinds, onSave }: { kinds: Record<string, Gap>; onSave: (value: Record<string, Gap>) => void }) {
  const all = KINDS.map(([k]) => kinds[k] ?? { before_min: 0, after_min: 0 })
  const same = all.every((g) => g.before_min === all[0].before_min && g.after_min === all[0].after_min && g.before_min === g.after_min) ? all[0].before_min : null
  const set = (kind: string, side: keyof Gap, minutes: number) => onSave({ [kind]: { ...(kinds[kind] ?? { before_min: 0, after_min: 0 }), [side]: minutes } })
  const options = GAPS.map((m) => ({ value: String(m), label: gapLabel(m) }))
  return (
    <Field name="Time around events" note="Kept free of work around your events, so you have time to get there and back.">
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <span style={{ fontSize: 12, color: "var(--color-neutral-400)", marginRight: 4 }}>Before and after every event</span>
        {[0, 10, 15, 30].map((m) => (
          <Chip key={m} on={same === m} onClick={() => onSave(Object.fromEntries(KINDS.map(([k]) => [k, { before_min: m, after_min: m }])))}>
            {gapLabel(m)}
          </Chip>
        ))}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto auto", gap: "6px 12px", alignItems: "center", maxWidth: 420, paddingTop: 4 }}>
        <span />
        <span className="fr-kicker">Before</span>
        <span className="fr-kicker">After</span>
        {KINDS.map(([k, name], i) => (
          <Fragment key={k}>
            <span style={{ fontSize: 13 }}>{name}</span>
            <Menu options={options} value={String(all[i].before_min)} onPick={(v) => set(k, "before_min", Number(v))} label={`Before ${name.toLowerCase()}`} />
            <Menu options={options} value={String(all[i].after_min)} onPick={(v) => set(k, "after_min", Number(v))} label={`After ${name.toLowerCase()}`} />
          </Fragment>
        ))}
      </div>
    </Field>
  )
}

/** Whether a calendar's events block time: as you said, else all but calendars of room bookings (as the server). */
export const counts = (name: string, busy: Busy) => busy.calendars[name] ?? !ROOMS.test(name)

export function CalendarsSection() {
  const settings = useSettings().data as Record<string, unknown> | undefined
  const linux = useOnLinux()
  const here = useMacCalendars().data ?? [] // the computer's own: the Mac's, or a Linux desktop's where it has them (host.ts)
  const { light } = useLook()
  const save = useCommand("settings_set", { label: () => "Saved" })
  const together = useTogether("settings_set")
  const toCalendar = useCommand("events_to_calendar", { label: (o) => o.result.message ?? "Done" })
  const targets = useCalendarTargets().data ?? []
  const elsewhere = useCalendarsElsewhere().data ?? [] // read by another device of yours, and planned around here too
  const google = (useCalendars().data ?? []).filter((c) => c.on)
  const mac = here.filter((c) => c.on && !google.some((g) => g.name === c.name))
  const reading: Reading[] = [...google, ...mac] // what the plan shows, by name
  const accounts = (useGoogleAccess()?.accounts ?? []).map((a) => a.email)
  const several = accounts.length > 1
  const lost = (c: (typeof google)[number]) => !accounts.includes(c.account ?? "") // listed before its account was known
  const of = (account: string) => google.filter((c) => (c.account ?? "") === account || (account === accounts[0] && lost(c)))
  const others = [...new Set(elsewhere.map((c) => c.device))].map((device): [string, Reading[]] => [`On ${device}`, elsewhere.filter((c) => c.device === device)])
  const groups: [string | null, Reading[]][] = [...(several ? [...accounts.map((a): [string, Reading[]] => [accountName(a), of(a)]), [computerWords("On this Mac", linux), mac] as [string, Reading[]]] : [[null, reading] as [null, Reading[]]]), ...others]
  if (!settings) return null
  const busy = settings.busy as Busy
  const look = settings.calendar_look as CalendarLook
  const setBusy = (change: Partial<Busy>) => save({ key: "busy", value: { ...busy, ...change } })
  const setLook = (change: Partial<CalendarLook>) => save({ key: "calendar_look", value: { ...look, ...change } })
  const filter = (settings.categories as CategorySettings).filter
  const around = <AroundEvents kinds={settings.event_kinds as Record<string, Gap>} onSave={(value) => save({ key: "event_kinds", value })} />
  const categories = <Categories value={settings.categories as CategorySettings} onSave={(value) => save({ key: "categories", value })} />
  const head = <SectionHead title="Calendars" note="What Friday plans around, and how your events look." />
  // a page by itself has no calendars but Friday's own (host.ts), until another device of yours says it has some
  if (IN_PAGE && !elsewhere.length) return [head, around, categories].map((part, i) => <Fragment key={i}>{part}</Fragment>)
  return (
    <>
      {head}
      <Field name="What counts as busy" note="Switch these on to plan around them too. They stay on your calendar either way.">
        <Toggle on={busy.count_reminders} onToggle={() => setBusy({ count_reminders: !busy.count_reminders })} label="Reminders that something is due" hint="“Problem Set 8 due”, “Essay deadline”" />
        <Toggle on={busy.count_free} onToggle={() => setBusy({ count_free: !busy.count_free })} label="Events marked free" hint="Free in their calendar, like a reminder or a hold" />
        <Toggle on={busy.count_filtered} onToggle={() => setBusy({ count_filtered: !busy.count_filtered })} label={filter ? `${filter.label}` : "Events the filter hides"} hint={filter ? "What the categories’ filter hides" : "Set a filter under Categories"} />
      </Field>
      {around}
      <Field name="Your calendars" note={`Plan around each calendar, just show it (work may go over it), or hide it. ${IN_THE_APP ? "Behind the eye, you can still show a hidden one on this iPhone." : keyWords("Hidden ones come back under Show (⌥⌘1–9).", linux)}`}>
        {reading.length + elsewhere.length === 0 ? (
          <span className="fr-kicker">{IN_THE_APP ? "Your calendars appear here once they’re connected in Friday on your Mac." : linux ? "Google’s calendars and this computer’s are listed here once connected (Settings → Integrations). Everything in a calendar link is planned around." : "Your calendars appear here once the Mac app or Google is connected (Settings → Integrations)."}</span>
        ) : (
          groups.map(([label, list]) => (
            <Fragment key={label ?? "all"}>
              {label !== null && list.length > 0 && (
                <span className="fr-kicker" style={{ padding: "10px 0 2px", fontWeight: 500, color: "var(--color-neutral-300)", overflowWrap: "anywhere" }}>
                  {label}
                </span>
              )}
              {list.map((c) => {
                const shown = !look.toolbar.includes(c.name)
                const busyNow = counts(c.name, busy)
                const pick = (to: { shown: boolean; busy: boolean }) => {
                  const toolbar = to.shown ? look.toolbar.filter((n) => n !== c.name) : [...look.toolbar, c.name]
                  const calendars = { ...busy.calendars, [c.name]: to.busy }
                  if (to.shown === shown || to.busy === busyNow) {
                    if (to.shown !== shown) setLook({ toolbar })
                    if (to.busy !== busyNow) setBusy({ calendars })
                    return
                  }
                  // hidden and kept clear are two settings: one choice changing both is one change to undo
                  const both = [{ key: "calendar_look", value: { ...look, toolbar } }, { key: "busy", value: { ...busy, calendars } }]
                  void together(both, to.shown ? `${c.name} shown` : `${c.name} hidden`)
                }
                return (
                  <div key={c.id} className="fr-row" style={{ display: "flex", flexWrap: "wrap", gap: "8px 14px", alignItems: "center", padding: "8px 0" }}>
                    <span style={{ flex: "1 1 180px", display: "flex", flexDirection: "column", minWidth: 0 }}>
                      <span style={{ display: "flex", gap: 8, alignItems: "center", minWidth: 0 }}>
                        <span style={{ width: 10, height: 10, borderRadius: "50%", flex: "none", background: swatchOf(look.colors[c.name] ?? c.color) }} />
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.name}</span>
                      </span>
                      <span className="fr-kicker">
                        {saying(shown, busyNow)}
                        {!shown && (
                          // Hidden and still kept clear: rare, so a link rather than a third switch.
                          <button className="fr-plain fr-link" onClick={() => setBusy({ calendars: { ...busy.calendars, [c.name]: !busyNow } })} style={{ marginLeft: 6 }}>
                            {busyNow ? "Let work go over it" : "Keep work off it anyway"}
                          </button>
                        )}
                      </span>
                    </span>
                    <CalendarChoice name={c.name} shown={shown} busy={busyNow} onPick={pick} />
                    <PigmentMenu value={look.colors[c.name] ?? null} own={c.color ?? null} onPick={(color) => setLook({ colors: color ? { ...look.colors, [c.name]: color } : omit(look.colors, c.name) })} />
                  </div>
                )
              })}
            </Fragment>
          ))
        )}
      </Field>
      {!IN_PAGE && !leftOut("mac-calendars", linux, here.length > 0) && (
        <Field name={computerWords("This Mac’s calendars", linux)} note="Choose which ones Friday reads and whether their events skip the Inbox. Switching one off removes its events until you switch it back on.">
          <Calendars mac />
        </Field>
      )}
      <Field name="New events go to" note="Events you make in Friday are saved here too and take its color. Each event can pick another in its drawer.">
        <Menu
          label="New events go to"
          value={(settings.gcal as { new_events_to?: string | null }).new_events_to ?? ""}
          onPick={(id) => save({ key: "gcal", value: { ...(settings.gcal as object), new_events_to: id || null } })}
          options={[
            { value: "", label: <CalendarName name="Only Friday" light={light} hollow />, hint: "Not saved to a calendar" },
            ...targets.map((t) => ({
              value: t.id,
              label: <CalendarName name={t.name} color={t.color} light={light} />,
              hint: through(t, linux),
            })),
          ]}
        />
        {(settings.gcal as { new_events_to?: string | null }).new_events_to && (
          // Events made before a calendar was chosen here, put on it (3 Nov: `events_to_calendar` had no button)
          <button className="btn btn-secondary" onClick={() => toCalendar({})} title="Events you made in Friday that are still to come and on no calendar yet; ones kept only in Friday and ones from a feed stay as they are" style={{ alignSelf: "flex-start" }}>
            <Icon name="calendar-plus" />
            Put Friday’s events on it
          </button>
        )}
      </Field>
      {categories}
    </>
  )
}

/** Whose a calendar is, and what a new event goes through where that isn't Google. */
function through(t: { name: string; account?: string | null; via: string; device?: string | null }, linux: boolean): string | undefined {
  const whose = t.account && t.account !== t.name ? t.account : null
  if (t.via !== "mac") return whose ? accountName(whose) : undefined
  const by = t.device ? `through ${t.device}` : computerWords("through this Mac", linux)
  return whose ? `${whose}, ${by}` : by[0].toUpperCase() + by.slice(1)
}

function Toggle({ on, onToggle, label, hint }: { on: boolean; onToggle: () => void; label: string; hint: string }) {
  return (
    <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
      <Switch on={on} onToggle={onToggle} label={label} />
      <span style={{ display: "flex", flexDirection: "column" }}>
        <span>{label}</span>
        <span className="fr-kicker">{on ? "Counted as busy" : "Left out"} · {hint}</span>
      </span>
    </div>
  )
}

function swatchOf(id: string | null | undefined): string {
  return pigment(id, true) ?? "color-mix(in srgb, var(--color-text) 25%, transparent)"
}

function omit(colors: Record<string, string>, name: string): Record<string, string> {
  return Object.fromEntries(Object.entries(colors).filter(([k]) => k !== name))
}

/** A pigment from personal's palette, or none; Escape or a press beside it closes the list, as Friday's other menus. */
export function PigmentMenu({ value, onPick, own = null }: { value: string | null; onPick: (id: string | null) => void; own?: string | null }) {
  const { light } = useLook()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLSpanElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const escape = useMenuClose(open, setOpen, box, button)
  const list = useRef<HTMLDivElement>(null)
  const arrows = useListKeys(open, list)
  return (
    <span ref={box} style={{ position: "relative" }} onKeyDown={(e) => (escape(e), arrows(e))}>
      <button ref={button} className="fr-menu-button" onClick={() => setOpen(!open)} aria-haspopup="listbox" aria-expanded={open}>
        <MenuChoice options={[null, ...PIGMENTS.map((p) => p.id)].map((id) => ({ value: id ?? "", label: <Pigment id={id} own={own} light={light} gap={6} /> }))} value={value ?? ""} />
        <Icon name="caret-down" size={12} />
      </button>
      {open && (
        <div ref={list} className="fr-menu-list fr-float" role="listbox" style={{ minWidth: 170 }}>
          {[null, ...PIGMENTS.map((p) => p.id)].map((id) => (
            <button key={id ?? "none"} role="option" aria-selected={id === value} onClick={() => (onPick(id), setOpen(false), button.current?.focus())}>
              <Pigment id={id} own={own} light={light} gap={8} />
            </button>
          ))}
        </div>
      )}
    </span>
  )
}

/** A pigment's swatch and name. None chosen is the calendar's own color when it has one, as its events wear it (27
 * Nov, a user's notes: "No pigment" in Settings, and its events green, the calendar's own green in Google). */
function Pigment({ id, own = null, light, gap }: { id: string | null; own?: string | null; light: boolean; gap: number }) {
  const shown = id ?? own
  const name = PIGMENTS.find((p) => p.id === shown)?.name
  return (
    <span style={{ display: "flex", gap, alignItems: "center" }}>
      <span style={{ width: 10, height: 10, flex: "none", borderRadius: "50%", background: pigment(shown, light) ?? "transparent", boxShadow: "inset 0 0 0 1px var(--fr-rule)" }} />
      {id ? name : name ? `Its own: ${name}` : "No pigment"}
    </span>
  )
}

// Python's way to switch letter case on or off for a part of a pattern, (?-i:…), as the starter categories have it: a
// browser older than 2025's can't read that, and it changes nothing about whether the rest reads.
const CASE_PART = /\(\?-?i:/g

function reads(pattern: string): boolean {
  try {
    new RegExp(pattern.replace(CASE_PART, "(?:"), "i")
    return true
  } catch {
    return false
  }
}

const MARKED = "0 0 0 1px var(--fr-now)"

/** The categories and the filter, saved together. A category's words are optional (31 Oct): an event no one's words
 * find is placed by what it shares with events you know, and Claude, and your choice on its card wins. */
function Categories({ value, onSave }: { value: CategorySettings; onSave: (value: CategorySettings) => Promise<unknown> }) {
  // Yours only while you're changing it, and until it's saved: refused, what you typed stays to correct (23 Dec, the
  // audit: it went back to the saved ones with the error)
  const [mine, setDraft] = useState<CategorySettings | null>(null)
  const draft = mine ?? value
  const saveMine = async () => {
    if (await onSave(draft)) setDraft((now) => (now === mine ? null : now)) // typed meanwhile: that stays
  }
  // One category folded into another, its events and words going with it (3 Nov: `category_merge` had no button)
  const merge = useCommand("category_merge", { label: (o) => o.result.message ?? "Merged" })
  const fold = (name: string, into: string) => {
    setDraft(null) // nothing in it is unsaved, and it still holds the merged one, to be saved again (24 Dec, the audit)
    void merge({ name, into })
  }
  const ai = useAi()
  const changed = JSON.stringify(draft) !== JSON.stringify(value)
  const set = (i: number, change: Partial<Category>) => setDraft({ ...draft, categories: draft.categories.map((c, j) => (j === i ? { ...c, ...change } : c)) })
  const move = (i: number, by: number) => {
    const list = [...draft.categories]
    const [taken] = list.splice(i, 1)
    list.splice(Math.max(0, Math.min(list.length, i + by)), 0, taken)
    setDraft({ ...draft, categories: list })
  }
  // One you didn't change is no reason not to save: Friday reads the patterns, not this page, and says which it can't
  // (23 Dec, the audit: on macOS 14 the starter set's own were marked broken, and nothing about categories could be saved)
  const saved = new Set([...value.categories.map((c) => c.pattern), value.filter?.pattern])
  const broken = (pattern: string) => !saved.has(pattern) && !reads(pattern)
  const unread = draft.categories.find((c) => broken(c.pattern))
  const missing = !draft.categories.every((c) => c.name.trim())
    ? "A category needs a name."
    : unread
      ? `The pattern of ${unread.name} can’t be read.`
      : draft.filter && broken(draft.filter.pattern)
        ? "The filter’s pattern can’t be read."
        : null
  return (
    <Field
      name="Categories"
      note={`Each event goes in the category you pick on its card, else the first whose words are in its title, else ${ai.none ? "the one events like it are in" : `${whose(ai.name)} best guess`}. Words are optional patterns, like “office hours|drop.?in”.`}
    >
      {draft.categories.map((c, i) => (
        <div key={i} className="fr-row fr-cat" style={{ padding: "8px 0" }}>
          <div className="fr-cat-row">
            <input className="input" value={c.name} onChange={(e) => set(i, { name: e.target.value })} aria-label="Category name" style={{ minHeight: 0, padding: "4px 8px", fontSize: 13, boxShadow: c.name.trim() ? undefined : MARKED }} />
            <input className="input fr-mono" value={c.pattern} onChange={(e) => set(i, { pattern: e.target.value })} placeholder="Always when its title has… (optional)" aria-label={`${c.name}: always when its title has`} style={{ minHeight: 0, padding: "4px 8px", fontSize: 12, boxShadow: broken(c.pattern) ? MARKED : undefined }} />
            <PigmentMenu value={c.color} onPick={(id) => id && set(i, { color: id })} />
            <span style={{ display: "flex", alignItems: "center" }}>
              {!changed && mergeTargets(value, c.name).length > 0 && (
                <Menu label={`Merge ${c.name} into`} value="" onPick={(into) => into && fold(c.name, into)} options={[{ value: "", label: "Merge into…" }, ...mergeTargets(value, c.name).map((n) => ({ value: n, label: n }))]} />
              )}
              <button className="btn btn-icon btn-ghost" onClick={() => move(i, -1)} disabled={i === 0} aria-label="Earlier" style={{ width: 26, height: 26 }}>
                <Icon name="arrow-up" size={13} />
              </button>
              <button className="btn btn-icon btn-ghost" onClick={() => move(i, 1)} disabled={i === draft.categories.length - 1} aria-label="Later" style={{ width: 26, height: 26 }}>
                <Icon name="arrow-down" size={13} />
              </button>
              <button className="btn btn-icon btn-ghost" onClick={() => setDraft({ ...draft, categories: draft.categories.filter((_, j) => j !== i) })} aria-label={`Delete ${c.name}`} style={{ width: 26, height: 26, color: "var(--fr-due)" }}>
                <Icon name="trash" size={13} />
              </button>
            </span>
          </div>
        </div>
      ))}
      <button className="btn btn-secondary" onClick={() => setDraft({ ...draft, categories: [...draft.categories, { name: "New category", slug: "", color: "graphite", pattern: "" }] })} style={{ alignSelf: "flex-start" }}>
        <Icon name="plus" />
        Add a category
      </button>
      <div className="fr-cat" style={{ display: "flex", flexDirection: "column", gap: 8, paddingTop: 8 }}>
        <span className="fr-eyebrow">Filter</span>
        {draft.filter ? (
          <div className="fr-cat-row">
            <input className="input" value={draft.filter.label} onChange={(e) => setDraft({ ...draft, filter: { ...draft.filter!, label: e.target.value } })} aria-label="Filter label" style={{ minHeight: 0, padding: "4px 8px", fontSize: 13 }} />
            <input className="input fr-mono" value={draft.filter.pattern} onChange={(e) => setDraft({ ...draft, filter: { ...draft.filter!, pattern: e.target.value } })} aria-label="Filter pattern" style={{ minHeight: 0, padding: "4px 8px", fontSize: 12, boxShadow: broken(draft.filter.pattern) ? MARKED : undefined }} />
            <button className="btn btn-ghost" onClick={() => setDraft({ ...draft, filter: null })} style={{ color: "var(--fr-due)" }}>
              Remove
            </button>
            <span className="fr-kicker" style={{ gridColumn: "1 / -1" }}>
              Never hides:{" "}
              {draft.categories.filter((c) => c.slug).map((c) => (
                <label key={`${c.slug}-${c.name}`} style={{ marginRight: 10, whiteSpace: "nowrap" }}>
                  <input type="checkbox" checked={draft.filter!.except_.includes(c.slug)} onChange={(e) => setDraft({ ...draft, filter: { ...draft.filter!, except_: e.target.checked ? [...draft.filter!.except_, c.slug] : draft.filter!.except_.filter((s) => s !== c.slug) } })} /> {c.name}
                </label>
              ))}
            </span>
          </div>
        ) : (
          <button className="btn btn-secondary" onClick={() => setDraft({ ...draft, filter: { label: "Office hours", pattern: "office hours|drop.?in", except_: [] } })} style={{ alignSelf: "flex-start" }}>
            Add a filter
          </button>
        )}
      </div>
      {changed && (
        <span style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
          <button className="btn btn-primary" onClick={saveMine} disabled={!!missing}>
            Save categories
          </button>
          <button className="btn btn-secondary" onClick={() => setDraft(null)}>
            Undo changes
          </button>
          {missing && (
            <span role="status" style={{ fontSize: 12, color: "var(--fr-due)" }}>
              {missing}
            </span>
          )}
        </span>
      )}
    </Field>
  )
}
