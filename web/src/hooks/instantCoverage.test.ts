// Every action shows at once (17 Dec, the user: "even if there is actually something being done in the backend").
// Read from the source: every command the app sends is shown before Friday answers (in INSTANT, or given `optimistic`
// wherever it's sent), or shown by its page itself, or listed here with why it waits. A new command fails this until
// it's one of those; one listed that's no longer sent, or listed twice, fails it too.
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"

const SRC = join(__dirname, "..")
const files = (dir: string): string[] =>
  readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (name === "node_modules") return []
    return statSync(path).isDirectory() ? files(path) : /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : []
  })

/** Shown at once by the page that sends it, in its own way. */
const SHOWN_BY_PAGE: Record<string, string> = {
  // the Inbox: the card leaves the moment it's answered (onDone, deal, answer), and is back if Friday refuses
  ask_later: "the Inbox card leaves",
  break_suggestion: "the Inbox card leaves",
  conflict_resolve: "the Inbox card leaves",
  duplicates_merge: "the Inbox card leaves",
  not_duplicates: "the Inbox card leaves",
  late_accept: "the Inbox card leaves; from the late dialog, it closes",
  learn_order: "the Inbox card leaves",
  lock_keep: "the Inbox card leaves",
  meal_plan: "the Inbox card leaves",
  meal_use_length: "the Inbox card leaves",
  meal_use_time: "the Inbox card leaves",
  proposal_answer: "the Inbox card leaves",
  repeats_leave_out: "the Inbox card leaves",
  resolve: "the Inbox card leaves",
  review_task: "the Inbox card leaves",
  reviewed: "the Inbox card leaves",
  sleep_skip: "the Inbox card leaves",
  suggestion_accept: "the suggestion is answered at once",
  suggestion_reject: "the suggestion is answered at once",
  // elsewhere
  event_hold: "the card shows the to-do picked (BlockPopover's picked)",
  event_keep: "the card shows the choice (EventChoice's said)",
  event_calendar: "the event pane's draft shows the calendar",
  week_note: "what you typed stays in the box",
  stuck: "the Now bar's switch opens at once",
  other_way_pick: "Other ways draws the way before it's sent (usePick), and takes it off if refused",
}

/** Waits by nature: the result is another service's, or Friday's to work out, or a secret. */
const WAITS: Record<string, string> = {
  ai_key_set: "Friday checks the key works",
  local_model_use: "Friday checks the model runs",
  local_model_cancel: "stops a download under way",
  gmail_app_set: "a secret for Google",
  mail_app_set: "a secret for mail",
  mail_app_forget: "signs out of mail",
  mail_retry: "reads mail again",
  integration_connect: "signs in to another service",
  integration_disconnect: "signs out of another service",
  integration_list_set: "another service's lists",
  integration_set: "another service's settings, checked there",
  integration_sign_in: "signs in to another service",
  sync_now: "reads the calendars and services again",
  source_add: "a feed Friday reads first",
  source_edit: "a feed Friday reads again",
  source_remove: "a feed and what came from it",
  document_add: "Friday reads the document",
  document_retry: "Friday reads the document again",
  token_add: "a new token: its secret shows once made",
  token_remove: "a token revoked",
  phone_pair: "the iPhone link",
  phone_set: "the iPhone link",
  phone_forget: "the iPhone link",
  events_to_calendar: "writes to a calendar",
  repeats_import: "reads a calendar's repeats",
  setup_save: "setup's next step needs Friday's answer",
  terms_accept: "the app opens once the terms are kept",
  rule_add: "Friday reads your words",
  repeat: "Friday works out its times",
  template_apply: "makes a project and opens it: needs its id",
  ongoing_add: "makes an ongoing project and opens it: needs its id",
  template_save: "nothing on screen changes; the toast says it's saved",
  learn_reset: "Friday works out what it learned again",
  review_again: "Friday goes over everything it brought in again",
}

/** Not yet shown at once (18 Dec): to be done, each its own change. */
const NOT_YET: Record<string, string> = {
  add: "a to-do typed in the box, Search or the drawer, and a project's step: the line leaves the box at once, the row comes when Friday has read it (the phone shows it at once); an event's, an exam's prep and a new project's are shown",
  batch_accept: "the Inbox's Accept all from a source",
  suggestion_restore: "the Inbox's restore of a dismissed suggestion",
  archived_restore: "the Inbox's restore of an archived to-do",
  step_any_time: "the Inbox's late decision: they go on without it",
  learn_apply: "the Learning card in Insights (the Inbox's leaves at once)",
  learn_reject: "the Learning card in Insights (the Inbox's leaves at once)",
  learn_module: "the Learning card and Insights' Adjust estimates switch (the Inbox's leaves at once)",
  rule_win: "the Rules page's let it win (the Inbox's leaves at once)",
  compare_answer: "the comparison question in Insights (the Inbox's leaves at once)",
}

function sent(): Map<string, { always: boolean }> {
  const found = new Map<string, { always: boolean }>()
  for (const file of files(SRC)) {
    const text = readFileSync(file, "utf8")
    for (const m of text.matchAll(/useCommand\("([a-z_0-9]+)"/g)) {
      let i = (m.index ?? 0) + m[0].length
      for (let depth = 1; depth && i < text.length; i++) depth += text[i] === "(" ? 1 : text[i] === ")" ? -1 : 0
      const optimistic = text.slice((m.index ?? 0) + m[0].length, i).includes("optimistic")
      const was = found.get(m[1])
      found.set(m[1], { always: (was?.always ?? true) && optimistic })
    }
  }
  return found
}

const instant = new Set([...readFileSync(join(SRC, "hooks/useCommand.ts"), "utf8").matchAll(/^ {2}([a-z_0-9]+): \w+,$/gm)].map((m) => m[1]))

describe("every command shows at once, or says why it waits", () => {
  const commands = sent()

  it("reads the commands the app sends and the instant ones", () => {
    expect(commands.size).toBeGreaterThan(100)
    expect(instant.has("done") && instant.has("drop") && instant.has("settle")).toBe(true)
  })

  it("each is instant, optimistic wherever it's sent, shown by its page, or listed as waiting", () => {
    const unsaid = [...commands]
      .filter(([name, { always }]) => !instant.has(name) && !always && !(name in SHOWN_BY_PAGE) && !(name in WAITS) && !(name in NOT_YET))
      .map(([name]) => name)
    expect(unsaid, "show these at once (now/instant.ts) or list them here, with why").toEqual([])
  })

  it("lists only commands still sent, each once, none of them instant already", () => {
    const listed = [...Object.keys(SHOWN_BY_PAGE), ...Object.keys(WAITS), ...Object.keys(NOT_YET)]
    expect(listed.filter((name) => !commands.has(name)), "no longer sent").toEqual([])
    expect(listed.filter((name, i) => listed.indexOf(name) !== i), "listed twice").toEqual([])
    expect(listed.filter((name) => instant.has(name) || commands.get(name)?.always), "instant now: take it off the list").toEqual([])
  })
})
