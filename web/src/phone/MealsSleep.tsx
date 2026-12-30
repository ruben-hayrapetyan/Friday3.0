// Meals and sleep on a phone, tapped where the iPhone app has them (change 1, drawn 25 Dec; iPhone/Sources/
// MealsSleep.swift): the tap it's time for, a nap or any other meal, then today's meals and the last week's nights. What
// Friday makes of them is Insights', a tap away.
import { type ReactNode, useState } from "react"
import { Link, Navigate } from "react-router"
import { insightsTab } from "@/body/BodyPage"
import { mealLabel } from "@/body/mealNames"
import { Icon } from "@/components/fr/controls"
import { useMeals, useSleep } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { clock, clockSpan, dayNamed, dur } from "@/lib/format"
import { useBreaks } from "@/now/breaks"
import { MealTap, SleepTap } from "@/now/Dock"
import { dockRoom } from "@/now/dockRoom"
import { useShell } from "@/shell/ShellContext"

const KINDS = ["breakfast", "lunch", "dinner", "snack"] as const

export function MealsSleep() {
  const meals = useMeals()
  const sleep = useSleep()
  const both = !!meals.data?.on && !!sleep.data?.on
  if (meals.data && sleep.data && !meals.data.on && !sleep.data.on) return <Navigate to={insightsTab("sleep")} replace /> // turned on there
  return (
    <>
      <div className="fr-page-head">
        <span className="fr-h fr-title">{both ? "Meals & sleep" : meals.data?.on ? "Meals" : "Sleep"}</span>
      </div>
      <div className="fr-panel ph-more" style={{ paddingBottom: dockRoom(150) }}>
        {meals.data?.on && <Meals />}
        {sleep.data?.on && <Sleep />}
      </div>
    </>
  )
}

function Meals() {
  const { today } = useShell()
  const meals = useMeals().data!
  const start = useCommand("meal_start", { label: (o) => o.result.message ?? "Saved" })
  const [busy, setBusy] = useState(false)
  const eaten = (meals.days?.find((d) => d.date === today)?.meals ?? []).filter((m) => m.skipped || m.end) // one going on is the tap above
  return (
    <Card icon="fork-knife" title="Meals" to={insightsTab("meals")}>
      <MealTap />
      {!meals.eating && (
        <div className="ph-choices" role="group" aria-label={meals.next ? "Eating something else" : "Eating now"}>
          {KINDS.map((kind) => (
            <button key={kind} className="btn btn-secondary" disabled={busy} onClick={async () => (setBusy(true), await start({ kind }), setBusy(false))}>
              {mealLabel(kind)}
            </button>
          ))}
        </div>
      )}
      <Facts of={eaten.map((m) => [mealLabel(m.kind, m.nth), m.skipped ? "skipped" : m.start && m.end ? clockSpan(m.start, m.end) : "", m.minutes ? dur(m.minutes) : ""])} />
    </Card>
  )
}

function Sleep() {
  const { today } = useShell()
  const sleep = useSleep().data!
  const { nap } = useBreaks()
  const nights = (sleep.nights ?? []).filter((n) => n.bed || n.up).slice(0, 7)
  return (
    <Card icon="moon" title="Sleep" to={insightsTab("sleep")}>
      <SleepTap />
      {nap && (
        <div className="ph-choices">
          <button className="btn btn-secondary" onClick={() => void nap()}>
            Take a nap
          </button>
        </div>
      )}
      <Facts of={nights.map((n) => [dayNamed(n.date, today), `${n.bed ? clock(n.bed) : "—"}–${n.up ? clock(n.up) : "—"}`, n.slept_min ? dur(n.slept_min) : ""])} />
    </Card>
  )
}

const Card = ({ icon, title, to, children }: { icon: string; title: string; to: string; children: ReactNode }) => (
  <section className="ph-card" aria-label={title}>
    <h2 className="fr-h">
      <Icon name={icon} size={17} />
      {title}
      <Link className="fr-link" to={to}>
        What's usual
      </Link>
    </h2>
    {children}
  </section>
)

const Facts = ({ of }: { of: string[][] }) =>
  of.length ? (
    <div className="ph-facts">
      {of.map(([name, when, long], i) => (
        <div key={i}>
          <span>{name}</span>
          <span className="tnum">{when}</span>
          <span className="tnum">{long}</span>
        </div>
      ))}
    </div>
  ) : null
