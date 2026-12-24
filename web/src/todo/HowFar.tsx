// How far a change to a repeating to-do goes (24 Dec, the user's answer): it's made and shown at once for this one, and
// the row under it asks: "Just this one", or "From this one on", which changes the later ones too. Each field you
// change has a row of its own, so two changed one after the other are two answers. Undo takes back either: the later
// ones first, then this one's.

import { useCallback, useEffect, useRef, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import type { CommandInput, Item } from "@/api/client"
import { useToast } from "@/components/Toasts"
import { Seg } from "@/components/fr/controls"
import { onUndone, rememberTogether, runCommand, undoAll } from "@/hooks/useCommand"
import { dayNamed, dueDay } from "@/lib/format"

/** The fields one time of a repeat can have as its own, and how each is named to someone who hears the page. */
const NAMED = { title: "name", area: "tag", preset: "kind", due: "due", firmness: "deadline", expires: "choice after it's due", background: "choice to run by itself", duration_min: "estimate" } as const
type Field = keyof typeof NAMED
type Given = Pick<CommandInput<"edit">, Field>

/** A change sent: for this one alone, or from this one on. `id` is what undoes it, once Friday has answered. */
interface Step {
  key: number
  field: Field
  given: Given
  later: boolean
  sent: Promise<number | null>
  id?: number
  leaving?: boolean // being taken back: shown as gone already
}

let keys = 0
const stays = (steps: Step[], field: Field) => steps.filter((s) => s.field === field && !s.leaving)
/** The answers of one field that go on now, oldest first: "From this one on", and what was changed since. */
function laterNow(steps: Step[], field: Field): Step[] {
  const all = stays(steps, field)
  return all.slice(all.map((s) => s.later).lastIndexOf(false) + 1)
}

/** Changes to `item` from its details, and the row under each. */
export function useHowFar(item: Item | undefined, today: string) {
  const client = useQueryClient()
  const toast = useToast()
  const [steps, setSteps] = useState<Step[]>([])
  const now = useRef({ item, steps })
  now.current = { item, steps }
  const set = useCallback((to: (steps: Step[]) => Step[]) => {
    now.current.steps = to(now.current.steps) // read by the next press, drawn or not
    setSteps(now.current.steps)
  }, [])

  // Undone from a toast or with ⌘Z: its answer goes with it; this one's own change, the later ones' too
  useEffect(
    () =>
      onUndone((id) => {
        const gone = now.current.steps.find((s) => s.id === id)
        if (!gone) return
        const with_it = gone.later || gone.leaving ? [] : laterNow(now.current.steps, gone.field).filter((s) => s.id)
        set((all) => all.filter((s) => s !== gone).map((s) => (with_it.includes(s) ? { ...s, leaving: true } : s)))
        if (with_it.length) void undoAll(client, toast, with_it.map((s) => s.id as number))
      }),
    [client, toast, set],
  )

  const send = useCallback(
    (id: number, field: Field, given: Given, from: string | null) => {
      const sent = runCommand(client, toast, "edit", { id, ...given, ...(from ? { from_date: from } : {}) }, { label: () => "Saved" })
      const key = ++keys
      const repeats = now.current.item?.id === id && now.current.item.series_id != null && now.current.item.status === "todo"
      if (repeats) set((all) => [...all, { key, field, given, later: !!from, sent: sent.then((out) => out?.command_id ?? null) }])
      void sent.then((out) => set((all) => (out ? all.map((s) => (s.key === key ? { ...s, id: out.command_id ?? undefined } : s)) : all.filter((s) => s.key !== key))))
      return sent
    },
    [client, toast, set],
  )

  /** One field changed: for this one, or as far as you last said for it. */
  const change = useCallback(
    (given: Given) => {
      const { item, steps } = now.current
      const field = Object.keys(given)[0] as Field
      if (!item) return Promise.resolve(undefined)
      const later = asks(item, given) && laterNow(steps, field).length > 0
      return send(item.id, field, given, later ? startsOn(item, today) : null)
    },
    [send, today],
  )

  const say = async (field: Field, later: boolean) => {
    if (!item) return
    const its = stays(now.current.steps, field)
    const last = its.at(-1)
    const far = laterNow(now.current.steps, field)
    if (!last || later === far.length > 0) return
    if (later) return void send(item.id, field, last.given, startsOn(item, today))
    const own = its.filter((s) => !s.later).at(-1)
    set((all) => all.map((s) => (far.includes(s) ? { ...s, leaving: true } : s)))
    const ids = (await Promise.all(far.map((s) => s.sent))).filter((id) => id !== null)
    if (ids.length) await undoAll(client, (t) => t.message !== "Undone" && toast(t), ids)
    // what couldn't be taken back still stands, and the row says so
    set((all) => all.map((s) => (s.leaving ? { ...s, leaving: false } : s)))
    if (laterNow(now.current.steps, field).length) return
    if (own && JSON.stringify(own.given) !== JSON.stringify(last.given)) return void send(item.id, field, last.given, null)
    const mine = await own?.sent
    if (!mine) return
    rememberTogether([mine]) // what stands now is this one's change: Undo and ⌘Z mean it
    toast({ message: "Saved", action: { label: "Undo", run: () => void undoAll(client, toast, [mine]) } })
  }

  const row = (field: Field) => {
    const last = stays(steps, field).at(-1)
    if (!item || !last || item.status !== "todo") return null
    return <Row key={field} field={field} item={item} today={today} given={last.given} later={laterNow(steps, field).length > 0} onSay={(later) => void say(field, later)} />
  }
  return { change, row }
}

/** Whether it can go further than this one: not from here for a calendar's own repeat, and a due can't be taken off a
 * repeat, whose times each end with their own. */
const asks = (item: Item, given: Given) => !item.calendar_repeat && !("due" in given && given.due === null)

/** The day the change starts on when it goes on: the one its repeat has it on, wherever you moved it. */
const startsOn = (item: Item, today: string) => item.occurrence_date ?? today

/** The day you know it by: the one it's due on, else the one it opens on. */
const dayOf = (item: Item, today: string) => dayNamed(item.due ? dueDay(item.due) : (item.start ?? item.release ?? startsOn(item, today)).slice(0, 10), today)

function Row({ field, item, today, given, later, onSay }: { field: Field; item: Item; today: string; given: Given; later: boolean; onSay: (later: boolean) => void }) {
  const can = asks(item, given)
  const words = !can
    ? item.calendar_repeat
      ? "Just this one. It repeats in its calendar, where the others are changed."
      : `Just this one. Every other ${item.title} keeps its due.`
    : later
      ? `Every ${item.title} from ${dayOf(item, today)}`
      : `${item.title}, ${dayOf(item, today)}`
  return (
    <div data-how-far={field} className="fr-well" style={{ gridColumn: "1 / -1", display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, padding: "8px 10px" }}>
      <span role="status" style={{ flex: "1 1 140px", minWidth: 0, fontSize: 13, overflowWrap: "anywhere", color: can ? undefined : "var(--color-neutral-400)" }}>
        {words}
      </span>
      {can && (
        <Seg
          options={[
            { value: "this", label: "Just this one" },
            { value: "later", label: "From this one on" },
          ]}
          value={later ? "later" : "this"}
          onPick={(v) => onSay(v === "later")}
          label={`How far its new ${NAMED[field]} goes`}
        />
      )}
    </div>
  )
}
