import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { HashRouter } from "react-router"
import { useServerEvents } from "@/api/events"
import { CouldNotStart, IN_PAGE } from "@/api/wire"
import { ErrorBoundary } from "@/components/ErrorBoundary"
import { Toasts } from "@/components/Toasts"
import { readStatus, useCalendar, useSettings } from "@/hooks/queries"
import { nowMin } from "@/hooks/useClock"
import { useOnLinux } from "@/host"
import { setClock } from "@/lib/clock"
import { setDayStart } from "@/lib/dayStart"
import { fromMin } from "@/lib/time"
import { Shell } from "@/shell/Shell"
import { ShellProvider } from "@/shell/ShellContext"
import { TermsGate, useTerms } from "@/terms/TermsGate"
import { LookProvider } from "@/theme/LookProvider"

/** How every read is made. `networkMode`: Friday's server is on this computer, so no Wi-Fi is no reason to wait (23 Dec,
 * the audit: with none, every read stopped, and a page showed nothing new and never finished loading). */
export const READS = { staleTime: 30_000, retry: 1, networkMode: "always" } as const
export const client = new QueryClient({ defaultOptions: { queries: READS } })

export default function App() {
  return <Friday client={client} />
}

/** The whole app over a query cache of its own (the screen tests give each test a fresh one). */
export function Friday({ client }: { client: QueryClient }) {
  return (
    <QueryClientProvider client={client}>
      {/* round the look, so a look that can't be saved says why (23 Dec, the audit: it flipped back without a word) */}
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

/** Your day start, given to the helpers that place things by day (lib/dayStart.ts): set while rendering, so what
 * draws below already follows it. */
export function useDayStart(): void {
  const settings = useSettings().data as Record<string, { day_start?: string }> | undefined
  setDayStart(settings?.time?.day_start)
}

/** Your clock, given to the helpers that write times (lib/clock.ts): set while rendering, as the day start is, so a
 * change of clock shows on everything drawn below at once. */
export function useClockSetting(): void {
  const settings = useSettings().data as { clock?: unknown } | undefined
  setClock(settings?.clock)
}

function Root() {
  useServerEvents()
  useDayStart()
  useClockSetting()
  const status = useStatusUntilReady()
  const onLinux = useOnLinux()
  const terms = useTerms()
  const today = useToday()
  // Only when it has never answered: one failed read took the whole page away, and with it what you were writing (23
  // Dec, the audit). With a page to show, it stays, and says it's reconnecting (shell/ReplanStatus).
  const unstarted = status.error instanceof CouldNotStart ? status.error : null // inside this page: opened again, not asked again
  if (unstarted || (!status.data && status.errorUpdateCount > 0)) {
    return (
      <Notice>
        <span style={{ display: "grid", gap: 14, justifyItems: "center" }}>
          {unstarted ? unstarted.message : "Friday isn't answering. It may be starting again."}
          <button className="btn btn-secondary" onClick={() => (unstarted ? location.reload() : void status.refetch())}>
            Try again
          </button>
        </span>
      </Notice>
    )
  }
  // on Linux opening Friday sets it up (Linux/friday-open): a page from before that has to say so (23 Dec, the audit)
  if (status.data && !status.data.ready) return <Notice>{onLinux ? "Friday isn't set up yet: open it from your app menu." : "Friday is getting ready…"}</Notice>
  // Friday's terms come first, for everyone (C71): nothing else shows until they're accepted.
  if (terms.isPending) return <Notice>{IN_PAGE ? "Starting Friday…" : null}</Notice>
  if (terms.data?.needed) return <TermsGate terms={terms.data} />
  return (
    <ShellProvider today={today}>
      <Shell />
    </ShellProvider>
  )
}

const ASK_AGAIN_MS = 3000

/** Friday's status, asked again by itself while it doesn't answer or isn't ready: nothing else would say it's back. */
function useStatusUntilReady() {
  return useQuery({
    queryKey: ["status"],
    queryFn: readStatus,
    refetchInterval: (q) => (q.state.status === "success" && q.state.data?.ready ? false : ASK_AGAIN_MS),
  })
}

/** The planning date, which starts at `day_start`, as the server counts it. Asked again every few minutes and when
 * the window comes back: read only when the calendar was, a Friday left open overnight stayed on yesterday past
 * day_start until something changed (audit, 12 Nov). */
export function useToday(): string {
  const [today, setToday] = useState(() => fromMin(nowMin()).slice(0, 10))
  const calendar = useCalendar(today, 1).data
  const client = useQueryClient()
  useEffect(() => {
    if (calendar && calendar.today !== today) setToday(calendar.today)
  }, [calendar, today])
  useEffect(() => {
    const ask = () => void client.invalidateQueries({ queryKey: ["calendar", today, 1], exact: true })
    const back = () => document.visibilityState === "visible" && ask()
    const every = window.setInterval(ask, TODAY_EVERY)
    document.addEventListener("visibilitychange", back)
    return () => (window.clearInterval(every), document.removeEventListener("visibilitychange", back))
  }, [client, today])
  return today
}

export const TODAY_EVERY = 5 * 60_000

function Notice({ children }: { children: React.ReactNode }) {
  return <main style={{ display: "grid", placeItems: "center", height: "100vh", color: "var(--color-neutral-400)" }}>{children}</main>
}
