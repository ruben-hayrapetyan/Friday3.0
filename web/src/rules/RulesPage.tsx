// Rules (v22): how you like your days, in your own words. Type a rule; Friday shows how it read it (what, when,
// which days) for you to correct, and how strongly to hold it. What Friday can't read goes to Claude when you press ↩
// (when Claude is connected), right here: Claude's rules show under the box to tick, and ↩ again adds them. Below, every rule with a switch, its strength, how often the plan keeps it, and delete.
// A rule the plan bends can ask what it's up against, and you say which should win; the answer shows
// on both rules, and clicking it changes it. Rules that contradict each other say so, before you add one and after.

import { CHOOSE_AI, useAi } from "@/settings/AiConnect"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Fragment, useEffect, useRef, useState } from "react"
import { useNavigate, useSearchParams } from "react-router"
import { command, type CommandInput, errorWords, type Output, query, type Schemas } from "@/api/client"
import { Box, H, Icon, Seg, Switch } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { applyActions } from "@/dialogs/AskClaude"
import { waiting } from "@/dialogs/asking"
import { asOne, runCommand, takeBack, undoAll, useCommand } from "@/hooks/useCommand"
import { useStatus } from "@/hooks/queries"
import { AI_HERE, PRESS } from "@/host"
import { IN_THE_APP } from "@/api/wire"
import { useInbox } from "@/inbox/InboxPage"
import { spoken } from "@/lib/aiName"
import { Fields, type Reading, type TypedIn } from "./Fields"
import { WeekPaces } from "./WeekPaces"
import { NOTE_EXAMPLES, useNotes } from "@/settings/AboutYou"
import { dockRoom } from "@/now/dockRoom"
import { useShell } from "@/shell/ShellContext"
import { inOrder, showsViolated } from "./order"

type Strength = "Prefer" | "Strongly" | "Always"
// Kinds of reading with nothing to correct under them, and those with only a strength to pick
const JUST_SAID = ["deadlines", "optional", "ahead", "around", "meals_kept", "meals_learned"]
const STRENGTH_ONLY = ["night_before", "close", "fit_gaps", "runs_while_working", "sleep_min"]
const NO_BOXES = ["pace", ...JUST_SAID, ...STRENGTH_ONLY]
const STRENGTHS: Strength[] = ["Prefer", "Strongly", "Always"]
const SOURCES: Record<string, [string, string]> = { you: ["user", "Yours"], learned: ["sparkle", "Learned from you"], default: ["sliders-horizontal", "Built in"] }

export const useRules = () => useQuery({ queryKey: ["rules"], queryFn: () => query("rules") })

type RuleOut = Schemas["RuleOut"]

/** A rule command that shows its change in the list at once (`patch`), put back if the server refuses it. */
function useRuleCommand<N extends "rule_set" | "rule_remove" | "rule_edit">(name: N, label: (out: Output<N>) => string) {
  const client = useQueryClient()
  const toast = useToast()
  return (input: CommandInput<N>, patch: (rules: RuleOut[]) => RuleOut[]) =>
    runCommand(client, toast, name, input, { label, optimistic: (c) => c.setQueryData<RuleOut[]>(["rules"], (was) => was && patch(was)) })
}

const changed = (name: string, update: Partial<RuleOut>) => (rules: RuleOut[]) => rules.map((r) => (r.name === name ? { ...r, ...update } : r))

export function RulesPage() {
  const list = useRules()
  const rules = list.data ?? []
  const byName = new Map(rules.map((r) => [r.name, r]))
  const owned = (useStatus().data?.config_keys ?? []).includes("rules")
  const on = rules.filter((r) => r.enabled)
  const mine = on.filter((r) => r.source === "you").length // of those that are on (23 Dec, the audit: "3 on, 4 of them yours")
  // ?edit=<name> opens that rule in the box (the Projects page's "Exam focus … in Rules"); ?text= starts a new one
  const [params, setParams] = useSearchParams()
  const [editing, setEditing] = useState<{ rule: RuleOut; opened: number } | null>(null)
  const wanted = params.get("edit")
  useEffect(() => {
    const rule = wanted ? byName.get(wanted) : undefined
    if (rule && editing?.rule.name !== rule.name) setEditing({ rule, opened: Date.now() })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted, rules.length])
  const edit = (rule: RuleOut) => {
    setEditing({ rule, opened: Date.now() })
    if (params.has("edit") || params.has("text")) setParams({}, { replace: true })
  }
  /** The edit opened then, done with; another opened since stays (24 Dec, the audit: a save answered late closed the
   * next rule's edit, with what was typed in it). */
  const close = (opened: number) => {
    setEditing((now) => (now?.opened === opened ? null : now))
    if (params.has("edit") || params.has("text")) setParams({}, { replace: true })
  }
  const row = (r: RuleOut) => (
    // a rule deleted isn't left open to edit (24 Dec, the audit: Save then said "no rule named you:no-work-after-10pm")
    <RuleRow key={r.name} rule={r} locked={owned} byName={byName} editing={editing?.rule.name === r.name} onEdit={() => edit(r)} onDelete={() => editing?.rule.name === r.name && close(editing.opened)} />
  )
  return (
    <>
      <div className="fr-page-head">
        <span className="fr-h fr-title">Rules</span>
        <span className="fr-head-note" style={{ color: "var(--color-neutral-500)", whiteSpace: "nowrap" }}>
          {list.data && `${on.length} on, ${mine} of them yours`}
        </span>
        <div style={{ flex: 1 }} />
      </div>
      <div className="fr-panel" style={{ overflowY: "auto" }}>
        <div className="fr-gutter" style={{ maxWidth: 1000, padding: `28px 40px ${dockRoom(140)}`, display: "flex", flexDirection: "column", gap: 34 }}>
          <section style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <H size={22}>Rules and notes</H>
              <span style={{ color: "var(--color-neutral-400)", textWrap: "pretty" }}>
                Tell Friday how you work, in your own words. A rule changes how it plans ("no work after 10pm"); a note changes how it reads your mail, calendars and documents ("labs are done in the lab session"). Hours marked Always are never planned in. Most other rules, even at Always, give way when work would be late.
              </span>
            </div>
            {owned ? <span className="fr-kicker">Your rules are set in friday.toml; change them there.</span> : <NewRule editing={editing} start={params.get("text") ?? ""} onDone={close} />}
            <div data-tour="week-paces" style={{ display: "flex", flexDirection: "column", gap: 8, padding: "6px 0 4px" }}>
              <span style={{ display: "flex", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
                <span style={{ fontWeight: 500 }}>Your week</span>
                <span className="fr-kicker">Days that go easier or harder, every week. {PRESS} a day to change it.</span>
              </span>
              <WeekPaces />
            </div>
            {!list.data && list.error && (
              <span role="alert" style={{ fontSize: 13, color: "var(--fr-due)", textWrap: "pretty" }}>
                Your rules couldn’t be read: {errorWords(list.error)}{" "}
                <button className="fr-link" onClick={() => list.refetch()}>
                  Try again
                </button>
              </span>
            )}
            <div style={{ display: "flex", flexDirection: "column" }}>
              {inOrder(rules.filter((r) => !r.background)).map(row)}
            </div>
            <details>
              <summary className="fr-kicker" style={{ cursor: "pointer", padding: "6px 0" }}>
                How Friday fills in the rest ({rules.filter((r) => r.background).length})
              </summary>
              <div style={{ display: "flex", flexDirection: "column" }}>{inOrder(rules.filter((r) => r.background)).map(row)}</div>
            </details>
          </section>
          <Notes />
        </div>
      </div>
    </>
  )
}

/** Notes about you (Settings' About you until 12 Nov): what the AI keeps in mind reading your mail, calendars and
 * documents, so it skips what needs no time and uses your lengths and your section's deadlines. */
function Notes() {
  const { notes, remove } = useNotes()
  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <span style={{ display: "flex", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
        <H size={18}>Notes</H>
        <span className="fr-kicker">Read with every email, calendar entry and document. They don't change the plan; rules do.</span>
      </span>
      {notes.map((n, i) => (
        <div key={n} className="fr-row" style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 10px", borderRadius: "var(--radius-md)", background: "var(--color-bg)" }}>
          <Icon name="note-pencil" size={15} style={{ color: "var(--color-neutral-400)", flex: "none" }} />
          <span style={{ flex: 1, textWrap: "pretty" }}>{n}</span>
          <button className="btn btn-ghost" onClick={() => remove(i)} aria-label={`Forget: ${n}`} style={{ padding: "2px 6px" }}>
            <Icon name="x" />
          </button>
        </div>
      ))}
      {!notes.length && (
        <span className="fr-kicker" style={{ textWrap: "pretty" }}>
          None yet. Type one in the box above and press Keep as a note, e.g. “{NOTE_EXAMPLES[0]}” or “{NOTE_EXAMPLES[4]}”.
        </span>
      )}
    </section>
  )
}

/** Claude reading a rule Friday couldn't: asking, what it said, and which of its rules you've ticked. */
type ClaudeReading = { busy: boolean; began?: number; error?: string; answer?: Schemas["AskClaudeOut"]; kept: number[] }

/** What the box is editing: a rule, and when its pencil was pressed (pressed again, it opens afresh). */
type Editing = { rule: RuleOut; opened: number } | null

function NewRule({ editing, start, onDone }: { editing: Editing; start: string; onDone: (opened: number) => void }) {
  const { layout } = useShell() // a phone's box a line of its own
  const navigate = useNavigate()
  const client = useQueryClient()
  const toast = useToast()
  const [claude, setClaude] = useState<ClaudeReading | null>(null)
  const llm = useInbox().data?.llm as { ready?: boolean } | undefined
  const demo = !!useStatus().data?.demo // the demo's stand-in AI
  const { name: aiName, none } = useAi()
  const rules = useRules().data ?? []
  const strengths = new Map(rules.map((r) => [r.name, r.strength]))
  const [text, setText] = useState(start)
  const [overrides, setOverrides] = useState<Record<string, unknown>>({})
  // What's in the What and number boxes, letter for letter; only a part that means something goes into `overrides`
  // (23 Dec, the audit: the boxes showed the server's last answer, so letters typed faster than it came were lost, and
  // a cleared box sent a blank that took the whole reading away)
  const [typedIn, setTypedIn] = useState<TypedIn>({})
  const half = !claude && Object.values(typedIn).some((t) => !t.fits) // a box blank or out of its range: nothing to add yet
  const uncorrect = () => (setOverrides({}), setTypedIn({}))
  const [strength, setStrength] = useState<Strength | null>(null)
  // Editing a rule of yours: its saved reading stands under your corrections while its words are the same
  const [base, setBase] = useState<Record<string, unknown>>({})
  const box = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const yours = editing?.rule.words != null ? editing.rule : null
  const ai = AI_HERE && (!!llm?.ready || demo) && !none && !yours // an AI that can be asked (whichever is chosen); it adds, so not in an edit
  // the AI's answer waited on: typing, clearing or opening an edit stops it, so one for other words never shows under
  // these (23 Dec, the audit: ↩ then added the old sentence's rules)
  const wait = useRef<AbortController | null>(null)
  const dropAnswer = () => (wait.current?.abort(), setClaude(null))
  useEffect(() => () => wait.current?.abort(), [])
  const [failed, setFailed] = useState<string | null>(null) // ↩ pressed and Friday didn't answer: said under the box
  const clear = () => (setText(""), uncorrect(), setBase({}), setStrength(null), dropAnswer(), setFailed(null))
  const wasEditing = useRef(false)
  useEffect(() => {
    // the edit closed (saved, canceled, its rule deleted): the box is a new rule's again, empty
    if (!editing) return void (wasEditing.current && clear(), (wasEditing.current = false))
    wasEditing.current = true
    setText(editing.rule.words ?? "")
    setBase((editing.rule.reading as Record<string, unknown>) ?? {})
    uncorrect()
    setStrength(editing.rule.strength as Strength)
    dropAnswer()
    setFailed(null)
    box.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" })
    input.current?.focus()
  }, [editing]) // eslint-disable-line react-hooks/exhaustive-deps
  // What's in the box when an answer comes: words typed since are the next rule's, and stay (24 Dec, the audit)
  const words = useRef(text)
  words.current = text
  const clearOf = (sent: string) => words.current === sent && clear()
  const sent = yours && text === yours.words ? { ...base, ...overrides } : overrides
  const typed = JSON.stringify({ text, overrides: sent, editing: yours?.name ?? "" })
  const settled = useSettled(typed, 200)
  const readingQuery = useQuery({
    queryKey: ["rule_read", settled],
    queryFn: () => {
      const { text, overrides, editing } = JSON.parse(settled)
      return query("rule_read", { text, overrides: JSON.stringify(overrides), editing })
    },
    enabled: !!text.trim(),
    // the last reading stays while the next is read (14 Nov: it blinked away at each keystroke); ↩ reads again when
    // the words ran ahead of it
    placeholderData: (previous) => previous,
  })
  const preview = readingQuery.data
  const current = !readingQuery.isPlaceholderData && settled === typed // the reading shown is of the words as typed
  // on a phone, what Friday read would be under the keyboard: brought up as it comes
  const read = !!text.trim() && !!preview
  useEffect(() => {
    if (read && layout.phone) box.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" })
  }, [read, layout.phone])
  const add = useCommand("rule_add", { label: (o) => o.result.message ?? "Added" })
  const save = useRuleCommand("rule_edit", (o) => o.result.message ?? "Saved")
  const notes = useNotes()
  // a note, not a rule: what Friday reads keeps it in mind; the plan doesn't change (About you, 12 Nov)
  const keepNote = () => {
    if (!text.trim()) return
    notes.add(text)
    clear()
  }
  /** The new rule in and the one it contradicts off, as one change: one message, whose Undo (and ⌘Z) takes back both
   * (24 Dec, the audit: two messages, one Undo refused and the other leaving both rules on). Refused halfway, neither. */
  const addInstead = async (input: CommandInput<"rule_add">, other: string): Promise<boolean> => {
    let said = ""
    const ids = await asOne(async () => {
      const added = await runCommand(client, toast, "rule_add", input, { part: true })
      if (!added) return []
      const made = added.command_id == null ? [] : [added.command_id]
      const off = await runCommand(client, toast, "rule_set", { name: other, enabled: false }, { part: true })
      if (!off) return await takeBack(client, made), []
      said = added.result.message ?? "Added"
      return off.command_id == null ? made : [...made, off.command_id]
    })
    // nothing kept yet, in What if: its changes say so
    if (ids.length) toast({ message: `${said}. Switched off “${rules.find((r) => r.name === other)?.sentence ?? "the other"}”`, action: { label: "Undo", run: () => void undoAll(client, toast, ids) } })
    return !!said
  }
  const reading = preview?.reading as Reading | null | undefined
  const chosen = strength ?? ((preview?.strength as Strength) || "Prefer")
  const unread = !!text.trim() && !!preview && !reading
  // A sentence with several stretches of the day (8 Nov), or two whens kept free ("keep evenings and weekends free", 24
  // Dec, the user's answer), reads as a rule for each, added together.
  const all = preview && reading ? [preview, ...(preview.also ?? [])] : []
  // One that still lacks a part (days, with none picked) comes with no sentence, and what's missing as its effect (23 Dec,
  // the audit)
  const lacks = all.find((r) => !r.sentence)?.effect
  // Of a sentence's rules, the ones you have stay as they are and the rest are added (25 Dec, the user's yes)
  const toAdd = all.filter((r) => !r.have).length
  // Asking the AI: what Friday couldn't read, or what it read and you'd rather the AI read (8 Nov: "the deterministic
  // interpretation might be wrong").
  const asking = unread || !!claude
  const cancel = () => editing && onDone(editing.opened)
  /** What Friday couldn't read, to Claude, answered here (no dialog): its rules, ticked, for ↩ or Add to apply. */
  const askInline = async () => {
    wait.current?.abort()
    const mine = (wait.current = new AbortController())
    setClaude({ busy: true, began: Date.now(), kept: [] })
    try {
      const out = await command("ask_claude", { text, purpose: "rule" }, { signal: mine.signal })
      if (mine.signal.aborted) return
      const kept = out.result.actions.map((a, i) => (a.error ? -1 : i)).filter((i) => i >= 0)
      setClaude({ busy: false, answer: out.result, kept })
    } catch (e) {
      if (mine.signal.aborted) return // you stopped waiting, or changed the words
      setClaude({ busy: false, kept: [], error: errorWords(e) })
    }
  }
  const applyClaude = async () => {
    const answer = claude?.answer
    if (answer && (await applyActions(claude.kept.map((i) => answer.actions[i]), client, toast))) clearOf(text)
  }
  /** ↩ or the button: add what Friday read (or save the rule you're editing), or hand what it couldn't read to
   * Claude. Read again if typing ran ahead. */
  const sending = useRef(false) // ↩ twice, or ↩ and a click, adds it once
  const submit = async (replacing?: string) => {
    if (!text.trim() || half || sending.current) return
    sending.current = true
    setFailed(null)
    try {
      const now = current && preview ? preview : await query("rule_read", { text, overrides: JSON.stringify(sent), editing: yours?.name ?? "" }).catch((e) => (setFailed(errorWords(e)), null))
      if (!now) return
      if (!claude && now.reading && [now, ...(now.also ?? [])].some((r) => !r.sentence)) return // what's missing is said
      if (yours) {
        if (!now.reading || now.also?.length) return
        const update = { sentence: now.sentence, strength: chosen, words: text, reading: now.reading }
        const saved = await save({ name: yours.name, text, overrides: sent as Record<string, never>, strength: chosen }, changed(yours.name, update))
        // words changed since stay, to save next; not of a rule that became another, which has a new name
        if (saved && (words.current === text || now.starts_over)) cancel()
        return
      }
      if (!now.reading || claude) {
        if (!ai || claude?.busy) return
        // asked again only when Claude had nothing, or not yet; not waited for here, so new words can be added meanwhile
        if (!claude?.answer?.actions.length) return void askInline()
        if (claude.kept.length) await applyClaude()
        return
      }
      const input = { text, overrides: overrides as Record<string, never>, strength: strength ?? ((now.strength as Strength) || "Prefer") }
      if (await (replacing ? addInstead(input, replacing) : add(input))) clearOf(text)
    } finally {
      sending.current = false
    }
  }
  const set = (changes: Record<string, unknown>) => setOverrides({ ...overrides, ...changes })
  /** A letter in a box: shown as typed, and what it says when it says something (`value`). */
  const type = (part: string, as: string, value: string | number | null) => {
    setTypedIn({ ...typedIn, [part]: { as, fits: value !== null } })
    if (value !== null) set({ [part]: value })
  }
  const unanswered = failed ?? (readingQuery.error ? errorWords(readingQuery.error) : null)
  if (editing && !yours) return <BuiltInEdit key={editing.opened} rule={editing.rule} onDone={() => onDone(editing.opened)} />
  const label = yours ? "Save" : !asking || !ai ? (toAdd > 1 ? `Add ${toAdd} rules` : "Add rule") : claude?.busy ? `Asking ${aiName}…` : claude?.answer?.actions.length ? `Add ${claude.kept.length > 1 ? `${claude.kept.length} rules` : "rule"}` : claude?.answer ? "Ask again" : `Ask ${aiName}`
  const blocked = half || (lacks !== undefined && !claude) ? true : yours ? !reading || all.length > 1 : (unread && !ai) || !!claude?.busy || (!!claude?.answer && !claude.kept.length && !!claude.answer.actions.length)
  return (
    <div ref={box} data-tour="rule-new" data-editing={yours ? yours.name : undefined} style={{ display: "flex", flexDirection: "column", gap: 12, padding: 16, borderRadius: "var(--radius-lg)", background: "var(--color-bg)", boxShadow: yours ? "inset 0 0 0 1px var(--color-accent-300)" : undefined }}>
      {yours && (
        <span className="fr-kicker" style={{ display: "flex", gap: 6, alignItems: "baseline", textWrap: "pretty" }}>
          <Icon name="pencil-simple" size={12} style={{ alignSelf: "center" }} />
          <span>
            Editing <span style={{ fontWeight: 500, color: "var(--color-text)" }}>“{yours.sentence}”</span>: change the words or Friday’s reading, then Save. It stays where it is.
          </span>
        </span>
      )}
      {/* a phone: the box a line of its own, its buttons under it (17 Nov: beside them, its example was cut off) */}
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: layout.tight ? "wrap" : undefined, justifyContent: "flex-end" }}>
        <Icon name={yours ? "pencil-simple" : "plus"} size={18} style={{ color: "var(--color-accent-300)" }} />
        <input ref={input} value={text} onChange={(e) => (setText(e.target.value), uncorrect(), setStrength(yours ? chosen : null), dropAnswer(), setFailed(null))} onKeyDown={(e) => (e.key === "Enter" ? submit() : e.key === "Escape" && yours ? cancel() : undefined)} placeholder="I prefer eating lunch before 1pm" aria-label={yours ? "Rule" : "New rule"} style={{ flex: layout.tight ? "1 1 calc(100% - 28px)" : 1, minWidth: 0, border: 0, outline: 0, background: "transparent", color: "var(--color-text)", font: "inherit", fontSize: 16 }} />
        {yours ? (
          <button className="btn btn-secondary" onClick={cancel}>
            Cancel
          </button>
        ) : (
          <button className="btn btn-secondary" onClick={keepNote} disabled={!text.trim()} title="Kept for reading your mail, calendars and documents; the plan doesn't change">
            Keep as a note
          </button>
        )}
        <button className="btn btn-primary" onClick={() => submit()} disabled={!text.trim() || blocked}>
          {asking && ai && !claude?.answer && <Icon name="sparkle" />}
          {label}
        </button>
      </div>
      {text.trim() && unanswered && (
        <span role="alert" style={{ marginLeft: 28, fontSize: 13, color: "var(--fr-due)", textWrap: "pretty" }}>
          {unanswered}{" "}
          <button className="fr-link" onClick={() => (setFailed(null), readingQuery.refetch())}>
            Try again
          </button>
        </span>
      )}
      {IN_THE_APP && text.trim() && !preview && !unanswered && <span className="fr-kicker" style={{ marginLeft: 28 }}>Your Mac is reading it…</span>}
      {text.trim() && preview ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: "12px 14px", marginLeft: 28, borderRadius: "var(--radius-md)", background: "var(--color-surface)" }}>
          {claude ? (
            <>
              <ClaudeRules claude={claude} onTick={(kept) => setClaude({ ...claude, kept })} onStop={dropAnswer} />
              {reading && !claude.busy && (
                <button className="fr-link" onClick={dropAnswer} style={{ alignSelf: "flex-start", fontSize: 12 }}>
                  Back to Friday’s reading
                </button>
              )}
            </>
          ) : !reading && yours ? (
            <span style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 12, color: "var(--fr-warn)", textWrap: "pretty" }}>
              <Icon name="question" size={13} style={{ flexShrink: 0, alignSelf: "center" }} />
              <span>Friday can’t read that as a rule: say it another way. Cancel keeps the rule as it was.</span>
            </span>
          ) : !reading ? (
            // What the grammar can't read goes to Claude, as rules to confirm: ↩ sends it.
            <span style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 12, color: ai ? "var(--color-neutral-300)" : "var(--fr-warn)", textWrap: "pretty" }}>
              <Icon name={ai ? "sparkle" : "question"} size={13} style={{ color: ai ? "var(--color-accent-300)" : undefined, flexShrink: 0, alignSelf: "center" }} />
              {ai ? (
                <span>Friday can’t read this one itself. Press ↩ and {spoken(aiName)} will turn it into rules, shown here for you to check before anything changes.</span>
              ) : !AI_HERE ? (
                <span>Friday can’t read that as a rule yet. Say it another way, like the example in the box.</span>
              ) : (
                <span>
                  Friday can’t read that as a rule yet, and no AI is set up to read it instead.{" "}
                  <button className="fr-link" onClick={() => navigate(CHOOSE_AI)} style={{ fontSize: 12 }}>
                    Set up an AI
                  </button>{" "}
                  or say it another way, like the example in the box.
                </span>
              )}
            </span>
          ) : (
            <>
              <span style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: lacks ? "var(--fr-warn)" : "var(--color-accent-300)" }}>
                <Icon name={lacks ? "question" : "check-circle"} size={13} style={{ flexShrink: 0 }} />
                {lacks ? `${lacks}.` : all.length > 1 ? `Friday read this as ${all.length} rules` : "Friday read this as"}
              </span>
              {all.filter((r) => r.sentence).map((r) => (
                <Fragment key={r.sentence}>
                  <H size={16}>{r.sentence}</H>
                  {r.have && <span className="fr-kicker">You have this one already.</span>}
                </Fragment>
              ))}
              {!yours && preview.replaces && (
                // 19 Nov: a new exam focus took the place of the one you had without a word; it says so first now
                <span style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 12, color: "var(--fr-warn)", textWrap: "pretty" }}>
                  <Icon name="warning" size={13} style={{ flexShrink: 0, alignSelf: "center" }} />
                  <span>This takes the place of “{preview.replaces}”: there's one rule like it.</span>
                </span>
              )}
              {yours && preview.starts_over && (
                // 14 Nov: an edit that says another kind of rule is a new rule, and saying so before Save
                <span style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 12, color: "var(--fr-warn)", textWrap: "pretty" }}>
                  <Icon name="warning" size={13} style={{ flexShrink: 0, alignSelf: "center" }} />
                  <span>This is another kind of rule than “{preview.replaces}”, so it takes its place as a new rule: how often it’s kept starts over.</span>
                </span>
              )}
              {yours && all.length > 1 && <span className="fr-kicker" style={{ color: "var(--fr-warn)", textWrap: "pretty" }}>An edit is one rule: say one here, and add the others as new rules.</span>}
              {lacks ? (
                all.length === 1 && !NO_BOXES.includes(reading.kind) && !(yours && reading.kind === "spacing") && <Fields reading={reading} overrides={overrides} typedIn={typedIn} onSet={set} onType={type} onReset={uncorrect} />
              ) : all.length > 1 ? (
                <>
                  <span className="fr-kicker">{preview.effect}{firmly(all, chosen)}</span>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <span className="fr-kicker">Strength</span>
                    <Seg options={STRENGTHS} value={chosen} onPick={setStrength} onBg />
                  </div>
                </>
              ) : reading.kind === "pace" ? (
                // A pace for weekdays is a setting: it shows under Your week, with no strength to choose.
                <span className="fr-kicker">{preview.effect}. It shows under Your week.</span>
              ) : reading.kind === "exam_focus" ? (
                // A wall, not a preference: other courses' work waits, so there's no strength to pick (14 Nov)
                <>
                  <span className="fr-kicker" style={{ textWrap: "pretty" }}>{preview.effect}.</span>
                  <Fields reading={reading} overrides={overrides} typedIn={typedIn} onSet={set} onType={type} onReset={uncorrect} />
                </>
              ) : JUST_SAID.includes(reading.kind) ? (
                <span className="fr-kicker" style={{ textWrap: "pretty" }}>{preview.effect}.</span>
              ) : STRENGTH_ONLY.includes(reading.kind) ? (
                <>
                  <span className="fr-kicker" style={{ textWrap: "pretty" }}>{preview.effect}{firmly(all, chosen)}</span>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <span className="fr-kicker">Strength</span>
                    <Seg options={STRENGTHS} value={chosen} onPick={setStrength} onBg />
                  </div>
                </>
              ) : (
                <>
                  <span className="fr-kicker">{preview.effect}{firmly(all, chosen)}</span>
                  <Fields reading={reading} overrides={overrides} typedIn={typedIn} onSet={set} onType={type} onReset={uncorrect} />
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <span className="fr-kicker">Strength</span>
                    <Seg options={STRENGTHS} value={chosen} onPick={setStrength} onBg />
                  </div>
                </>
              )}
              {all.length === 1 &&
                (preview.conflicts ?? []).map((c) => (
                  <Conflict key={c.other} conflict={c} mine={chosen} theirs={strengths.get(c.other)} onReplace={yours ? undefined : () => submit(c.other)} />
                ))}
              {all.length > 1 &&
                all.flatMap((r) => r.conflicts ?? []).map((c) => (
                  <span key={c.other} className="fr-kicker" style={{ color: c.overlap ? undefined : "var(--fr-warn)", textWrap: "pretty" }}>
                    {c.overlap ? "Overlaps" : "Contradicts"} “{c.other_sentence}”: {c.why}.
                  </span>
                ))}
              {ai && (
                // The grammar's reading can be wrong: the AI reads it instead, shown here to check before anything changes.
                <button className="fr-link" onClick={askInline} style={{ alignSelf: "flex-start", fontSize: 12, display: "inline-flex", gap: 6, alignItems: "center" }}>
                  <Icon name="sparkle" size={12} />
                  Not what you meant? Ask {aiName}
                </button>
              )}
            </>
          )}
        </div>
      ) : null}
    </div>
  )
}

/** How firmly the rules read hold at that strength, after what they do, in the server's words: the plan's (24 Dec, the
 * user's answer: a daily limit at Always said it "never bends"). Of several at once, those of one that gives way. */
function firmly(read: Schemas["RuleReadOut"][], strength: string): string {
  const each = read.map((r) => (r as { holds?: Record<string, string> }).holds?.[strength] ?? ".")
  return each.find((said) => !said.includes("never bends")) ?? each[0] ?? "."
}

/** A built-in rule in the box (14 Nov): its words stay, its number (hours of focused work in a row, days early) and
 * its strength change. The sentence shows the new number as you change it. */
function BuiltInEdit({ rule, onDone }: { rule: RuleOut; onDone: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  const n = rule.number as (NonNullable<RuleOut["number"]> & { whole?: number | null; whole_said?: string | null }) | null | undefined
  const [value, setValue] = useState(n?.value ?? 0)
  const [strength, setStrength] = useState(rule.strength as Strength)
  const save = useRuleCommand("rule_edit", (o) => o.result.message ?? "Saved")
  useEffect(() => box.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }), [])
  const fits = !n || (Number.isFinite(value) && value >= n.low && value <= n.high)
  // breathing room goes in quarter hours, as the plan does: an amount typed in between is kept as the next one (24 Dec)
  const kept = n?.unit === "min" ? Math.ceil(value / n.step) * n.step : value
  const all = n?.whole != null && kept >= n.whole // all of an evening or a weekend day, from its own hour to bed (24 Dec)
  const said = !n ? rule.sentence : all ? (n.whole_said ?? rule.sentence) : kept === 1 ? n.one : n.said.replace("{n}", String(kept))
  const options = rule.strength === "Always" ? (["Always"] as Strength[]) : (["Prefer", "Strongly"] as Strength[])
  const submit = async () => {
    if (!fits) return
    const input = { name: rule.name, strength, ...(n && kept !== n.value ? { number: kept } : {}) }
    const number = n ? { ...n, value: kept } : n
    if (await save(input, changed(rule.name, { sentence: said, strength, number }))) onDone()
  }
  return (
    <div ref={box} data-tour="rule-new" data-editing={rule.name} style={{ display: "flex", flexDirection: "column", gap: 12, padding: 16, borderRadius: "var(--radius-lg)", background: "var(--color-bg)", boxShadow: "inset 0 0 0 1px var(--color-accent-300)" }}>
      <span className="fr-kicker" style={{ display: "flex", gap: 6, alignItems: "baseline", textWrap: "pretty" }}>
        <Icon name="pencil-simple" size={12} style={{ alignSelf: "center" }} />
        <span>Editing a built-in rule: its words stay; {n ? "its number and strength change" : "its strength changes"}. It stays where it is.</span>
      </span>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <Icon name="sliders-horizontal" size={18} style={{ color: "var(--color-accent-300)" }} />
        <span style={{ flex: 1, minWidth: 0, fontSize: 16, textWrap: "pretty" }}>{said}</span>
        <button className="btn btn-secondary" onClick={onDone}>
          Cancel
        </button>
        <button className="btn btn-primary" onClick={submit} disabled={!fits}>
          Save
        </button>
      </div>
      <div className="fr-row" style={{ display: "grid", gridTemplateColumns: "72px minmax(0,1fr)", gap: "8px 12px", alignItems: "center", padding: "12px 14px", marginLeft: 28, borderRadius: "var(--radius-md)", background: "var(--color-surface)" }}>
        {n && (
          <>
            <span className="fr-kicker">{n.label}</span>
            <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <input type="number" className="input" aria-label={n.label} min={n.low} max={n.high} step={n.step} value={Number.isFinite(value) ? value : ""} onChange={(e) => setValue(e.target.value === "" ? Number.NaN : Number(e.target.value))} onKeyDown={(e) => (e.key === "Enter" ? submit() : e.key === "Escape" ? onDone() : undefined)} style={{ width: 90, padding: "4px 8px", fontSize: 12, minHeight: 0 }} />
              <span className="fr-kicker" style={{ color: fits ? undefined : "var(--fr-warn)" }}>
                {n.unit}
                {fits ? (kept === value ? "" : `, kept as ${kept}`) : `: from ${n.low} to ${n.high}`}
              </span>
            </span>
          </>
        )}
        <span className="fr-kicker">Strength</span>
        <Seg options={options} value={strength} onPick={setStrength} onBg />
      </div>
    </div>
  )
}

/** Claude's reading, in the rule box: asking, what went wrong, or what it said and the rules it proposes, ticked to add. */
function ClaudeRules({ claude, onTick, onStop }: { claude: ClaudeReading; onTick: (kept: number[]) => void; onStop: () => void }) {
  const name = useAi().name
  const [, tick] = useState(0) // the seconds go by (23 Dec, the audit: a slow answer showed neither them nor a Stop)
  useEffect(() => {
    if (!claude.busy) return
    const every = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(every)
  }, [claude.busy])
  const head = (icon: string, words: string, ink = "var(--color-accent-300)") => (
    <span style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: ink }}>
      {claude.busy ? <span className="fr-spinner" /> : <Icon name={icon} size={13} />}
      {words}
    </span>
  )
  if (claude.busy)
    return (
      <span role="status" style={{ display: "flex", gap: 10, alignItems: "center" }}>
        {head("sparkle", waiting((Date.now() - (claude.began ?? Date.now())) / 1000, spoken(name)).line)}
        <button className="fr-link" onClick={onStop} title="Stop waiting; nothing it would have proposed is kept" style={{ fontSize: 12 }}>
          Stop
        </button>
      </span>
    )
  if (claude.error) return head("warning", `${name} couldn’t read it: ${claude.error}`, "var(--fr-due)")
  const answer = claude.answer
  if (!answer) return null
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {head("sparkle", answer.actions.length ? `${name} read this as` : `${name} had no rule to suggest for this`)}
      {answer.reply && <span style={{ fontSize: 12, color: "var(--color-neutral-300)", textWrap: "pretty" }}>{answer.reply}</span>}
      {answer.actions.map((a, i) => {
        const on = claude.kept.includes(i)
        return (
          <button
            key={i}
            className="fr-plain fr-hover"
            disabled={!!a.error}
            aria-pressed={on}
            onClick={() => onTick(on ? claude.kept.filter((k) => k !== i) : [...claude.kept, i])}
            style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr)", gap: 10, alignItems: "start", padding: "6px 8px", borderRadius: "var(--radius-md)", opacity: a.error ? 0.6 : 1, textAlign: "left" }}
          >
            <Box on={on} />
            <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <H size={15}>{a.sentence}</H>
              {a.error && <span className="fr-kicker" style={{ color: "var(--fr-due)" }}>{a.error}</span>}
            </span>
          </button>
        )
      })}
      {answer.actions.length > 0 && <span className="fr-kicker">↩ adds what’s ticked; Undo takes it all back. Change the words to ask again.</span>}
    </div>
  )
}

/** Before adding: “Contradicts …” (or “Overlaps …”), what it means at these strengths, and adding it in that one's place. */
function Conflict({ conflict: c, mine, theirs, onReplace }: { conflict: Schemas["RuleConflict"]; mine: string; theirs?: string; onReplace?: () => void }) {
  const outcome = c.overlap ? "" : mine === "Always" && theirs === "Always" ? " Both are Always, so Friday can’t keep both." : theirs === "Always" ? " That one is Always, so this one would give way there." : mine === "Always" ? " This one is Always, so that one would give way there." : " Friday would bend one of them; once both are in, you can say which wins."
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: "10px 12px", borderRadius: "var(--radius-md)", background: c.overlap ? "var(--color-bg)" : "color-mix(in srgb, var(--fr-warn) 9%, var(--color-bg))" }}>
      <span style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 12, textWrap: "pretty" }}>
        <Icon name={c.overlap ? "info" : "warning"} size={13} style={{ color: c.overlap ? "var(--color-neutral-400)" : "var(--fr-warn)", flexShrink: 0, alignSelf: "center" }} />
        <span>
          {c.overlap ? "Overlaps" : "Contradicts"} <span style={{ fontWeight: 500 }}>“{c.other_sentence}”</span>: {c.why}.{outcome}
        </span>
      </span>
      {onReplace && (
        <button className="fr-link" onClick={onReplace} style={{ alignSelf: "flex-start", fontSize: 12, marginLeft: 21 }}>
          Add this, and switch that one off
        </button>
      )}
    </div>
  )
}

/** Words as a reader compares them: no case, punctuation or extra spaces. */
const same = (words: string) => words.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim()

function RuleRow(props: { rule: RuleOut; locked: boolean; byName: Map<string, RuleOut>; editing: boolean; onEdit: () => void; onDelete: () => void }) {
  const { rule, locked, byName, editing, onEdit, onDelete } = props
  const said = (name: string) => byName.get(name)?.sentence ?? name
  const setRule = useRuleCommand("rule_set", () => "Saved")
  const set = (input: { name: string; enabled?: boolean; strength?: Strength }) => setRule(input, changed(input.name, input))
  const removeRule = useRuleCommand("rule_remove", () => "Deleted")
  const remove = (input: { name: string }) => removeRule(input, (rules) => rules.filter((r) => r.name !== input.name))
  const win = useCommand("rule_win", { label: (o) => o.result.message ?? "Saved" })
  const [asking, setAsking] = useState(false)
  // 14 Nov: "Violated on Tue, Thu" and a Why? that says plainly what took the time, not "Gives way" and "What to?"
  const bends = showsViolated(rule)
  const [icon, source] = SOURCES[rule.source] ?? SOURCES.default
  const options = rule.type === "exam_focus" ? (["Always"] as Strength[]) : rule.source === "you" ? STRENGTHS : rule.strength === "Always" ? (["Always"] as Strength[]) : (["Prefer", "Strongly"] as Strength[])
  return (
    <div className="fr-row fr-rule-row" data-rule={rule.name} data-editing={editing || undefined} style={{ display: "grid", gridTemplateColumns: "36px minmax(180px,1fr) auto 60px", gap: "8px 14px", alignItems: "center", padding: "12px 0", opacity: rule.enabled ? 1 : 0.5, boxShadow: editing ? "inset 3px 0 0 var(--color-accent-300)" : undefined }}>
      <Switch on={rule.enabled} onToggle={() => !locked && set({ name: rule.name, enabled: !rule.enabled })} label={`${rule.enabled ? "Switch off" : "Switch on"} ${rule.sentence}`} />
      <span style={{ display: "flex", flexDirection: "column", gap: 3, minWidth: 0 }}>
        <span style={{ fontWeight: 500 }}>{rule.sentence}</span>
        {/* your words, when Friday's reading says them otherwise (19 Nov: "i added a rule but i can't see it in my
            rules": it was listed only as Friday read it) */}
        {rule.words && same(rule.words) !== same(rule.sentence) && (
          <span style={{ fontSize: 12, color: "var(--color-neutral-400)", overflowWrap: "anywhere" }}>You wrote: “{rule.words}”</span>
        )}
        <span style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: 12, color: "var(--color-neutral-500)" }}>
          <span style={{ display: "inline-flex", gap: 5, alignItems: "center" }}>
            <Icon name={icon} size={12} />
            {source}
          </span>
          <span>
            {rule.effect}
            {bends && !locked && (
              <>
                {" · "}
                <button className="fr-plain fr-link" onClick={() => setAsking(!asking)} aria-expanded={asking} style={{ fontSize: 12 }}>
                  Why?
                </button>
              </>
            )}
          </span>
          {(rule.wins_over ?? []).map((other) => (
            <button key={other} className="fr-plain fr-hover-text" title="Click to let it win instead" onClick={() => !locked && win({ winner: other, loser: rule.name })} style={{ fontSize: 12 }}>
              Wins over “{said(other)}”
            </button>
          ))}
          {(rule.gives_way_to ?? []).map((other) => (
            <button key={other} className="fr-plain fr-hover-text" title="Click to let this one win instead" onClick={() => !locked && win({ winner: rule.name, loser: other })} style={{ fontSize: 12 }}>
              Gives way to “{said(other)}”
            </button>
          ))}
        </span>
      </span>
      <span style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 4 }}>
        {rule.editable && !locked ? <Seg options={options} value={rule.strength} onPick={(v) => set({ name: rule.name, strength: v as Strength })} size="small" /> : <span className="fr-tag accent">{rule.strength}</span>}
        <span className="tnum" style={{ fontSize: 11, color: "var(--color-neutral-500)", whiteSpace: "nowrap" }}>
          {rule.kept}
        </span>
      </span>
      {!locked && rule.editable ? (
        <span style={{ display: "flex", gap: 4, justifyContent: "flex-end" }}>
          <button className="btn btn-icon btn-ghost" onClick={onEdit} aria-label="Edit rule" aria-pressed={editing} title={rule.words != null ? "Change its words, its reading or its strength" : "Change its number or its strength"} style={{ width: 28, height: 28, color: editing ? "var(--color-accent-300)" : "var(--color-neutral-500)" }}>
            <Icon name="pencil-simple" />
          </button>
          <button className="btn btn-icon btn-ghost" onClick={() => (onDelete(), remove({ name: rule.name }))} aria-label="Delete rule" style={{ width: 28, height: 28, color: "var(--color-neutral-500)" }}>
            <Icon name="trash" />
          </button>
        </span>
      ) : (
        <span />
      )}
      {asking && <Why rule={rule} onAnswer={async (winner, loser) => !!(await win({ winner, loser }))} />}
      {rule.enabled &&
        (rule.contradicts ?? []).map((c) => (
          <Contradiction key={c.other} rule={rule} other={byName.get(c.other)} conflict={c} locked={locked} onWin={(winner, loser) => win({ winner, loser })} onOff={() => set({ name: rule.name, enabled: false })} />
        ))}
    </div>
  )
}

/** Two rules that can't both be kept, found from the rules themselves. Both bend: which should win? One is Always:
 * it wins, and this one says it gives way. Both Always: Friday can't keep both, so one should go. */
function Contradiction(props: { rule: Schemas["RuleOut"]; other?: Schemas["RuleOut"]; conflict: Schemas["RuleConflict"]; locked: boolean; onWin: (winner: string, loser: string) => void; onOff: () => void }) {
  const { rule, other, conflict: c, locked, onWin, onOff } = props
  const mine = rule.strength === "Always"
  const theirs = other?.strength === "Always"
  if (mine && !theirs) return null // it wins; the other rule says it gives way
  const both = mine && theirs
  const bends = !mine && !theirs
  return (
    <div style={{ gridColumn: "2 / -1", display: "flex", flexDirection: "column", gap: 8, padding: "10px 12px", borderRadius: "var(--radius-md)", background: theirs && !both ? "var(--color-bg)" : "color-mix(in srgb, var(--fr-warn) 9%, var(--color-bg))" }}>
      <span style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 12, textWrap: "pretty" }}>
        <Icon name={theirs && !both ? "info" : "warning"} size={13} style={{ color: theirs && !both ? "var(--color-neutral-400)" : "var(--fr-warn)", flexShrink: 0, alignSelf: "center" }} />
        <span>
          {theirs && !both ? "Gives way to" : "Contradicts"} <span style={{ fontWeight: 500 }}>“{c.other_sentence}”</span>
          {theirs && !both ? ", which is Always" : ""}: {c.why}.{both ? " Both are Always, so Friday can’t keep both." : bends ? " Which should win?" : ""}
        </span>
      </span>
      {!locked && bends && (
        <span style={{ display: "flex", gap: 6, flexWrap: "wrap", marginLeft: 21 }}>
          <button className="btn btn-secondary" onClick={() => onWin(rule.name, c.other)} style={{ fontSize: 12 }}>
            {rule.sentence}
          </button>
          <button className="btn btn-secondary" onClick={() => onWin(c.other, rule.name)} style={{ fontSize: 12 }}>
            {c.other_sentence}
          </button>
        </span>
      )}
      {!locked && both && (
        <button className="fr-link" onClick={onOff} style={{ alignSelf: "flex-start", fontSize: 12, marginLeft: 21 }}>
          Switch this one off
        </button>
      )}
    </div>
  )
}

/** Why a rule is violated in this plan (14 Nov), said plainly: the work that took its time and what it's due by, read
 * from the plan at once ("Tue and Thu: CS essay (due Wed) needed those hours"); and, planned once more with the rule
 * weighed far higher (a few seconds), another rule it clashes with and why ("finishing Lab 9 2 days sooner splits it
 * into 3 sittings instead of 1"). Which should win is asked only of a clash your answer decides (15 Nov: "if clashes
 * are problematic, ask in inbox about them, else, add the because"); the Inbox asks it too. Stays open once answered. */
function Why({ rule, onAnswer }: { rule: RuleOut; onAnswer: (winner: string, loser: string) => Promise<boolean> }) {
  const why = useQuery({ queryKey: ["rule_why", rule.name], queryFn: () => query("rule_why", { name: rule.name }), staleTime: 30_000 })
  const found = useQuery({ queryKey: ["rule_clash", rule.name], queryFn: () => query("rule_clash", { name: rule.name }), staleTime: 60_000 })
  const [answered, setAnswered] = useState<string | null>(null)
  const clash = found.data
  const lines = why.data?.lines ?? []
  // said once it's saved (24 Dec, the audit: "wins from now on", beside the refusal)
  const answer = async (winner: string, loser: string, said: string) => (await onAnswer(winner, loser)) && setAnswered(said)
  const unread = [why, found].filter((q) => q.error && !q.data) // not looked at yet, which isn't the same as not found
  return (
    <div style={{ gridColumn: "2 / -1", display: "flex", flexDirection: "column", gap: 8, padding: "12px 14px", borderRadius: "var(--radius-md)", background: "var(--color-bg)" }}>
      {why.isLoading ? (
        <span className="fr-kicker">Looking at this plan…</span>
      ) : (
        lines.map((line) => (
          <span key={line.said} style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 13, textWrap: "pretty" }}>
            <Icon name="calendar-dots" size={13} style={{ color: "var(--color-neutral-400)", flexShrink: 0, alignSelf: "center" }} />
            <span>{line.said}</span>
          </span>
        ))
      )}
      {found.isLoading ? (
        <span className="fr-kicker">Checking whether another rule is in the way (a few seconds)…</span>
      ) : clash?.other ? (
        <>
          <span style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 13, textWrap: "pretty" }}>
            <Icon name="warning" size={13} style={{ color: "var(--fr-warn)", flexShrink: 0, alignSelf: "center" }} />
            <span>{clash.said}</span>
          </span>
          {answered ? (
            <span className="fr-kicker" style={{ marginLeft: 21 }}>{answered} {PRESS} it above to change it.</span>
          ) : clash.ask ? (
            <>
              <span style={{ display: "flex", gap: 6, flexWrap: "wrap", marginLeft: 21 }}>
                <button className="btn btn-secondary" onClick={() => answer(rule.name, clash.other as string, `“${clash.sentence}” wins from now on.`)} style={{ fontSize: 12 }}>
                  {clash.sentence}
                </button>
                <button className="btn btn-secondary" onClick={() => answer(clash.other as string, rule.name, `“${clash.other_sentence}” wins from now on.`)} style={{ fontSize: 12 }}>
                  {clash.other_sentence}
                </button>
              </span>
              <span style={{ fontSize: 11, color: "var(--color-neutral-500)", marginLeft: 21 }}>Friday remembers your answer for these two rules.</span>
            </>
          ) : null}
        </>
      ) : !why.isLoading && !lines.length && !unread.length ? (
        <span className="fr-kicker">Friday couldn’t tell what took that time in this plan.</span>
      ) : null}
      {unread.length > 0 && (
        <span role="alert" style={{ fontSize: 13, color: "var(--fr-due)", textWrap: "pretty" }}>
          What took that time couldn’t be read: {errorWords(unread[0].error)}{" "}
          <button className="fr-link" onClick={() => unread.forEach((q) => void q.refetch())}>
            Try again
          </button>
        </span>
      )}
    </div>
  )
}

function useSettled<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(timer)
  }, [value, ms])
  return settled
}
