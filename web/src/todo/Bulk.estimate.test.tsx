// @vitest-environment happy-dom
// −15m on several (24 Dec, the audit: "Took 3 tasks 15m off" with two of them 15 minutes before and after, and a length
// Friday had guessed made yours though it hadn't changed).
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import { onePage } from "@/test/onePage"
import { BulkBar } from "./Bulk"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const task = (id: number, duration_min: number) => ({ id, title: `Task ${id}`, status: "todo", when: "anytime", amount: "fixed", duration_min, done_min: 0, due: null }) as unknown as Item
const bar = (items: Item[]) => {
  let made = 0
  return onePage("2026-12-23", <BulkBar items={items} onClear={() => {}} />, { edit: () => ({ command_id: ++made, generation: 2, result: { item: items[0] } }), settings: { presets: {} }, areas: [], "*": {} })
}
const sent = (page: ReturnType<typeof onePage>) => page.asked.filter((a) => a.name === "edit").map((a) => a.body)

it("counts, and changes, only those it shortens", async () => {
  const page = bar([task(1, 15), task(2, 60), task(3, 15)])
  fireEvent.click(await screen.findByRole("button", { name: /Estimate/ }))
  fireEvent.click(screen.getByRole("button", { name: "−15m" }))
  expect(await screen.findByText(/^Took 1 task 15m off/)).toBeTruthy()
  expect(sent(page)).toEqual([{ id: 2, duration_min: 45 }])
})

it("with none it could shorten, can't be pressed", async () => {
  const page = bar([task(1, 15), task(2, 10)])
  fireEvent.click(await screen.findByRole("button", { name: /Estimate/ }))
  const less = screen.getByRole("button", { name: "−15m" }) as HTMLButtonElement
  expect(less.disabled).toBe(true)
  fireEvent.click(less)
  fireEvent.click(screen.getByRole("button", { name: "+15m" }))
  await waitFor(() => expect(sent(page)).toEqual([{ id: 1, duration_min: 30 }, { id: 2, duration_min: 25 }]))
})
