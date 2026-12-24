// A due date that counts down within its day and counts up, in red, once past (personal's). A
// routine's "due" is only the end of its window (lunch by 2:30pm): past it, it isn't late work, so it says it wasn't
// recorded, quietly, rather than hours "over" in red (27 Oct: lunch and dinner were always overtime). Work that's done
// has its due as a plain date (24 Dec, the audit: finished on time, it was "3d over" in red, and more every day).

import { useClock } from "@/hooks/useClock"
import { clockTime, dayLabel, dueLabel, when } from "@/lib/format"
import { useShell } from "@/shell/ShellContext"

export function DueLabel({ due, prefix = "Due ", routine = false, done = false }: { due: string; prefix?: string; routine?: boolean; done?: boolean }) {
  const now = useClock()
  const { today } = useShell()
  const { text, tone } = done ? { text: when(due, today), tone: "plain" as const } : dueLabel(due, now, today)
  if (routine && tone !== "plain")
    return (
      <span className="tnum" style={{ color: "var(--color-neutral-500)" }} title="Tick it off, or log it in Insights → Meals when it's a meal">
        {tone === "over" ? "not recorded" : `until ${clockTime(due.slice(11, 16))}`}
      </span>
    )
  const color = tone === "over" ? "var(--fr-due)" : tone === "soon" ? "var(--fr-warn)" : undefined
  return (
    <span className="tnum" style={{ color }} title={`Due ${dayLabel(due.slice(0, 10))}, ${clockTime(due)}`}>
      {tone === "plain" ? `${prefix}${text}` : text}
    </span>
  )
}
