// What you just chose in an open card, shown at once and until Friday's own answer: `read` is when what the card shows
// was read. It holds while Friday is told, then until something read after that; refused, it goes. So a choice undone
// (⌘Z, another device) is gone from the card once the page reads what is so now (23 Dec, the audit).

import { useRef, useState } from "react"

interface Said<T> {
  value: T
  until: number // ms: over once what's read is newer
}

export function useSaid<T>(read: number): { shown: T | undefined; last: T | undefined; say: (value: T, saved: Promise<unknown>) => void } {
  const [said, setSaid] = useState<Said<T> | null>(null)
  const mine = useRef(0)
  const say = (value: T, saved: Promise<unknown>) => {
    const n = ++mine.current
    setSaid({ value, until: Infinity })
    void saved.then((out) => n === mine.current && setSaid(out ? { value, until: Date.now() } : null)) // a newer choice has its own answer coming
  }
  return { shown: said && read <= said.until ? said.value : undefined, last: said?.value, say }
}
