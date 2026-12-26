import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query"
import { HashRouter } from "react-router"
import { useServerEvents } from "@/api/events"
import { CouldNotStart, IN_PAGE, READS } from "@/api/wire"
import { ErrorBoundary } from "@/components/ErrorBoundary"
import { Notice } from "@/components/Notice"
import { Toasts } from "@/components/Toasts"
import { Removed } from "@/devices/Removed"
import { useClockSetting, useDayStart, useToday } from "@/hooks/following"
import { readStatus } from "@/hooks/queries"
import { useOnLinux } from "@/host"
import { Shell } from "@/shell/Shell"
import { ShellProvider } from "@/shell/ShellContext"
import { TermsGate, useTerms } from "@/terms/TermsGate"
import { LookProvider } from "@/theme/LookProvider"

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
  if (status.data?.removed) return <Removed by={status.data.removed} />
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
