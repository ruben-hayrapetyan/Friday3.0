// @vitest-environment happy-dom
// ⌘Z in the middle of a change to several tasks takes back all of it (23 Dec, the audit: each task's change was one of
// its own until the last was answered, so ⌘Z undid only the newest and left the others changed).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, render } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import { Toasts } from "@/components/Toasts"
import { clearLanes, undoLast } from "@/hooks/useCommand"
import { type Group, useGroup } from "./Bulk"

afterEach(() => (cleanup(), vi.unstubAllGlobals(), clearLanes()))

it("takes back every one of them, also those still on their way", async () => {
  let holding = true // each answer waits for the test, until it's let go
  const sent: { name: string; body: Record<string, unknown>; answer: () => void }[] = []
  vi.stubGlobal("fetch", (url: string, init: RequestInit) =>
    new Promise<Response>((done) => {
      const id = sent.length + 1
      const answer = () => done(new Response(JSON.stringify({ command_id: id, result: {} })))
      sent.push({ name: String(url).split("/api/c/")[1], body: JSON.parse(String(init.body)), answer })
      if (!holding) answer()
    }),
  )
  const next = async (n: number) => (await vi.waitFor(() => expect(sent.length).toBeGreaterThanOrEqual(n)), sent[n - 1])
  const items = [1, 2, 3].map((id) => ({ id, title: `Task ${id}`, status: "todo" })) as unknown as Item[]
  const client = new QueryClient()
  client.setQueryData(["items"], items)
  let group: Group | undefined
  function Bar() {
    group = useGroup(items, () => undefined)
    return null
  }
  render(<QueryClientProvider client={client}><Toasts><Bar /></Toasts></QueryClientProvider>)
  const g = group as Group
  const change = g.each("done", (n) => `Marked ${n} done`, g.run("done", (i) => ({ id: i.id })))
  ;(await next(1)).answer()
  const second = await next(2)
  undoLast(client, () => undefined) // ⌘Z with the second on its way and the third not sent yet
  holding = false
  second.answer()
  await act(() => change)
  const undone = () => sent.filter((s) => s.name === "undo").map((s) => s.body.command_id)
  await vi.waitFor(() => expect(undone()).toEqual([3, 2, 1]))
  expect(sent.map((s) => s.name)).toEqual(["done", "done", "done", "undo", "undo", "undo"])
})
