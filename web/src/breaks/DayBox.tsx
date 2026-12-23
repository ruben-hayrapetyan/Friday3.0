// A day in a date box: what you type is held until you leave the box or press Enter, then saved whole (23 Dec, the
// audit: a browser gives the box's date at every key, so typing 2026 saved a break starting in the years 2, 20 and 202
// on the way). A day picked from the box's calendar is whole already, and saved at once.

import { useEffect, useRef, useState } from "react"

export function DayBox({ value, onSave, label, min }: { value: string; onSave: (day: string) => void; label: string; min?: string }) {
  const [held, setHeld] = useState<string | null>(null)
  const typing = useRef(false)
  const save = (day: string | null) => {
    typing.current = false
    setHeld(null)
    if (day && day !== value) onSave(day) // blank, or half of a date: back as it was
  }
  const leave = useRef(() => save(held))
  leave.current = () => save(held)
  useEffect(() => () => leave.current(), []) // the dialog closed with the box still being typed in
  return (
    <input
      className="input tnum"
      type="date"
      aria-label={label}
      value={held ?? value}
      min={min}
      onPointerDown={() => (typing.current = false)}
      onKeyDown={(e) => (e.key === "Enter" ? save(held) : (typing.current = true))}
      onChange={(e) => (typing.current ? setHeld(e.target.value) : save(e.target.value))}
      onBlur={() => save(held)}
    />
  )
}
