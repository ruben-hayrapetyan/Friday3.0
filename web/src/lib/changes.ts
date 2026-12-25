// A full preview's change list, read for people: one summary line and a line per changed item.

import type { Schemas } from "@/api/client"
import { clock, lateBy, startWhen } from "./format"

type Changes = Schemas["ChangeOut"]

// A finish this much later past its due counts as the change's doing (whatif.py NOISE_H)
const LATER_H = 0.25

/** "3 items change · essay 2h late". A preview (late_hours_before given) names only what the change makes later:
 *  18 Nov, Push for today said "edit article draft 11.02 h late", an overdue draft late before and after. */
export function summary(changes: Changes): string {
  const all = [...(changes.added ?? []), ...(changes.removed ?? []), ...(changes.moved ?? [])]
  const ids = new Set(all.map((c) => Number(c.item_id)))
  // item by item: two projects' "Prep" are two, each compared with itself (23 Dec, the audit); by name only from an
  // answer that has no list
  const byName = changes.late_hours_before
  const late = changes.late?.length ? changes.late : Object.entries(changes.late_hours ?? {}).map(([title, hours]) => ({ title, hours, before: byName ? (byName[title] ?? 0) : null }))
  const later = late.filter((x) => x.before == null || x.hours - x.before >= LATER_H)
  const parts = [
    ids.size ? `${ids.size} ${ids.size === 1 ? "item changes" : "items change"}` : "Nothing moves",
    // how late in the words every other place uses (lateBy; 23 Nov, the agreement check: "11.02 h late" here, "11h late"
    // on the To-do row and the Plan page's note)
    later.length ? later.map((x) => `${x.title} ${lateBy(x.hours)} late`).join(", ") : late.length ? "nothing new is late" : "all deadlines met",
  ]
  return parts.join(" · ")
}

interface Line {
  item_id: number // tells two of one name apart
  title: string
  text: string
}

/** What moved, as the first thing that differs (23 Nov, Friday Notes: "HW 12: Sun 19:45 → Sun 19:45" when only a
 * later session or the end had moved): its start, else where its first stretch ends, else its later times. */
function moved(before: string[][], after: string[][], today: string): string {
  const [[from, fromEnd], [to, toEnd]] = [before[0], after[0]]
  if (from !== to) return `${startWhen(from, today)} → ${startWhen(to, today)}`
  if (fromEnd !== toEnd) return `${startWhen(to, today)}, until ${clock(toEnd)} instead of ${clock(fromEnd)}`
  return `${startWhen(to, today)}; its later times move`
}

/** Each item once: where its first block goes, or that it joins or leaves the plan. */
export function lines(changes: Changes, today: string): Line[] {
  const out = new Map<number, Line>()
  for (const m of changes.moved ?? []) {
    const [before, after] = [m.before as string[][], m.after as string[][]]
    const text = after.length ? moved(before, after, today) : "off the plan"
    out.set(Number(m.item_id), { item_id: Number(m.item_id), title: String(m.title), text })
  }
  for (const b of changes.added ?? []) {
    if (!out.has(b.item_id)) out.set(b.item_id, { item_id: b.item_id, title: b.title, text: `new at ${startWhen(b.start, today)}` })
  }
  for (const b of changes.removed ?? []) {
    if (!out.has(b.item_id)) out.set(b.item_id, { item_id: b.item_id, title: b.title, text: "off the plan" })
  }
  return [...out.values()]
}

// What was done, in words, for "What changed" (3 Nov: `changes` had no screen): "you …", "Friday …" or "Canvas …" is said
// before it. Every command that changes the plan is here (tests/commands/test_change_words.py; 23 Dec, the audit: 75 of
// them read "used meal log").
const DID: Record<string, string> = {
  // to-dos
  add: "added something", edit: "changed something", drop: "deleted something", done: "finished something",
  reopen: "opened something again", start: "started a timer", stop: "stopped a timer", log: "logged time",
  progress: "set how much is done", sitting_edit: "changed a timed sitting", sitting_delete: "deleted a timed sitting",
  depend: "made one thing wait for another", undepend: "let something go ahead without waiting", go_on_without: "let to-dos go on without one they waited for",
  archived_restore: "brought back something archived", duplicates_merge: "merged duplicates", undo: "undid something",
  suggestion_accept: "accepted something from the Inbox", apart_say: "said which of two changes to keep", batch_accept: "accepted several things from the Inbox",
  template_apply: "made a project from a template", plate_save: "wrote down what's on your plate", import_personal: "brought in your old lists",
  // where things go
  pin: "pinned a block", unpin: "unpinned a block", shove: "cleared some time", unshove: "gave time back",
  pace: "changed the pace", pace_delete: "deleted a pace", pace_save: "changed a saved pace", day_override: "changed a day's limits",
  resolve: "let a locked block move", other_way_pick: "picked another way to plan", whatif_keep: "kept what you tried in What if",
  // events and repeats
  event_keep: "said whether you're going to an event", event_choice: "said what you'll do in an event's time",
  event_hold: "gave an event's time to a task", event_optional: "said whether work may take an event's time",
  event_calendar: "moved an event to another calendar", calendar_set: "changed which calendars are read",
  skip: "skipped one of a repeat", repeat: "made something repeat", repeats_import: "brought in repeating events",
  repeats_leave_out: "left out a repeating event", series_add: "added a repeat", series_edit: "changed a repeat",
  series_delete: "deleted a repeat", series_end: "set when a repeat ends", series_stop: "stopped a repeat",
  series_resume: "started a repeat again", series_spacing: "spaced out a repeat", materialize: "filled in your repeats",
  // breaks
  vacation_add: "added a break", vacation_edit: "changed a break", vacation_delete: "deleted a break",
  vacation_tick: "ticked something off a break's list", break_suggestion: "answered a suggested break",
  // projects
  project_set: "changed a project", project_archive: "archived a project", project_unarchive: "opened a project again",
  project_delete: "deleted a project", reorder: "reordered a project's steps", step_any_time: "changed when a step can be done",
  step_waits: "changed what a step waits for", ongoing_add: "started an ongoing project",
  ongoing_set: "changed an ongoing project", ongoing_delete: "deleted an ongoing project",
  // the day behind you
  close_day: "closed the day", settle: "settled a past block", review_submit: "reviewed a day", review_task: "answered the Review",
  reviewed: "went over your list",
  // meals, naps and sleep
  meal_start: "started a meal", meal_end: "finished a meal", meal_log: "logged a meal", meal_edit: "changed a meal's times",
  meal_remove: "took a meal away", meal_skip: "skipped a meal", meal_plan: "changed whether a meal is planned",
  meal_use_length: "changed a meal's length", meal_use_time: "changed when a meal is planned", nap_start: "started a nap",
  nap_end: "ended a nap", nap_log: "logged a nap", nap_edit: "changed a nap's times", nap_remove: "took a nap away",
  sleep_mark: "marked your sleep", sleep_mark_edit: "changed a sleep time", sleep_mark_remove: "took a sleep time away",
  // rules, settings and what Friday learned
  rule_add: "added a rule", rule_edit: "changed a rule", rule_set: "changed a rule", rule_remove: "deleted a rule",
  rule_win: "said which rule wins", conflict_resolve: "answered Friday's question", settings_set: "changed a setting",
  setup_save: "saved Setup", area_edit: "changed a tag", kind_remove: "deleted a kind", category_merge: "merged two categories",
  integration_disconnect: "disconnected a service", integration_list_set: "changed which lists are read",
  learn_apply: "took what Friday learned", learn_module: "changed what Friday learns from", learn_order: "changed which kind goes first",
  learn_reset: "reset what Friday learned", proposal_answer: "answered a suggested rule",
  // Friday's own, said by its older name
  sync: "read your calendars",
} // prettier-ignore

// A service's to-do is put in without you: it accepted nothing.
const BY_SERVICE: Record<string, string> = { suggestion_accept: "added something", batch_accept: "added several things" }

/** Who did it, as its sentence starts: you (here, in the command line or on your iPhone), a service or an assistant by
 * its name ("sync:Canvas", "mcp:Claude"), or Friday itself (its jobs, friday.toml). */
function whoOf(actor: unknown): { who: string; after: string; service: boolean } {
  const [kind, name] = String(actor ?? "you").split(/:(.*)/s)
  if (kind === "you" || kind === "cli") return { who: "you", after: "", service: false }
  if (kind === "phone") return { who: "you", after: " on your iPhone", service: false }
  if (name) return { who: name, after: "", service: kind === "sync" }
  return { who: "Friday", after: "", service: false }
}

const listed = (words: string[]) => (words.length === 1 ? words[0] : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`)

/** "After you deleted something and changed a setting." — what led to the plan and who did it, each kind once, in
 * order: "After Friday's nightly run.", "After Canvas added something, and you finished something on your iPhone."
 * (23 Dec, the audit: what a service or the night did was said as yours, or as no one's.) */
export function because(inputs: readonly { actor?: unknown; command?: unknown }[]): string {
  const did = new Map<string, { who: string; after: string; words: string[] }>()
  for (const i of inputs) {
    if (!i.command) continue
    const { who, after, service } = whoOf(i.actor)
    const command = String(i.command)
    const words = (service && BY_SERVICE[command]) || DID[command] || "changed something"
    const theirs = did.get(who + after) ?? { who, after, words: [] }
    if (!theirs.words.includes(words)) theirs.words.push(words)
    did.set(who + after, theirs)
  }
  if (!did.size) return "Friday planned again on its own."
  const said = [...did.values()].map(({ who, after, words }) => {
    // the night closes the day and fills in the repeats: one thing, the nightly run
    const night = who === "Friday" && words.includes(DID.close_day)
    const rest = night ? words.filter((w) => w !== DID.close_day && w !== DID.materialize) : words
    return [...(night ? ["Friday's nightly run"] : []), ...(rest.length ? [`${who} ${listed(rest)}${after}`] : [])]
  }).flat()
  return `After ${said.length === 1 ? said[0] : `${said.slice(0, -1).join(", ")}, and ${said.at(-1)}`}.`
}
