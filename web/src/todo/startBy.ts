import { when } from "@/lib/format"

/** When to start to finish on time, in words (27 Oct: a bare ⚠ said nothing until you hovered over it): "start by
 * 6pm", "start now" once that's close, and what can't fit any more says that, as the morning brief does. */
export function startBy(alert: { kind: string; latest_start: string }, today: string): { tag: string; title: string } {
  if (alert.kind === "triage") return { tag: "doesn't fit before its due", title: "It needs more time than is free before its due" }
  if (alert.kind !== "soon") return { tag: "start now", title: "Start now to finish it on time" }
  const by = when(alert.latest_start, today)
  return { tag: `start by ${by}`, title: `Start by ${by} to finish it on time` }
}
