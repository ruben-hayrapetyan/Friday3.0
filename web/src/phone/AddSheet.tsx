// + on a phone (change 1, drawn 25 Dec): one line in your words, what Friday made of it under it, and Add. The same
// reading as the first minute's box (dialogs/FirstMinute.tsx), so a day it can't tell is asked for here too.
import { useQuery } from "@tanstack/react-query"
import { useDeferredValue, useEffect, useState } from "react"
import { createPortal } from "react-dom"
import { query, type Schemas } from "@/api/client"
import { H, Icon } from "@/components/fr/controls"
import { type Day, DayAsked, saidOf } from "@/dialogs/PlateLine"
import { useDialogKeys } from "@/dialogs/Dialogs"
import { useCommand } from "@/hooks/useCommand"
import { useDate } from "@/hooks/useClock"

/** + and its sheet. */
export function AddButton() {
  const [adding, setAdding] = useState(false)
  return (
    <>
      <button className="btn btn-icon btn-ghost ph-round" onClick={() => setAdding(true)} aria-label="Add">
        <Icon name="plus" size={18} />
      </button>
      {adding && <AddSheet onClose={() => setAdding(false)} />}
    </>
  )
}

function AddSheet({ onClose }: { onClose: () => void }) {
  const today = useDate()
  const box = useDialogKeys(onClose)
  const [text, setText] = useState("")
  const [day, setDay] = useState<Day>()
  const add = useCommand("plate_save", { label: (o) => o.result.message ?? "Added" })
  const [saving, setSaving] = useState(false)
  const line = useDeferredValue(text).trim()
  const read = useQuery({ queryKey: ["plate_line", line, day ?? null], queryFn: () => query("plate_line", { text: line, day }), enabled: !!line, staleTime: Infinity, retry: false })
  const got = line ? read.data : undefined
  const ready = !!got && !got.doubt && line === text.trim() && !saving
  const save = async () => {
    setSaving(true)
    if (await add({ lines: [{ text: line, day }] })) onClose()
    else setSaving(false)
  }
  const lifted = useKeyboard()
  return createPortal(
    <div className="ph-shade" onClick={(e) => e.target === e.currentTarget && onClose()} style={{ paddingBottom: lifted }}>
      <div ref={box} tabIndex={-1} className="ph-sheet" role="dialog" aria-modal="true" aria-labelledby="ph-add">
        <H size={17} id="ph-add">
          Add
        </H>
        <form onSubmit={(e) => (e.preventDefault(), ready && void save())}>
          <input className="input" autoFocus autoComplete="off" enterKeyHint="done" aria-label="Add a to-do or event" placeholder="Essay 3h due Friday" value={text} onChange={(e) => (setText(e.target.value), setDay(undefined))} />
          <div className="ph-read" aria-live="polite">
            {!got ? "A to-do or an event, in your words." : got.doubt ? <DayAsked doubt={got.doubt} onPick={setDay} /> : `${got.kind === "plan" ? "To-do" : "Event"}: ${[got.title, saidOf(got as Schemas["PlateLineOut"], today)].filter(Boolean).join(", ")}`}
          </div>
          <button type="submit" className="btn btn-primary" disabled={!ready}>
            Add
          </button>
        </form>
      </div>
    </div>,
    document.body,
  )
}

/** How much of the window's foot the on-screen keyboard covers: an iPhone's lies over the page, sheet and all. */
function useKeyboard(): number {
  const [covered, setCovered] = useState(0)
  useEffect(() => {
    const seen = window.visualViewport
    if (!seen) return
    const say = () => setCovered(Math.max(0, Math.round(window.innerHeight - seen.height - seen.offsetTop)))
    say()
    seen.addEventListener("resize", say)
    seen.addEventListener("scroll", say)
    return () => (seen.removeEventListener("resize", say), seen.removeEventListener("scroll", say))
  }, [])
  return covered
}
