// The Inbox: everything waiting for you, one message each (29 Oct: "there are too many subcategories of inbox,
// simplify it and make everything just a message the user needs to deal with in inbox"). One list, most pressing
// first (messages.ts), and the message you're on opened beside it, the way mail is read: what only you can decide,
// the planned time Friday can't account for, sleep taps you missed, what came in from mail, calendars and syllabi,
// copies of a task, a go-over you started, repeating events to import. A message you deal with leaves the list at once
// and the next opens; ↑/↓ (or J/K) move between them. A suggestion shows the item it would make, each field with the
// words it came from, and the source with those words highlighted; nothing reaches the plan until you accept it (A),
// edit it (E) or reject it (R).

import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useMemo, useRef, useState } from "react"
import { Link } from "react-router"
import { errorWords, query, type Schemas } from "@/api/client"
import { Chip, H, Icon, Menu } from "@/components/fr/controls"
import { DateTimeInput } from "@/components/fr/TimeInput"
import { useToast } from "@/components/Toasts"
import { useAreas } from "@/hooks/queries"
import { undoAll, useCommand } from "@/hooks/useCommand"
import { useKeymap } from "@/hooks/useKeys"
import { clock, dur, lateBy, startWhen, when } from "@/lib/format"
import { pressed, said } from "@/lib/shortcuts"
import { useNotes } from "@/settings/AboutYou"
import { useShell } from "@/shell/ShellContext"
import { useLook } from "@/theme/LookProvider"
import { usePresets } from "@/todo/AddBox"
import { LengthInput } from "@/todo/Pickers"
import { useAllItems } from "@/todo/TodoPage"
import { AskPane } from "./AskPane"
import { GapPane, SleepPane } from "./DayPanes"
import { DecisionPane } from "./Decisions"
import { leftWaiting, type Message, nextAfter, rowOf, shownFields, taken, waitingCount } from "./messages"
import { Actions, After, Pane } from "./Pane"
import { type Answer, answer, editsOf, forgetEdits, forgetTaken, keepEdits, unanswer, withEdit } from "./answers"
import { useDuplicates, useInbox, useInboxMessages, useInboxRead, useLiveAnswers, useToReview } from "./queries"
import { SourceText } from "./SourceText"
import { AgainPane, CopiesPane } from "./TaskPanes"
import { updateSays } from "./updateSays"
import { dockRoom } from "@/now/dockRoom"

export { useInbox } from "./queries"

type Suggestion = Schemas["SuggestionOut"]
type Resolved = Answer
type Done = (sent?: Promise<unknown>) => void

// Not while you type, nor while a dialog is open over the Inbox (audit, 8 Nov: "r" behind the update dialog rejected
// the suggestion under it) or a list is open in the message (24 Dec, the audit: the arrows meant for it moved to the next
// message, and what you'd picked went).
const typing = (e: KeyboardEvent) =>
  (e.target instanceof HTMLElement && !!e.target.closest("input, textarea, select, [contenteditable]")) || !!document.querySelector('[aria-modal="true"], [data-list-open]')

export function InboxPage() {
  // kept outside the page: answered stays answered while Friday saves it, and until the server lists it waiting again
  // (an Undo, from its toast, ⌘Z or anywhere: answers.ts `settled`)
  const resolved = useLiveAnswers()
  const answered = useMemo(() => resolved.map((r) => r.s), [resolved])
  const messages = useInboxMessages(answered)
  const inbox = useInbox().data
  const firstInbox = useRef(inbox)
  // a new visit: what the server has taken since is let go; what it still lists, or is saving, stays answered
  useEffect(() => {
    if (firstInbox.current) forgetTaken(new Set(firstInbox.current.suggestions.map((x: Suggestion) => x.id)))
  }, [])
  const copies = useDuplicates().data
  const going = useToReview().data
  const goOver = useCommand("review_again", { label: (o) => o.result.message ?? "Ready" })
  // Dealt with here: gone from the list at once, before the server says so; back if the command fails.
  const [gone, setGone] = useState<string[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const list = messages.filter((m) => !gone.includes(m.key))
  const live = (m: Message) => !(m.kind === "suggestion" && m.answered)
  const current = list.find((m) => m.key === selected) ?? list.find(live) ?? null
  // The one that opened by itself holds from when it's touched, or once the Inbox has loaded (23 Dec, the audit: newer
  // mail or a "will be late" took its place while it was edited, the edits went, and the next letters typed answered
  // the new one). Set as it's drawn, not after: a click made in between was lost to it.
  const hold = () => current && setSelected(current.key)
  const { loaded, reading: unread, error, again } = useInboxRead()
  if (loaded && current && current.key !== selected) setSelected(current.key)
  const archived = inbox?.archived?.length ?? 0 // waits for your OK, so it counts, as the sidebar's badge does
  const count = waitingCount(list) + archived
  const clear = !unread && !error // all of it read: with nothing in it, it's clear
  const tight = useShell().layout.tight // a narrow window: the list, then one message with a way back
  const [reading, setReading] = useState(false)
  const showList = !tight || !reading
  const showPane = !tight || reading
  // only a changed list makes a new one: the same keys kept give back the same array, so nothing re-renders for it
  useEffect(() => setGone((was) => (was.every((k) => messages.some((m) => m.key === k)) ? was : was.filter((k) => messages.some((m) => m.key === k)))), [messages])
  // an Undo brings back what it undid: one dealt with here and undone before the list caught up stayed hidden for good
  // (24 Nov, the new browser tests: "Not now" then its Undo, and the question never came back until a reload)
  useEffect(() => {
    const undone = (e: Event) => (e as CustomEvent<{ name: string }>).detail?.name === "undo" && setGone([])
    window.addEventListener("friday:command", undone)
    return () => window.removeEventListener("friday:command", undone)
  }, [])
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (typing(e) || e.metaKey || e.ctrlKey || e.altKey) return
      const step = ({ ArrowDown: 1, j: 1, ArrowUp: -1, k: -1 } as Record<string, number>)[e.key]
      if (!step || !current) return
      const at = list.findIndex((m) => m.key === current.key)
      const next = list[Math.max(0, Math.min(list.length - 1, at + step))]
      if (!next) return
      e.preventDefault()
      setSelected(next.key)
    }
    window.addEventListener("keydown", press)
    return () => window.removeEventListener("keydown", press)
  })
  /** Dealt with: the next opens, and it's back if the command fails. */
  const deal =
    (...keys: string[]): Done =>
    (sent) => {
      const without = new Set([...gone, ...keys])
      setSelected(nextAfter(list, keys[0], without))
      setGone((was) => [...was, ...keys])
      sent?.then((out) => out === undefined && setGone((was) => was.filter((k) => !keys.includes(k))))
    }
  // `advance` false: the answer the server gave for one already shown as answered (its Undo), not a new answer
  const resolve = (rs: Resolved[], advance = true) => {
    const without = new Set([...gone, ...rs.map((r) => `s:${r.s.id}`)])
    if (current && advance) setSelected(nextAfter(list, current.key, without))
    answer(rs)
  }
  const open = (key: string) => (setSelected(key), setReading(true))
  const pane = (m: Message) => {
    switch (m.kind) {
      case "decision":
        return <DecisionPane key={m.key} decision={m.decision} onDone={deal(m.key)} />
      case "gap":
        return <GapPane key={m.key} date={m.date} gap={m.gap} onDone={deal(m.key)} />
      case "sleep":
        return <SleepPane key={m.key} ask={m.ask} onDone={deal(m.key)} />
      case "suggestion": {
        const mine = resolved.find((r) => r.s.id === m.s.id)
        const waiting = list.filter((x): x is Extract<Message, { kind: "suggestion" }> => x.kind === "suggestion" && !x.answered && x.s.source === m.s.source).map((x) => x.s)
        return (
          <Detail
            key={m.key}
            s={m.s}
            all={list.flatMap((x) => (x.kind === "suggestion" ? [x.s] : []))}
            waiting={waiting}
            resolved={mine ?? null}
            together={mine && mine.commandId !== null ? resolved.filter((r) => r.commandId === mine.commandId).length : 1}
            onTouch={hold}
            onResolved={resolve}
            onReopen={() => unanswer(m.s.id)}
          />
        )
      }
      case "copies": {
        const all = (copies?.groups ?? [m.group]).filter((g) => !gone.includes(`copies:${g.key}`)) // not the ones just answered
        return <CopiesPane key={m.key} group={m.group} from={m.from} all={all} onDone={deal(m.key)} onAllDone={deal(...all.map((g) => `copies:${g.key}`))} />
      }
      case "again": {
        const all = (going?.items ?? [m.item]).filter((i) => !gone.includes(`again:${i.id}`))
        return <AgainPane key={m.key} item={m.item} from={m.from} all={all} onDone={deal(m.key)} onAllDone={deal(...all.map((i) => `again:${i.id}`))} />
      }
      case "repeat":
        return <RepeatPane key={m.key} found={m.found} onDone={deal(m.key)} />
      case "ask":
        return <AskPane key={m.key} ask={m.ask} onDone={deal(m.key)} />
    }
  }
  return (
    <>
      <div className="fr-page-head">
        <span className="fr-h fr-title">Inbox</span>
        <span className="tnum" style={{ color: "var(--color-neutral-500)" }}>
          {count ? `${count} to deal with` : clear ? "All clear" : ""}
        </span>
        <div style={{ flex: 1 }} />
        {!going?.items.length && (
          <button className="fr-plain fr-link fr-head-note" onClick={() => goOver({})} title="Every open task Friday brought in from your calendars and mail, a message each, to keep or take off your list" style={{ fontSize: 12 }}>
            Go over everything again
          </button>
        )}
      </div>
      <div className="fr-panel" style={{ display: "grid", gridTemplateColumns: tight ? "minmax(0,1fr)" : "320px minmax(0,1fr)", overflow: "hidden" }}>
        {showList && (
          <div role="list" aria-label="Waiting for you" data-tour="inbox" className="fr-scroll-column" style={{ overflowY: "auto", minHeight: 0, padding: `10px 8px ${dockRoom(40)}`, boxShadow: "inset -1px 0 0 color-mix(in srgb, var(--color-text) 7%, transparent)", display: "flex", flexDirection: "column", gap: 2 }}>
            {!!error && (
              <div role="alert" style={{ display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 8, padding: 10, fontSize: 13 }}>
                <span style={{ color: "var(--fr-due)", textWrap: "pretty" }}>Couldn’t read your Inbox: {errorWords(error)}</span>
                <button className="btn btn-secondary" onClick={again}>
                  Try again
                </button>
              </div>
            )}
            {!!archived && <Archived items={inbox?.archived ?? []} />}
            {list.map((m) => (
              <Row key={m.key} m={m} on={m.key === current?.key} answered={resolved.find((r) => m.kind === "suggestion" && r.s.id === m.s.id)} onClick={() => open(m.key)} />
            ))}
            {!list.length && !archived && (unread || clear) && <span style={{ padding: 10, color: "var(--color-neutral-500)" }}>{unread ? "Reading your Inbox…" : "Nothing waiting."}</span>}
            {!!inbox?.set_aside?.length && <SetAside items={inbox.set_aside} />}
          </div>
        )}
        {showPane && (
          <div onPointerDownCapture={hold} onFocusCapture={hold} onKeyDownCapture={hold} style={{ display: "grid", gridTemplateRows: tight ? "auto minmax(0,1fr)" : "minmax(0,1fr)", minHeight: 0, minWidth: 0 }}>
            {tight && (
              <button className="fr-plain fr-link" onClick={() => setReading(false)} style={{ justifySelf: "start", padding: "12px 16px 0", fontSize: 13 }}>
                ← All {count}
              </button>
            )}
            {current ? (
              pane(current)
            ) : !clear ? null : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: "60px 40px", maxWidth: 460 }}>
                <Icon name="tray" size={28} style={{ color: "var(--color-neutral-400)" }} />
                <H size={26}>{archived ? "Only archived work is left" : "Inbox is clear"}</H>
                <span style={{ color: "var(--color-neutral-400)" }}>
                  {archived
                    ? "It's in the list: work Friday put away when its time passed. OK lets it go, Bring back opens it again."
                    : "What needs you lands here, a message each: what only you can decide, planned time Friday can't account for, and what it finds in your mail, calendars and syllabi."}
                </span>
              </div>
            )}
          </div>
        )}
      </div>
    </>
  )
}

/** A message in the list: what kind it is, what it's about in a line, and when or where it's from. */
function Row({ m, on, answered, onClick }: { m: Message; on: boolean; answered?: Resolved; onClick: () => void }) {
  const { today } = useShell()
  const r = rowOf(m, today)
  const box = useRef<HTMLButtonElement>(null)
  // in view as the keys or an answer move down the list (23 Dec, the audit: it went on below the edge, unseen)
  useEffect(() => {
    if (on) box.current?.scrollIntoView({ block: "nearest" })
  }, [on])
  // a button in an item of the list (24 Dec, the audit: itself the item, a screen reader didn't say that it opens)
  return (
    <div role="listitem" style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr)" }}>
      <button
        ref={box}
        aria-current={on || undefined}
        className="fr-plain fr-hover"
        onClick={onClick}
        style={{
          display: "grid",
          gridTemplateColumns: "18px minmax(0,1fr) auto",
          gap: 10,
          alignItems: "start",
          padding: "9px 10px",
          borderRadius: "var(--radius-md)",
          textAlign: "left",
          background: on ? "color-mix(in srgb, var(--color-accent) 13%, transparent)" : undefined,
          boxShadow: r.warn ? "inset 2px 0 0 var(--fr-warn)" : undefined,
          opacity: answered ? 0.5 : 1,
        }}
      >
        <Icon name={r.icon} size={15} style={{ color: r.warn ? "var(--fr-warn)" : "var(--color-neutral-400)", marginTop: 2 }} />
        <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
          <span style={{ fontWeight: 500, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", textDecoration: answered && !answered.accepted ? "line-through" : undefined }}>{r.title}</span>
          <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-500)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
            {r.line}
          </span>
        </span>
        <span style={{ fontSize: 11, color: answered ? "var(--color-accent-300)" : "var(--color-neutral-500)", whiteSpace: "nowrap", maxWidth: 96, overflow: "hidden", textOverflow: "ellipsis", paddingTop: 2 }}>
          {answered ? (answered.accepted ? taken(answered.s).word : "Rejected") : r.meta}
        </span>
      </button>
    </div>
  )
}

/** A repeating event on one of your calendars that Friday doesn't plan around yet (29 Oct: "what does this mean? 1
 * repeating event to bring in. i don't see any concrete action"): when and where it is, and the answer. Going, it
 * comes in as one weekly event with the tag and kind chosen here; not going, it stays out, its later weeks too. */
function RepeatPane({ found, onDone }: { found: Schemas["RepeatFound"]; onDone: Done }) {
  const { today } = useShell()
  const go = useCommand("repeats_import", { label: () => `${found.title} is in your plan` })
  const skip = useCommand("repeats_leave_out", { label: (o) => o.result.message ?? "Left out" })
  const known = (useAreas().data ?? []).filter((a) => !a.archived).map((a) => a.name)
  const areas = found.tag && !known.includes(found.tag) ? [...known, found.tag] : known
  const presets = usePresets()
  const [area, setArea] = useState(found.tag ?? "")
  const [kind, setKind] = useState(found.kind)
  const tag = area || (found.tag ? "" : null) // "" is No tag, picked over one, which null let Friday tag again (23 Dec, the audit)
  const facts: [string, string | null | undefined][] = [
    ["When", found.pattern],
    ["Where", found.location],
    ["Next", found.first ? (/\bdue\b/.test(found.pattern) ? when : startWhen)(found.first, today) : null], // a to-do's due, or an event's start
    ["From", found.calendar],
  ]
  return (
    <Pane icon="repeat" kicker="A repeating event on your calendar" title={found.title}>
      <div style={{ display: "flex", flexDirection: "column" }}>
        {facts
          .filter(([, v]) => !!v)
          .map(([k, v]) => (
            <div key={k} className="fr-row" style={{ display: "grid", gridTemplateColumns: "72px minmax(0,1fr)", gap: 14, padding: "8px 0" }}>
              <span className="fr-kicker">{k}</span>
              <span className="tnum" style={{ fontWeight: 500 }}>
                {v}
              </span>
            </div>
          ))}
      </div>
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>
        Friday isn’t planning around it yet, so work can land in its time. Do you go?
      </span>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", fontSize: 12 }}>
        <span className="fr-kicker">As</span>
        <Menu options={presets.map((p) => ({ value: p, label: p }))} value={kind} onPick={setKind} label={`Kind for ${found.title}`} />
        <Menu options={[{ value: "", label: "No tag" }, ...areas.map((a) => ({ value: a, label: a }))]} value={area} onPick={setArea} label={`Tag for ${found.title}`} />
      </div>
      <Actions>
        <button className="btn btn-primary" onClick={() => onDone(go({ repeats: [{ batch: found.batch, area: tag, kind: kind === found.kind ? null : kind }] }))}>
          <Icon name="check" />I go: plan around it
        </button>
        <button className="btn btn-secondary" onClick={() => onDone(skip({ batch: found.batch }))}>
          <Icon name="x" />I don’t go: leave it out
        </button>
      </Actions>
      <After>Planned around, it’s in your plan every week and follows your calendar; stop it any time in Settings → Repeating. Left out, its later weeks stay out too.</After>
    </Pane>
  )
}

/** Work Friday archived when its due passed, pointless after it (20 Nov, a user's notes: an exam's prep "2h late" after
 * the exam; your answer: "Archive it, say so"): each with why, to bring back (still worth doing, then) or let go. */
function Archived({ items }: { items: { id: number; title: string; why: string }[] }) {
  // either answer takes it off the list at once (20 Dec, goal 3: Bring back waited for Friday's answer, OK didn't)
  const off = (client: QueryClient, input: { id: number }) => client.setQueryData<Schemas["InboxOut"]>(["inbox"], (x) => x && { ...x, archived: (x.archived ?? []).filter((a) => a.id !== input.id) })
  const restore = useCommand("archived_restore", { label: (o) => o.result.message ?? "Brought back", optimistic: off })
  const ok = useCommand("archived_ok", { label: () => "OK", optimistic: off })
  return (
    <section aria-label="Archived at its due" className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 2, padding: "8px 6px", marginBottom: 8 }}>
      <span className="fr-kicker" style={{ padding: "0 4px 2px" }}>
        Archived: no point doing {items.length === 1 ? "it" : "them"} now
      </span>
      {items.map((a) => (
        <div key={a.id} role="group" aria-label={a.title} style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto auto", gap: 6, alignItems: "center", padding: "2px 4px", fontSize: 12.5 }}>
          <span style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={a.title}>
              {a.title}
            </span>
            <span className="fr-kicker">{a.why}</span>
          </span>
          <button className="btn btn-ghost" onClick={() => restore({ id: a.id })} style={{ fontSize: 11.5, padding: "2px 8px" }} title="Still worth doing after its due: open it again">
            Bring back
          </button>
          <button className="btn btn-secondary" onClick={() => ok({ id: a.id })} style={{ fontSize: 11.5, padding: "2px 8px" }}>
            OK
          </button>
        </div>
      ))}
    </section>
  )
}

/** What Friday didn't ask because you have it already (27 Oct: "please scan for duplicates before proposing things to
 * me"), folded under the list: each with why, and a way to ask it after all. */
function SetAside({ items }: { items: { id: number; title: string; why: string }[] }) {
  const [open, setOpen] = useState(false)
  // out of what's set aside at once; Friday's answer lists it waiting (20 Dec, goal 3)
  const restore = useCommand("suggestion_restore", {
    label: (o) => o.result.message ?? "Back in your inbox",
    optimistic: (client, input) => client.setQueryData<Schemas["InboxOut"]>(["inbox"], (x) => x && { ...x, set_aside: (x.set_aside ?? []).filter((a) => a.id !== input.id) }),
  })
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4, paddingTop: 10 }}>
      <button className="fr-plain fr-hover" onClick={() => setOpen(!open)} style={{ display: "flex", gap: 8, alignItems: "center", padding: "6px 8px", borderRadius: "var(--radius-sm)", fontSize: 12, color: "var(--color-neutral-400)" }} aria-expanded={open}>
        <Icon name={open ? "caret-down" : "caret-right"} size={11} />
        Set aside: {items.length} you have already
      </button>
      {open &&
        items.map((s) => (
          <div key={s.id} style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 8, alignItems: "center", padding: "4px 8px 4px 27px", fontSize: 12 }}>
            <span style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={s.title}>
                {s.title}
              </span>
              <span className="fr-kicker" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={s.why}>
                {s.why}
              </span>
            </span>
            <button className="btn btn-ghost" onClick={() => restore({ id: s.id })} style={{ fontSize: 11.5, padding: "2px 8px" }} title="Not a duplicate: ask me about it">
              Add anyway
            </button>
          </div>
        ))}
    </div>
  )
}

interface DetailProps {
  s: Suggestion
  all: Suggestion[]
  waiting: Suggestion[] // still to answer from the same source, this one too
  resolved: Resolved | null
  together: number // how many were answered in the same go, its Undo takes back all of
  onTouch: () => void // Edit pressed: it stays open
  onResolved: (r: Resolved[], advance?: boolean) => void
  onReopen: () => void
}

function Detail({ s, all, waiting, resolved, together, onTouch, onResolved, onReopen }: DetailProps) {
  const { today } = useShell()
  const { color } = useLook()
  const client = useQueryClient()
  const toast = useToast()
  const presets = usePresets()
  const areas = (useAreas().data ?? []).filter((a) => !a.archived || a.name === s.input.area).map((a) => a.name) // not one you archived, but its own
  const items = useAllItems(true).data ?? []
  const [editing, setEditing] = useState(false)
  const [edits, setEdited] = useState(() => editsOf(s.id))
  const setEdits = (x: Record<string, unknown>) => (keepEdits(s.id, x), setEdited(x))
  const edit = () => (onTouch(), setEditing((x) => !x))
  const accept = useCommand("suggestion_accept", { label: () => "Accepted" })
  const reject = useCommand("suggestion_reject", { label: () => "Rejected" })
  const batch = useCommand("batch_accept", { label: (o) => o.result.message ?? "Accepted" })
  const fields: Record<string, unknown> = { ...(s.input as Record<string, unknown>), ...edits }
  const dup = s.duplicate_of != null ? items.find((i) => i.id === s.duplicate_of) : null
  // Answered at once, the next one open, while Friday saves it (12 Nov: "the acceptances and rejections for the
  // inbox are very very slow"); back as it was if Friday refuses (its toast says why).
  const answer = async (accepted: boolean, send: () => Promise<{ command_id: number | null } | undefined>) => {
    const mine = accepted ? asEdited(s) : s
    onResolved([{ s: mine, accepted, commandId: null }])
    const out = await send()
    if (!out) return onReopen()
    forgetEdits(s.id)
    onResolved([{ s: mine, accepted, commandId: out.command_id }], false)
  }
  const doAccept = () => answer(true, () => accept({ id: s.id, edits: edits as Record<string, never> }))
  const doReject = () => answer(false, () => reject({ id: s.id }))
  /** Everything still waiting from this source: those you've changed first, with your changes, the rest as they are, a
   * document's in one go and the others one by one. Each is answered at once, as one Accept is, and back if Friday
   * refuses it (20 Dec, goal 3: each was shown answered only as Friday answered it, one after another). A changed one
   * refused, those after it wait too: its document would go in with it as it was read (23 Dec, the audit: your changes
   * to the open one were left out, with no word). Not those whose date Friday doubts, until you've looked (24 Dec). */
  const sure = waiting.filter((x) => !x.quotes.doubt || Object.keys(editsOf(x.id)).length > 0)
  const acceptAll = async () => {
    onResolved(sure.map((x) => ({ s: asEdited(x), accepted: true, commandId: null })))
    const changed = sure.filter((x) => Object.keys(editsOf(x.id)).length)
    for (const [n, x] of changed.entries()) {
      const mine = asEdited(x)
      const out = await accept({ id: x.id, edits: editsOf(x.id) as Record<string, never> })
      if (!out) return sure.filter((w) => !changed.slice(0, n).includes(w)).forEach((w) => unanswer(w.id))
      forgetEdits(x.id)
      onResolved([{ s: mine, accepted: true, commandId: out.command_id }], false)
    }
    const rest = sure.filter((x) => !changed.includes(x))
    const batches = [...new Set(rest.map((x) => x.batch).filter((b): b is string => !!b))]
    for (const b of batches) {
      const these = rest.filter((x) => x.batch === b)
      const out = await batch({ batch: b })
      const left = out ? leftWaiting(these, out.result) : these
      if (out) onResolved(these.filter((x) => !left.includes(x)).map((x) => ({ s: x, accepted: true, commandId: out.command_id })), false)
      left.forEach((x) => unanswer(x.id))
    }
    for (const x of rest.filter((x) => !x.batch)) {
      const out = await accept({ id: x.id, edits: {} })
      if (out) onResolved([{ s: x, accepted: true, commandId: out.command_id }], false)
      else unanswer(x.id)
    }
  }
  // Accept, edit, reject: A, E and R unless you changed them (Settings → Shortcuts, 21 Dec)
  const keys = useKeymap()
  useEffect(() => {
    if (resolved) return
    const press = (e: KeyboardEvent) => {
      if (typing(e) || e.repeat) return // held down, one press: the next one is open by then, unread
      const key = pressed(e)
      if (key === keys.inboxAccept) doAccept()
      if (key === keys.inboxReject) doReject()
      if (key === keys.inboxEdit) edit()
    }
    window.addEventListener("keydown", press)
    return () => window.removeEventListener("keydown", press)
  })
  const value = (key: string, v: unknown): string => {
    if (v == null && ["due", "location"].includes(key) && s.command === "edit") return "None any more"
    if (v == null) return key === "duration_min" ? (s.guess_min ? `${dur(s.guess_min)}, Friday’s guess` : "Friday’s guess") : "—"
    if (key === "duration_min") return dur(Number(v))
    if (key === "every") return s.repeat ?? String(v)
    if (key === "area" && !v) return "No tag"
    if (key === "start" && typeof v === "string" && v.includes("T")) return startWhen(v, today) // at your day start too, not the end of the day before
    if (typeof v === "string" && /^\d{4}-\d\d-\d\dT/.test(v)) return when(v, today)
    return String(v)
  }
  const shown = shownFields(fields, s.command, editing, edits)
  const actionLabel = s.command === "drop" ? "Drop it" : dup || s.command === "edit" ? "Update it" : "Accept"
  return (
    <div className="fr-gutter" style={{ overflowY: "auto", minHeight: 0, padding: `24px 28px ${dockRoom(60)}`, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(320px, 100%), 1fr))", gap: 28, alignItems: "start" }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 18, minWidth: 0 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <span style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)" }}>
            <Icon name="sparkle" size={13} style={{ color: "var(--color-accent-300)" }} />
            Found in {s.origin || "a document"}, {s.source}, {when(s.created, today)}
            {s.confidence < 1 && ` · ${Math.round(s.confidence * 100)}% sure${s.quotes.doubt ? `: ${s.quotes.doubt}` : ""}`}
          </span>
          {editing ? (
            <input className="input" value={String(fields.title ?? "")} onChange={(e) => setEdits({ ...edits, title: e.target.value })} aria-label="Title" style={{ fontSize: 22, fontWeight: 600 }} />
          ) : (
            <H size={30}>{String(fields.title ?? s.origin)}</H>
          )}
        </div>
        {dup && (
          <div style={{ display: "grid", gridTemplateColumns: "auto minmax(0,1fr)", gap: 12, padding: "12px 14px", borderRadius: "var(--radius-md)", background: "color-mix(in srgb, var(--fr-mark) 9%, var(--color-bg))", boxShadow: "0 0 0 1px color-mix(in srgb, var(--fr-mark) 28%, transparent)" }}>
            <Icon name="copy" size={18} style={{ color: "var(--fr-warn)", marginTop: 1 }} />
            <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <span style={{ fontWeight: 500 }}>Looks like {dup.title}, already in Friday</span>
              <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>{updateSays(fields, dup, today)} No second copy is added.</span>
            </span>
          </div>
        )}
        <div style={{ display: "flex", flexDirection: "column" }}>
          {shown
            .filter(([k]) => k !== "title" || editing === false)
            .map(([k, label]) => (
              <div key={k} className="fr-row" style={{ display: "grid", gridTemplateColumns: "96px minmax(0,1fr)", gap: 14, padding: "12px 0" }}>
                <span className="fr-kicker" style={{ paddingTop: 2 }}>
                  {label}
                </span>
                <div style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
                  <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    {k === "area" && !!fields.area && <span className="fr-swatch" style={{ background: color(String(fields.area)) }} />}
                    <span className="tnum" style={{ fontWeight: 500 }}>
                      {value(k, fields[k])}
                    </span>
                    {k in edits && edits[k] !== (s.input as Record<string, unknown>)[k] && <span style={{ fontSize: 11, color: "var(--color-accent-300)" }}>edited</span>}
                  </span>
                  {s.quotes[k] && (
                    <span style={{ display: "flex", gap: 8, fontSize: 12, color: "var(--color-neutral-300)", paddingLeft: 10, boxShadow: "inset 2px 0 0 color-mix(in srgb, var(--color-accent) 55%, transparent)" }}>
                      <Icon name="quotes" size={12} style={{ color: "var(--color-accent-400)", marginTop: 2, flex: "none" }} />
                      <span style={{ fontStyle: "italic" }}>{s.quotes[k]}</span>
                    </span>
                  )}
                  {editing && <EditField k={k} value={fields[k]} presets={presets} areas={areas} onChange={(v) => setEdits(withEdit(edits, s.input as Record<string, unknown>, k, v))} />}
                </div>
              </div>
            ))}
        </div>
        {resolved ? (
          <div className="fr-well" style={{ display: "flex", gap: 12, alignItems: "center", padding: "12px 14px" }}>
            <Icon name={resolved.accepted ? "check-circle" : "x-circle"} size={18} style={{ color: resolved.accepted ? "var(--color-accent-300)" : "var(--color-neutral-500)" }} />
            <span style={{ flex: 1 }}>{resolved.accepted ? taken(s).line : "Rejected. It won't come back unless the source changes."}</span>
            {resolved.commandId !== null && (
              // it waits again once Friday's list has it (answers.ts `settled`), and those answered with it
              <button className="btn btn-ghost" onClick={() => void undoAll(client, toast, [resolved.commandId as number])}>
                {together > 1 ? `Undo all ${together}` : "Undo"}
              </button>
            )}
          </div>
        ) : null}
        {resolved && !resolved.accepted ? <TellWhy title={String(fields.title ?? s.origin)} /> : null}
        {!resolved && fields.start != null && fields.end != null && (s.command === "add" || s.command === "edit") && (
          <Effects id={s.id} start={String(fields.start)} end={String(fields.end)} />
        )}
        {!resolved && (
          <>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", paddingTop: 4 }}>
              <button className="btn btn-primary" onClick={doAccept}>
                <Icon name="check" />
                {actionLabel}
                <kbd style={{ marginLeft: 4, font: "inherit", fontSize: 11, opacity: 0.7 }}>{said(keys.inboxAccept)}</kbd>
              </button>
              <button className="btn btn-secondary" onClick={edit}>
                <Icon name="pencil-simple" />
                {editing ? "Done editing" : "Edit"}
                <kbd style={{ marginLeft: 4, font: "inherit", fontSize: 11, opacity: 0.6 }}>{said(keys.inboxEdit)}</kbd>
              </button>
              <button className="btn btn-secondary" onClick={doReject}>
                <Icon name="x" />
                Reject
                <kbd style={{ marginLeft: 4, font: "inherit", fontSize: 11, opacity: 0.6 }}>{said(keys.inboxReject)}</kbd>
              </button>
            </div>
            <span className="fr-kicker">{s.command === "drop" ? "Dropping takes it off your plan; Undo brings it back." : "Accepting adds it and Friday plans it. You can undo it from the plan."}</span>
            {waiting.length > 1 && (
              <span style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", fontSize: 12, color: "var(--color-neutral-400)" }}>
                {waiting.length - 1} more from {s.source}.
                {sure.length > 0 && (
                  <button className="fr-plain fr-link" style={{ fontSize: 12 }} onClick={acceptAll}>
                    {sure.length === waiting.length ? `Accept all ${sure.length}` : `Accept the ${sure.length} Friday is sure of`}
                  </button>
                )}
              </span>
            )}
          </>
        )}
      </div>
      <SourceText s={s} all={all} />
    </div>
  )
}

/** A suggestion as you've changed it: what's accepted, and what its row then says. */
function asEdited(s: Suggestion): Suggestion {
  return { ...s, input: { ...s.input, ...editsOf(s.id) } }
}

/** What answering a suggested event would do (29 Oct: "when i am looking at whether to accept or decline events, can
 * you provide an idea of the repercussions"): accepting, what it clashes with, the work planned in its time (which
 * moves) and the work it makes later, worked out in a few seconds (commands/effects.py); declining, nothing in the
 * plan. At an edited time, that time is weighed. */
function Effects({ id, start, end }: { id: number; start: string; end: string }) {
  const { today } = useShell()
  const effect = useQuery({ queryKey: ["suggestion_effect", id, start, end], queryFn: () => query("suggestion_effect", { id, start, end }), staleTime: 60_000, retry: false })
  const e = effect.data && { event: effect.data.event, clashes: effect.data.clashes ?? [], takes: effect.data.takes ?? [], later: effect.data.later ?? [] }
  const span = (x: { start: string; end: string }) => `${startWhen(x.start, today)}–${clock(x.end)}`
  const line = (icon: string, color: string, text: React.ReactNode) => (
    <span style={{ display: "grid", gridTemplateColumns: "16px minmax(0,1fr)", gap: 8, alignItems: "baseline", fontSize: 13, lineHeight: 1.45 }}>
      <Icon name={icon} size={13} style={{ color, position: "relative", top: 2 }} />
      <span>{text}</span>
    </span>
  )
  const quiet = e?.event && !e.clashes.length && !e.takes.length && !e.later.length
  return (
    <div className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 12, padding: "12px 14px" }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-kicker">If you accept</span>
        {effect.isLoading && line("hourglass-medium", "var(--color-neutral-500)", "Working out what it changes…")}
        {effect.isError && line("warning-circle", "var(--fr-warn)", "Couldn't work out what it changes right now.")}
        {e?.event &&
          e.clashes.map((c) =>
            line("calendar-x", "var(--fr-warn)", <>Clashes with <b style={{ fontWeight: 500 }}>{c.title}</b> ({span(c)})</>),
          )}
        {e?.event && e.takes.length > 0 &&
          line(
            "arrows-left-right",
            "var(--color-neutral-400)",
            <>
              Takes the time planned for {e.takes.map((t, i) => <span key={i}>{i ? ", " : ""}<b style={{ fontWeight: 500 }}>{t.title}</b> ({span(t)})</span>)}; Friday plans {e.takes.length === 1 ? "it" : "them"} elsewhere.
            </>,
          )}
        {e?.event &&
          e.later.map((l) =>
            line("clock-countdown", "var(--fr-now)", <><b style={{ fontWeight: 500 }}>{l.title}</b> finishes about {lateBy(l.hours)} later{l.due ? ` (due ${when(l.due, today)})` : ""}</>),
          )}
        {quiet && line("check-circle", "var(--color-accent-300)", "Nothing else changes.")}
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-kicker">If you decline</span>
        {line("minus-circle", "var(--color-neutral-400)", "Nothing in your plan changes. Friday won't suggest it again unless the email or calendar changes.")}
      </div>
    </div>
  )
}

/** After a reject: say why once, and Friday reads everything after with it (the Rules page keeps it, About you). */
function TellWhy({ title }: { title: string }) {
  const { add } = useNotes()
  const [text, setText] = useState("")
  const [saved, setSaved] = useState(false)
  if (saved)
    return (
      <span className="fr-kicker">
        Friday will remember that. Edit it on <Link className="fr-link" to="/rules">the Rules page</Link>.
      </span>
    )
  const save = async () => {
    setSaved(true)
    setSaved(await add(text)) // refused, the line is back to try again
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>Why not? Say it once and Friday won't suggest things like it again.</span>
      <div style={{ display: "flex", gap: 8 }}>
        <input className="input" value={text} maxLength={300} placeholder={`e.g. “${title}” needs no time from me`} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && text.trim() && save()} style={{ flex: 1, fontSize: 13 }} />
        <button className="btn btn-secondary" disabled={!text.trim()} onClick={save}>
          Remember
        </button>
      </div>
    </div>
  )
}

function EditField({ k, value, presets, areas, onChange }: { k: string; value: unknown; presets: string[]; areas: string[]; onChange: (v: unknown) => void }) {
  if (k === "preset") return <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>{presets.map((p) => <Chip key={p} on={value === p} onClick={() => onChange(p)}>{p}</Chip>)}</div>
  if (k === "area") return <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}><Chip on={!value} onClick={() => onChange("")}>No tag</Chip>{areas.map((a) => <Chip key={a} on={value === a} onClick={() => onChange(a)}>{a}</Chip>)}</div>
  if (k === "duration_min") return <LengthInput value={value == null ? null : Number(value)} onPick={onChange} width={130} />
  if (k === "every") return null
  if (["due", "start", "end", "release"].includes(k)) return <DateTimeInput value={value == null ? null : String(value)} onChange={onChange} time={k === "due" ? "23:59" : "09:00"} label={k} />
  return <input className="input" value={String(value ?? "")} onChange={(e) => onChange(e.target.value || null)} style={{ maxWidth: 280, padding: "4px 8px", minHeight: 0 }} />
}
