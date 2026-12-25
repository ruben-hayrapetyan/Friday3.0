// A line of what's on your plate as Friday read it (`plate_line`, commands/plate.py): in the first minute's box and a
// phone's + (phone/AddSheet.tsx).
import "./firstMinute.css"
import type { Schemas } from "@/api/client"
import { clockSpan, clockTime, dayNamed, dueDay, dur } from "@/lib/format"

type Line = Schemas["PlateLineOut"]
export type Day = NonNullable<Schemas["PlateLineInput"]["day"]>

const DAYS: { id: Day; short: string; name: string }[] = [
  { id: "mon", short: "Mon", name: "Monday" },
  { id: "tue", short: "Tue", name: "Tuesday" },
  { id: "wed", short: "Wed", name: "Wednesday" },
  { id: "thu", short: "Thu", name: "Thursday" },
  { id: "fri", short: "Fri", name: "Friday" },
  { id: "sat", short: "Sat", name: "Saturday" },
  { id: "sun", short: "Sun", name: "Sunday" },
]
/** What a line reads as, beside its name. */
export function saidOf(line: Line, today: string): string {
  if (line.kind === "plan") {
    const long = line.minutes ? `${line.guessed ? "~" : ""}${dur(line.minutes)}, ` : ""
    return long + (line.due ? `due ${dayNamed(dueDay(line.due), today)}` : "whenever there's time")
  }
  if (!line.start || !line.end) return ""
  if (line.kind === "every") {
    const on = line.days ?? []
    const days = on.length === 7 ? "Every day" : on.map((d) => DAYS[d].short).join(", ")
    return `${days}, ${clockSpan(line.start, line.end)}`
  }
  const anHour = Number(line.end.slice(0, 2)) - Number(line.start.slice(0, 2)) === 1 && line.end.slice(3) === line.start.slice(3)
  return `${line.date ? dayNamed(line.date, today) : ""}, ${anHour ? clockTime(line.start) : clockSpan(line.start, line.end)}`
}

/** The question only you can answer, with a day to press. */
export function DayAsked({ doubt, onPick }: { doubt: string; onPick: (day: Day) => void }) {
  return (
    <div className="fm-ask">
      <span>{doubt}</span>
      <span className="fm-days">
        {DAYS.map((d) => (
          <button key={d.id} type="button" className="btn btn-secondary" aria-label={d.name} onClick={() => onPick(d.id)}>
            {d.short}
          </button>
        ))}
      </span>
    </div>
  )
}
