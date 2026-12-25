// A phone's pages under the thumb (change 1, drawn 25 Dec), as the iPhone app has them: the calendar, the to-dos, meals
// and sleep while you track them, the Inbox, and More, with what the iPhone app leaves to the Mac.
import "./phone.css"
import { Link, useLocation } from "react-router"
import { Icon } from "@/components/fr/controls"
import { useMeals, useSleep } from "@/hooks/queries"
import { DecisionCount } from "@/inbox/Decisions"
import { useInboxCount } from "@/inbox/queries"

const IN_MORE = ["/projects", "/rules", "/insights", "/settings"]

/** The meals and sleep tab's name, by which of them you track; none with neither. */
export function bodyTab(meals: boolean, sleep: boolean): string | null {
  return meals ? "Meals" : sleep ? "Sleep" : null
}

export function Tabs() {
  const { pathname } = useLocation()
  const waiting = useInboxCount()
  const body = bodyTab(!!useMeals().data?.on, !!useSleep().data?.on)
  const here = IN_MORE.some((p) => pathname.startsWith(p)) ? "/more" : pathname
  const tabs = [
    { name: "Calendar", to: "/", icon: "calendar-dots" },
    { name: "To-do", to: "/todo", icon: "check-square" },
    ...(body ? [{ name: body, to: "/body", icon: body === "Sleep" ? "moon" : "fork-knife" }] : []),
    { name: "Inbox", to: "/inbox", icon: "tray", said: waiting ? `Inbox, ${waiting} waiting` : undefined },
    { name: "More", to: "/more", icon: "dots-three" },
  ]
  return (
    <nav className="ph-tabs fr-float" aria-label="Pages" data-tour="nav" style={{ gridTemplateColumns: `repeat(${tabs.length}, minmax(0, 1fr))` }}>
      {tabs.map(({ name, to, icon, said }) => (
        <Link key={name} to={to} data-tab={name} data-tour={`tab-${name}`} aria-label={said} aria-current={here === to ? "page" : undefined}>
          <Icon name={icon} size={21} fill={here === to} />
          <span>{name}</span>
          {said && <DecisionCount n={waiting} style={{ position: "absolute", top: 3, left: "calc(50% + 6px)" }} />}
        </Link>
      ))}
    </nav>
  )
}
