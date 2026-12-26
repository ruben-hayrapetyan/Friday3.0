// Projects & exams, Rules, Insights and Settings in Friday's iPhone app (26 Dec, the user: "Behind the eye, top left.
// don't show this without a mac"): the same pages as on your Mac, laid out for a phone, with none of the shell round
// them. The calendar, To-do, the Inbox and the timer are the app's own.

import { type QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { useEffect } from "react"
import { HashRouter, Navigate, Route, Routes, useLocation, useNavigate } from "react-router"
import { errorWords } from "@/api/client"
import { useServerEvents } from "@/api/events"
import { BreakDialog } from "@/breaks/BreakDialog"
import { ErrorBoundary } from "@/components/ErrorBoundary"
import { Notice } from "@/components/Notice"
import { Toasts } from "@/components/Toasts"
import { useClockSetting, useDayStart, useToday } from "@/hooks/following"
import { useSettings } from "@/hooks/queries"
import { InsightsPage } from "@/insights/InsightsPage"
import { ProjectsV2Page } from "@/projects-v2/ProjectsV2Page"
import { RulesPage } from "@/rules/RulesPage"
import { SettingsPage } from "@/settings/SettingsPage"
import { ShellProvider, useShell } from "@/shell/ShellContext"
import { LookProvider } from "@/theme/LookProvider"
import { placeIn } from "./places"
import { tell } from "./wire"

export function PhonePages({ client }: { client: QueryClient }) {
  return (
    <QueryClientProvider client={client}>
      <Toasts>
        <LookProvider>
          <HashRouter>
            <ErrorBoundary whole>
              <Root />
            </ErrorBoundary>
          </HashRouter>
        </LookProvider>
      </Toasts>
    </QueryClientProvider>
  )
}

/** Longer than what's kept on the phone takes to come: past it, the page waits for your Mac, and says so. */
const KEPT_MS = 250

function Root() {
  useServerEvents()
  useDayStart()
  useClockSetting()
  const settings = useSettings()
  const today = useToday()
  const here = !!settings.data
  // the app shows the page once there's something to look at, so it never opens on a blank one or in another look
  useEffect(() => {
    const timer = setTimeout(() => tell({ drawn: true }), here ? 0 : KEPT_MS)
    return () => clearTimeout(timer)
  }, [here])
  if (here)
    return (
      <ShellProvider today={today}>
        <Frame />
      </ShellProvider>
    )
  if (!settings.isError) return <Notice>Asking your Mac…</Notice>
  return (
    <Notice>
      <span style={{ display: "grid", gap: 14, justifyItems: "center", padding: 24, textAlign: "center", textWrap: "pretty" }}>
        {errorWords(settings.error)}
        <button className="btn btn-secondary" onClick={() => void settings.refetch()}>
          Try again
        </button>
      </span>
    </Notice>
  )
}

function Frame() {
  const { layout, breakEdit, setBreakEdit } = useShell()
  const location = useLocation()
  return (
    <>
      <div data-layout={layout.mode} data-tight={layout.tight || undefined} data-app="" style={{ height: "100dvh", display: "grid", gridTemplateColumns: "minmax(0,1fr)", position: "relative" }}>
        <main>
          <ErrorBoundary resetKey={location.pathname}>
            <Routes>
              <Route path="/projects" element={<ProjectsV2Page />} />
              <Route path="/exams" element={<Navigate to="/projects" replace />} />
              <Route path="/rules" element={<RulesPage />} />
              <Route path="/insights" element={<InsightsPage />} />
              <Route path="/settings/:section?" element={<SettingsPage />} />
              <Route path="*" element={<Elsewhere />} />
            </Routes>
          </ErrorBoundary>
        </main>
      </div>
      {breakEdit && <BreakDialog edit={breakEdit} onClose={() => setBreakEdit(null)} />}
    </>
  )
}

/** A link to a place that's the app's own (a day on the calendar, a to-do): the app opens it, and the page is back where
 * it was for when you return. */
function Elsewhere() {
  const location = useLocation()
  const navigate = useNavigate()
  const { event, setEvent, place } = useShell()
  useEffect(() => {
    tell({ go: placeIn(location, event?.start ?? place.first) })
    setEvent(null)
    navigate(-1)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}
