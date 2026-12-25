// Ask Claude (personal's): say what you want ("move my 5pm to Thursday", "prioritize assignments
// over readings"), see what Claude would change as Friday's own commands, tick what to keep, and apply. Nothing runs
// before Apply; applied, the changes undo together. ⌘↩ asks; Esc closes. A proposal that adds, moves or clears time
// says under it whether you have time for it ("can I go to poker Thursday 8 to 11?"), as `components/Fit.tsx` checks
// it. With "Change calendar events without asking" on (27 Oct), what only adds, moves, repeats or deletes an event
// applies as the answer comes, with one Undo; the rest still waits for Apply.

import { spoken } from "@/lib/aiName"
import { CHOOSE_AI, useAi } from "@/settings/AiConnect"
import { type QueryClient, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { command, errorWords, type Schemas } from "@/api/client"
import { FIT_COMMANDS, type FitCommand, FitLine } from "@/components/Fit"
import { Box, Icon, Switch } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { useSettings } from "@/hooks/queries"
import { runTogether, type Together, undoTogether, useCommand } from "@/hooks/useCommand"
import { inAnotherDialog } from "@/lib/focusTrap"
import { useShell } from "@/shell/ShellContext"
import { keyWords, useOnLinux } from "@/host"
import { type Applied, asking, useAsking, useTakenBack, waiting } from "./asking"
import { useCloseMine, useDialogKeys } from "./Dialogs"

/** Claude's proposals you kept, run in order as one change: Undo takes them all back, and one that fails takes back
 * those before it. Whether they all ran. */
export async function applyActions(actions: Schemas["ProposedAction"][], client: QueryClient, toast: ReturnType<typeof useToast>): Promise<boolean> {
  const did = await runActions(actions, client, toast)
  if (!did) return false
  toast({ message: appliedWords(did), action: { label: "Undo", run: () => void undoTogether(client, toast, did) } })
  return true
}

/** The actions run in order, as `applyActions` runs them: what they did, or null when one failed. */
async function runActions(actions: Schemas["ProposedAction"][], client: QueryClient, toast: ReturnType<typeof useToast>): Promise<Together | null> {
  const did = await runTogether(client, toast, actions)
  if (did) client.invalidateQueries()
  return did
}

/** What applying did, as it's told: made, tried in What if, or some of each (23 Dec, the audit: in What if it said
 * "Applied 0 changes"). */
export function appliedWords({ ids, staged }: Together): string {
  const changes = (n: number) => `${n} change${n === 1 ? "" : "s"}`
  if (!staged.length) return `Applied ${changes(ids.length)}`
  if (ids.length) return `Applied ${changes(ids.length)}, ${staged.length} more in What if`
  return staged.length === 1 ? "Added to What if" : `Added ${changes(staged.length)} to What if`
}

/** Asks. The question isn't its window's: that can be closed and opened again before the answer comes, so the answer
 * goes to `asking`, and whichever window is open then shows it (23 Dec, the audit: it went to the window that asked,
 * gone by then, and was lost). With none open, it's said. */
async function putQuestion(text: string, purpose: "anything" | "rule", { auto, ai, client, toast, see }: { auto: boolean; ai: string; client: QueryClient; toast: ReturnType<typeof useToast>; see: () => void }): Promise<void> {
  const { id, signal } = asking.begin(text, purpose)
  try {
    const { result } = await command("ask_claude", { text, purpose }, { signal })
    if (!asking.awaits(id)) return // stopped, or another asked since
    // the switch as it was when you asked and as it is now (24 Dec, the audit: turned off while it was asked, the events
    // still changed)
    const still = client.getQueryData<{ claude?: { events_without_asking?: boolean } }>(["settings"])?.claude?.events_without_asking
    const now = withoutAsking(result.actions, auto && !!still)
    const did = now.length ? await runActions(now.map((i) => result.actions[i]), client, toast) : null // null too when they failed and were taken back: yours to apply
    const done: Applied | undefined = did ? { at: now, ...did } : undefined
    // the window's own Undo goes when it closes; this one stays
    if (did) toast({ message: did.staged.length && !did.ids.length ? "Added to What if without asking" : `Changed ${now.length === 1 ? "an event" : `${now.length} events`} without asking`, action: { label: "Undo", run: () => void undoApplied(client, toast, done!) } })
    asking.settle(id, result, done)
    // you closed the window to keep working: say it's here, and open it again on a click
    if (!asking.isOpen()) toast({ message: `${ai} answered “${shortened(text)}”`, action: { label: "See it", run: see } })
  } catch (e) {
    if (signal.aborted) return // you stopped waiting
    const said = errorWords(e)
    asking.fail(id, said)
    if (!asking.isOpen()) toast({ message: `${ai} couldn't answer: ${said}`, tone: "error" })
  }
}

/** What applied by itself, taken back: one Undo, in the toast and in the window (24 Dec, the audit: undone from the toast,
 * the window still said it was done, with an Undo that was refused). */
function undoApplied(client: QueryClient, toast: ReturnType<typeof useToast>, done: Applied): Promise<boolean> {
  return asking.takeBack(done, () => undoTogether(client, toast, { ids: done.ids, staged: done.staged ?? [] }))
}

const shortened = (text: string) => (text.length > 40 ? `${text.slice(0, 40)}…` : text)

/** Which of Claude's proposals apply as the answer comes: those that only change calendar events, when you said so. */
export function withoutAsking(actions: Schemas["ProposedAction"][], on: boolean): number[] {
  return on ? actions.flatMap((a, i) => (a.event && !a.error ? [i] : [])) : []
}

/** What to tick at first: everything that would run, but what already ran or can't. */
export const ticked = (actions: Schemas["ProposedAction"][], now: number[] = []) => actions.map((a, i) => (a.error || now.includes(i) ? -1 : i)).filter((i) => i >= 0)

/** What's ticked, each once and in the answer's order: the order they run in. */
const inOrder = (kept: number[]) => [...new Set(kept)].sort((a, b) => a - b)

export function AskClaudeDialog({ onClose }: { onClose: () => void }) {
  const linux = useOnLinux()
  const { ask, askClaude } = useShell()
  const client = useQueryClient()
  const toast = useToast()
  // a question asked earlier and answered while the window was closed, or still being thought about, comes back here
  const [text, setText] = useState(ask?.text || asking.get()?.text || "")
  const [error, setError] = useState<string | null>(null)
  const [answer, setAnswer] = useState<Schemas["AskClaudeOut"] | null>(null)
  const [kept, setKept] = useState<number[]>([])
  const [done, setDone] = useState<Applied | null>(null) // applied without asking
  const purpose = ask?.purpose ?? "anything"
  const flight = useAsking()
  const mine = !!flight && flight.text === text && flight.purpose === purpose
  const busy = mine && flight.state === "asking"
  const other = flight && !mine && flight.state !== "stopped" ? flight : null // about other words than the ones here
  const [, tick] = useState(0)
  useEffect(() => {
    if (!busy) return
    const every = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(every)
  }, [busy])
  useEffect(() => {
    asking.open(true)
    return () => void asking.open(false)
  }, [])
  useEffect(() => {
    if (!ask?.text) return
    setText(ask.text) // opened again on other words while it's open ("See it")
    setAnswer(null)
    setError(null)
  }, [ask])
  useEffect(() => {
    if (!mine || flight.state === "asking") return
    if (flight.state !== "stopped") {
      setAnswer(flight.answer ?? null)
      setError(flight.error ?? null)
      setDone(flight.applied ?? null)
      setKept(flight.answer ? ticked(flight.answer.actions, flight.applied?.at) : [])
    }
    asking.clear() // shown now: not kept to show again
  }, [flight, mine])
  const field = useRef<HTMLTextAreaElement>(null)
  const claude = (useSettings().data as { claude?: { events_without_asking?: boolean } } | undefined)?.claude
  const auto = !!claude?.events_without_asking
  const { name: ai, none } = useAi()
  const navigate = useNavigate()
  const saveSetting = useCommand("settings_set", { label: () => (auto ? `${ai} asks before changing events` : `${ai} changes events without asking`) })
  const box = useDialogKeys(onClose)
  const close = useCloseMine(onClose)
  useEffect(() => field.current?.focus(), [])
  const run = () => {
    if (!text.trim() || busy || none) return
    setError(null)
    setAnswer(null)
    void putQuestion(text, purpose, { auto, ai, client, toast, see: () => askClaude(text, purpose) })
  }
  const seconds = flight && busy ? (Date.now() - flight.began) / 1000 : 0
  const wait = waiting(seconds, spoken(ai))
  const [applying, setApplying] = useState(false)
  const apply = async () => {
    if (!answer || applying) return // a second click or ⌘↩ doesn't apply it twice
    setApplying(true)
    const ok = await applyActions(kept.map((i) => answer.actions[i]), client, toast)
    setApplying(false)
    if (ok) close()
  }
  const [undoing, setUndoing] = useState(false)
  const undoDone = async () => {
    if (!done || undoing) return
    setUndoing(true)
    await undoApplied(client, toast, done) // refused: it still stands
    setUndoing(false)
  }
  const back = useTakenBack(done)
  useEffect(() => {
    if (!done || !back) return
    setKept((was) => inOrder([...was, ...done.at])) // yours to apply again
    setDone(null)
  }, [done, back])
  // ⌘↩ wherever the focus is: the button you pressed is gone while it asks
  const go = useRef(run)
  // with the answer there, it applies what's ticked, and with nothing ticked does nothing (24 Dec, the audit: it asked
  // the same again, and what applies by itself was made a second time)
  go.current = () => (!answer ? run() : kept.length ? void apply() : undefined)
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || !(e.metaKey || e.ctrlKey) || !box.current || inAnotherDialog(box.current)) return
      e.preventDefault()
      go.current()
    }
    window.addEventListener("keydown", press)
    return () => window.removeEventListener("keydown", press)
  }, [box])
  return (
    <div className="fr-scrim" style={{ alignItems: "flex-start", padding: "70px 24px 24px" }}>
      <div onClick={onClose} style={{ position: "absolute", inset: 0 }} />
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label={`Ask ${ai}`} className="fr-float fr-dialog" style={{ width: "min(640px, 100%)", outline: "none" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Icon name="sparkle" size={18} style={{ color: "var(--color-accent-300)" }} />
          <span className="fr-h" style={{ fontSize: 22, flex: 1 }}>
            {purpose === "rule" ? "A rule, in your words" : `Ask ${ai}`}
          </span>
          <button className="btn btn-icon btn-ghost" onClick={onClose} aria-label="Close" style={{ width: 28, height: 28 }}>
            <Icon name="x" />
          </button>
        </div>
        <textarea
          ref={field}
          className="input"
          value={text}
          onChange={(e) => (setText(e.target.value), setAnswer(null))}
          placeholder={purpose === "rule" ? "I want to focus on an exam's course in the days before it" : "Move my 5pm tomorrow to Thursday"}
          aria-label="What you want"
          style={{ minHeight: 70 }}
        />
        {none && !answer && !busy && (
          // what you typed stays: the way to choose one, instead of an Ask that fails (24 Dec, the user's answer)
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn btn-primary" onClick={() => (onClose(), navigate(CHOOSE_AI))}>
              Choose an AI
            </button>
            <span className="fr-kicker" style={{ flex: "1 1 240px", textWrap: "pretty" }}>No AI is chosen, so nothing is asked yet. Choose one in Settings → Integrations → AI, then ask.</span>
          </div>
        )}
        {!answer && !(none && !busy) && (
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            {busy ? (
              <>
                <span className="tnum" role="status" style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
                  <span className="fr-spinner" aria-hidden />
                  {wait.line}
                </span>
                <button className="btn btn-secondary" onClick={() => flight && asking.stop(flight.id)} title="Stop waiting; nothing it would have proposed is kept">
                  <Icon name="stop" />
                  Stop
                </button>
              </>
            ) : (
              <>
                <button className="btn btn-primary" onClick={run} disabled={!text.trim()}>
                  Ask
                </button>
                <span className="fr-kicker">{keyWords("⌘↩", linux)} asks. {auto ? "Changes to calendar events apply at once; the rest wait for you." : `${ai} only proposes; nothing changes until you apply it.`}</span>
              </>
            )}
          </div>
        )}
        {busy && wait.note && <span className="fr-kicker">{wait.note}</span>}
        {other && (
          <span className="fr-kicker" role="status">
            {other.state === "asking" ? (
              `Still answering “${shortened(other.text)}”. Asking this stops it.`
            ) : (
              <>
                {other.state === "answered" ? `${ai} answered` : `${ai} couldn't answer`} “{shortened(other.text)}”{" "}
                <button className="fr-link" onClick={() => askClaude(other.text, other.purpose)}>
                  See it
                </button>
              </>
            )}
          </span>
        )}
        {error && <span style={{ color: "var(--fr-due)" }}>{error}</span>}
        {answer && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {answer.reply && <span style={{ textWrap: "pretty" }}>{answer.reply}</span>}
            {!answer.reply && !answer.actions.length && <span className="fr-kicker">{ai} had no changes to suggest for this. Try saying it another way.</span>}
            {answer.actions.length > 0 && <span className="fr-eyebrow">{ai} wants to</span>}
            {answer.actions.map((a, i) => {
              if (done?.at.includes(i))
                return (
                  <div key={i} style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr)", gap: 10, alignItems: "start", padding: 10 }}>
                    <Icon name="check-circle" fill size={16} style={{ color: "var(--color-accent-300)" }} />
                    <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                      <span>{a.sentence}</span>
                      <span className="fr-kicker">{done.staged?.some((c) => c.command === a.command) ? "In What if: not on your calendar yet" : "Done: a change to your calendar"}</span>
                    </span>
                  </div>
                )
              const on = kept.includes(i)
              const checked = !a.error && (FIT_COMMANDS as readonly string[]).includes(a.command)
              return (
                <div key={i} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                <button
                  className="fr-plain fr-hover"
                  disabled={!!a.error}
                  aria-pressed={on}
                  onClick={() => setKept(on ? kept.filter((k) => k !== i) : inOrder([...kept, i]))}
                  style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr)", gap: 10, alignItems: "start", padding: 10, borderRadius: "var(--radius-md)", opacity: a.error ? 0.6 : 1 }}
                >
                  <Box on={on} />
                  <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                    <span>{a.sentence}</span>
                    <span className="fr-kicker" style={{ color: a.error ? "var(--fr-due)" : undefined }}>
                      {a.error ?? a.command.replaceAll("_", " ")}
                    </span>
                  </span>
                </button>
                {checked && (
                  <div style={{ paddingLeft: 38 }}>
                    <FitLine command={a.command as FitCommand} input={a.input as Record<string, unknown>} compact />
                  </div>
                )}
                </div>
              )
            })}
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              {done && (
                <button className="btn btn-secondary" onClick={undoDone} disabled={undoing}>
                  <Icon name="arrow-counter-clockwise" />
                  Undo {done.at.length === 1 ? "the change" : `the ${done.at.length} changes`} made
                </button>
              )}
              <button className="btn btn-primary" onClick={apply} disabled={!kept.length || applying}>
                <Icon name="check" />
                Apply {kept.length || ""}
              </button>
              <button className="btn btn-secondary" onClick={() => setAnswer(null)}>
                Ask again
              </button>
              <button className="btn btn-ghost" onClick={onClose}>
                {done && !kept.length ? "Close" : "Discard"}
              </button>
            </div>
          </div>
        )}
        {purpose !== "rule" && (
          <label style={{ display: "flex", alignItems: "center", gap: 10, paddingTop: 4, fontSize: 12, color: "var(--color-neutral-400)" }}>
            <Switch on={auto} onToggle={() => saveSetting({ key: "claude", value: { ...claude, events_without_asking: !auto } })} label="Change calendar events without asking" />
            <span style={{ display: "flex", flexDirection: "column", gap: 1 }}>
              <span style={{ color: "var(--color-text)" }}>Change calendar events without asking</span>
              <span className="fr-kicker">Adding, moving, repeating or deleting events applies at once, with Undo. Tasks, rules and settings still ask.</span>
            </span>
          </label>
        )}
      </div>
    </div>
  )
}
