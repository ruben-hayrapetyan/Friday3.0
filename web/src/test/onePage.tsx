// One piece of the app on a page with no server behind it: what its questions answer is given, by name; one not given
// is refused, and `never` is one still on its way. What was asked and sent is noted. For a test of one component's words
// and presses (a screen test, over a real Friday, is test/friday.tsx).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import type { ReactNode } from "react"
import { MemoryRouter } from "react-router"
import { vi } from "vitest"
import { Toasts } from "@/components/Toasts"
import { clearLanes } from "@/hooks/useCommand"
import { pending } from "@/plan/pending"
import { ShellProvider, useShell } from "@/shell/ShellContext"
import { LookProvider } from "@/theme/LookProvider"

type Answer = (asked: { params: URLSearchParams; body: Record<string, unknown> }) => unknown
export type Asked = { name: string; params: URLSearchParams; body: Record<string, unknown> }

/** A refusal, in the server's words: `refused("That way is out of date")`. */
export const refused = (message: string, status = 422) => new Response(JSON.stringify({ message }), { status, headers: { "content-type": "application/json" } })

// Reads wait their turn, a few at a time (api/client.ts), so one left unanswered would hold a turn into the next test:
// each is let go when the next page opens.
const waiting: (() => void)[] = []
/** An answer still on its way. */
export const never = () => new Promise<Response>((go) => waiting.push(() => go(refused("gone", 404))))

/** The page: `answers` by the question's or the command's name, "*" every other's; `today` its planning day. `shell()`
 * reads what's selected, open and shown; `asked` is every question and command, oldest first. */
export function onePage(today: string, children: ReactNode, answers: Record<string, unknown | Answer> = {}) {
  for (const go of waiting.splice(0)) go()
  pending.clear() // nor does a change made in the test before draw on this page
  clearLanes()
  const asked: Asked[] = []
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input instanceof Request ? input.url : input), "http://friday.test")
    const name = url.pathname.split("/").pop() as string
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : {} // a file sent is none of these
    asked.push({ name, params: url.searchParams, body })
    if (!(name in answers || "*" in answers)) return refused(`${name} isn't given in this test`, 404)
    const given = answers[name in answers ? name : "*"]
    const out = await (typeof given === "function" ? (given as Answer)({ params: url.searchParams, body }) : given)
    return out instanceof Response ? out : new Response(JSON.stringify(out), { headers: { "content-type": "application/json" } })
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  let shell: ReturnType<typeof useShell>
  const Shell = () => ((shell = useShell()), null)
  const page = render(
    <QueryClientProvider client={client}>
      <LookProvider>
        <Toasts>
          <MemoryRouter>
            <ShellProvider today={today}>
              <Shell />
              {children}
            </ShellProvider>
          </MemoryRouter>
        </Toasts>
      </LookProvider>
    </QueryClientProvider>,
  )
  return { ...page, client, asked, shell: () => shell }
}
