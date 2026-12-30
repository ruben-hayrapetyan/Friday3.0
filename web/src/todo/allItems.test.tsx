// @vitest-environment happy-dom
// Show done, pressed and then a box ticked before the longer list was in: nothing showed until Friday had answered,
// as the open rows were only lent to it (24 Dec, the whole check's own find). They're the list's own from the start.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, expect, it, vi } from "vitest"
import { READS } from "@/api/wire"
import { markedDone } from "@/now/instant"
import { useAllItems } from "./TodoPage"

afterEach(() => (cleanup(), vi.unstubAllGlobals()))

const item = (id: number, status: string) => ({ id, title: `Task ${id}`, status, duration_min: 60, remaining_min: 60, series_id: null })
const OPEN = [item(1, "todo"), item(2, "todo")]
const ALL = [...OPEN, item(3, "done")]

/** The two lists, each answered when it's let go. */
function lists(done: boolean) {
  const go: Record<string, () => void> = {}
  const asked: string[] = []
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const status = new URL(String(input instanceof Request ? input.url : input), "http://friday.test").searchParams.get("status") as string
    asked.push(status)
    await new Promise<void>((ok) => (go[status] = ok))
    return new Response(JSON.stringify(status === "all" ? ALL : OPEN), { headers: { "content-type": "application/json" } })
  }))
  const client = new QueryClient({ defaultOptions: { queries: { ...READS, retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>
  const hook = renderHook(({ done }) => useAllItems(done), { wrapper, initialProps: { done } })
  const shown = () => hook.result.current.data?.map((i) => [i.id, i.status])
  const answer = async (status: string) => {
    await waitFor(() => expect(go[status]).toBeTruthy())
    await act(async () => go[status]())
  }
  return { client, hook, shown, asked, answer }
}

it("what you tick while the list with what's done is on its way shows at once", async () => {
  const { client, hook, shown, asked, answer } = lists(false)
  expect(shown()).toBeUndefined() // nothing is said before anything has come
  await answer("todo")
  await waitFor(() => expect(shown()).toEqual([[1, "todo"], [2, "todo"]]))
  hook.rerender({ done: true })
  expect(shown()).toEqual([[1, "todo"], [2, "todo"]]) // the rows there are stay
  await waitFor(() => expect(asked).toEqual(["todo", "all"])) // and its own answer is asked for
  await act(async () => {
    await client.cancelQueries({ queryKey: ["items"] }) // as a change does (hooks/useCommand.ts)
    markedDone(client, { id: 1 })
  })
  await waitFor(() => expect(shown()).toEqual([[1, "done"], [2, "todo"]]))
  await act(async () => void client.invalidateQueries({ queryKey: ["items"] })) // Friday answered: read again
  await waitFor(() => expect(asked.filter((a) => a === "all")).toHaveLength(2))
  await answer("all")
  await waitFor(() => expect(shown()).toEqual([[1, "todo"], [2, "todo"], [3, "done"]])) // as Friday says
})

it("Show done off again starts from the open ones only", async () => {
  const { hook, shown, answer } = lists(true)
  await answer("all")
  await waitFor(() => expect(shown()).toHaveLength(3))
  hook.rerender({ done: false })
  expect(shown()).toEqual([[1, "todo"], [2, "todo"]])
})
