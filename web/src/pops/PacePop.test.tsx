// @vitest-environment happy-dom
// Pace with Friday's answers given to it (24 Dec, the audit): Apply pace answered after Shove was opened closed Shove.
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { useShell } from "@/shell/ShellContext"
import { PacePop } from "./PacePop"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const Open = () => (useShell().pop === "pace" ? <PacePop /> : null)
const wait = (ms = 20) => act(() => new Promise((r) => setTimeout(r, ms)))

async function applied() {
  let answer = (_: unknown) => {}
  const page = onePage("2026-12-22", <Open />, {
    paces: { now_label: "Normal", default: "Normal", period_end: null, paces: { Normal: {}, Push: {} } },
    settings: {},
    pace: ({ params }: { params: URLSearchParams }) => (params.has("preview") ? { result: {}, command_id: null, changes: null } : new Promise((go) => (answer = go))),
  })
  act(() => page.shell().setPop("pace"))
  await wait()
  fireEvent.click(screen.getByRole("button", { name: "Push" }))
  await waitFor(() => expect((screen.getByRole("button", { name: "Apply pace" }) as HTMLButtonElement).disabled).toBe(false), { timeout: 3000 }) // once it's previewed
  fireEvent.click(screen.getByRole("button", { name: "Apply pace" }))
  await wait()
  return { ...page, answer: async () => (act(() => answer({ result: { message: "Push for 3 days" }, command_id: 1, generation: 1 })), await wait()) }
}

it("closes when it's applied", async () => {
  const { shell, answer } = await applied()
  await answer()
  expect(shell().pop).toBeNull()
})
it("leaves Shove open, opened since", async () => {
  const { shell, answer } = await applied()
  act(() => shell().setPop("shove"))
  await answer()
  expect(shell().pop).toBe("shove")
})
