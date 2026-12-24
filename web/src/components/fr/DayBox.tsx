// When a box that saves by itself saves (23 Dec, the audit). A browser gives a date box's date at every key that makes
// one: typing 21 over an exam's day saved the 2nd on the way, which pulled its prep there, and typing a year saved the
// years 2, 20 and 202. One rule for every date, time and number box: what's typed is held, and saved once when it's
// finished: on Enter, or on leaving the box. Picked and not typed (a day in the box's calendar, a number's arrows), it's
// whole already, and saved at once. TimeInput and todo/Pickers' LengthInput keep the same rule for words typed.

import { type ChangeEvent, type CSSProperties, type KeyboardEvent, useEffect, useRef, useState } from "react"

const filled = (value: string) => value !== ""

/** Words that came with no key pressed (dictated, or a menu's Paste or Cut): the browser says what kind of change it
 * is. A day or a number picked says none (24 Dec: half of what you dictated was saved, and what you cut was put back). */
const comesAsWords = (e: Event) => !!(e as InputEvent).inputType

/** The rule, as the props of an <input> that shows `value` and hands what's finished to `onSave`: only a new value, and
 * only one `reads` takes (by default, any but blank); anything else puts back the one there was, as Escape does. */
export function useTyped(value: string, onSave: (value: string) => void, reads: (value: string) => boolean = filled) {
  const [held, setHeld] = useState<string | null>(null) // what's typed and not saved yet
  const typing = useRef(false) // the last thing done to the box was a key, not a press on it
  const box = useRef<HTMLInputElement | null>(null)
  const save = (typed: string | null) => {
    typing.current = false
    setHeld(null)
    // half of a date reads as blank too (`badInput`): put back, not taken out, however you finish (24 Dec, the audit:
    // leaving the box put it back, and Return took the due out)
    const half = typed === "" && box.current?.validity?.badInput
    if (typed !== null && !half && typed !== value && reads(typed)) onSave(typed)
  }
  const leave = useRef(() => {})
  leave.current = () => save(held)
  useEffect(() => () => leave.current(), []) // what it's in closed with the box still being typed in
  return {
    value: held ?? value,
    onPointerDown: () => (typing.current = false),
    onChange: (e: ChangeEvent<HTMLInputElement>) => {
      box.current = e.target
      if (typing.current || comesAsWords(e.nativeEvent)) setHeld(e.target.value)
      else save(e.target.value)
    },
    onKeyDown: (e: KeyboardEvent<HTMLInputElement>) => {
      if (e.key === "Enter") return save(held)
      if (e.key === "Escape") {
        if (held === null) return // nothing typed: what it's in closes
        e.stopPropagation() // the first Escape puts back what was there
        typing.current = false
        return setHeld(null)
      }
      typing.current = true
    },
    onBlur: () => save(held),
  }
}

/** A day ("YYYY-MM-DD") in a date box, saved by the rule above; one before `min` isn't, nor is a blank one. */
export function DayBox({ value, onSave, label, min, className = "input tnum", style }: { value: string; onSave: (day: string) => void; label: string; min?: string; className?: string; style?: CSSProperties }) {
  const typed = useTyped(value, onSave, (day) => filled(day) && (!min || day >= min))
  return <input className={className} type="date" aria-label={label} min={min} style={style} {...typed} />
}
