// More (change 1, drawn 25 Dec): on a phone, the pages the tabs have no room for, then what changes the plan, which a
// wide window has in the Plan menu.
import { Navigate, useNavigate } from "react-router"
import { Icon } from "@/components/fr/controls"
import { dockRoom } from "@/now/dockRoom"
import { usePlanThings } from "@/plan/things"
import { useShell } from "@/shell/ShellContext"

type Row = { icon: string; label: string; note: string; run: () => void }

export function MorePage() {
  const { layout, setDialog, setBreakEdit } = useShell()
  const navigate = useNavigate()
  const [whatIf, ...plan] = usePlanThings()
  if (!layout.phone) return <Navigate to="/" replace />
  const page = (icon: string, label: string, note: string, to: string): Row => ({ icon, label, note, run: () => navigate(to) })
  const pages = [
    page("tree-structure", "Projects & exams", "What each still needs, step by step", "/projects"),
    page("sliders-horizontal", "Rules", "How your week is planned", "/rules"),
    page("chart-line", "Insights", "Where your time goes, and how your guesses do", "/insights"),
    whatIf,
    page("gear-six", "Settings", "Look, calendars, hours", "/settings"),
  ]
  const rest = [
    { icon: "magnifying-glass", label: "Search", note: "To-dos, events, projects, settings", run: () => setDialog("search") },
    { icon: "island", label: "Breaks", note: "Days off, and what you'd still like to do", run: () => setBreakEdit({ pickDays: true }) },
    ...plan,
  ]
  return (
    <>
      <div className="fr-page-head">
        <span className="fr-h fr-title">More</span>
      </div>
      <div className="fr-panel ph-more" style={{ paddingBottom: dockRoom(150) }}>
        <Rows of={pages} />
        <Rows of={rest} />
      </div>
    </>
  )
}

const Rows = ({ of }: { of: Row[] }) => (
  <div className="ph-rows">
    {of.map((r) => (
      <button key={r.label} onClick={r.run}>
        <Icon name={r.icon} size={20} />
        <span>
          {r.label}
          <small>{r.note}</small>
        </span>
        <Icon name="caret-right" size={13} />
      </button>
    ))}
  </div>
)
