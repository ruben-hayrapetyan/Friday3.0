import type { Schemas } from "@/api/client"
import { dur } from "@/lib/format"

/** What a try does to a due it can't meet, as Friday's own words for it have it (commands/fitting.py `late_said`): work
 * planned past it, by how much later; work with no room before it, how much of it that is. */
export function pastDue(x: Schemas["FitLate"]): string {
  if (x.short_h != null) return `${dur(Math.round(x.short_h * 60))} short of its due`
  return `+${dur(Math.round((x.after_h - x.before_h) * 60))} past its due`
}
