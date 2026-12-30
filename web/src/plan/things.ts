// What changes the plan, each with what it does: the Plan menu's rows, and on a phone the More tab's (phone/MorePage.tsx).
import { useLocation, useNavigate } from "react-router"
import { AI_HERE } from "@/host"
import { usePaces } from "@/hooks/queries"
import { weekday } from "@/lib/format"
import { useAi } from "@/settings/AiConnect"
import { type Pop, useShell } from "@/shell/ShellContext"
import { whatIf } from "@/whatif/store"

export type Thing = { icon: string; label: string; note: string; run: () => void }

/** Each opens over the calendar, brought there first from any other page. */
export function usePlanThings(): Thing[] {
  const { pop, setPop, setDialog, askClaude } = useShell()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const ai = useAi()
  const paces = usePaces().data
  const there = (open: () => void) => () => (pathname !== "/" && navigate("/"), open())
  const popped = (which: NonNullable<Pop>) => there(() => setPop(pop === which ? null : which))
  return [
    { icon: "flask", label: "What if", note: "Try changes and see what they cost, kept only if you say", run: there(() => whatIf.start()) },
    ...(AI_HERE ? [{ icon: "sparkle", label: `Ask ${ai.name}`, note: ai.none ? "Choose an AI first, in Settings" : "Say what you want changed", run: there(() => askClaude()) }] : []),
    { icon: "shuffle", label: "Other ways", note: "Two more ways to plan the same work", run: there(() => setDialog("ways")) },
    { icon: "hand-palm", label: "Shove", note: "Take back a stretch of time", run: popped("shove") },
    { icon: "gauge", label: "Pace", note: paces ? `${paceLabel(paces)} · or take a break` : "Push harder, ease off, or take a break", run: popped("pace") },
    { icon: "sun-horizon", label: "Morning brief", note: "Today at a glance", run: there(() => setDialog("brief")) },
    { icon: "clock-counter-clockwise", label: "What changed", note: "What the last replan moved, and why", run: there(() => setDialog("changes")) },
  ]
}

function paceLabel(p: { now_label: string; period_end: string | null }): string {
  return p.period_end ? `${p.now_label} · to ${weekday(p.period_end.slice(0, 10))}` : p.now_label
}
