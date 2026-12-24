// @vitest-environment happy-dom
// A new project, exam or break closed before Friday answered (24 Dec, the audit): the answer closed the window opened
// since (New exam, with what was typed in it) and opened the project over it.
import { act, cleanup, fireEvent, screen } from "@testing-library/react"
import type { ReactElement } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { BreakDialog } from "@/breaks/BreakDialog"
import { NewExam } from "@/projects/NewExam"
import { NewProject } from "@/projects/NewProject"
import { onePage } from "@/test/onePage"
import { NewOngoing } from "./NewOngoing"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const wait = () => act(() => new Promise((r) => setTimeout(r, 20)))

interface Window {
  what: string
  draw: (onClose: () => void) => ReactElement
  command: string
  button: string
  result: object
  closed: unknown[] // what it's closed with once it's made
}
const WINDOWS: Window[] = [
  { what: "New project", draw: (onClose) => <NewProject onClose={onClose} />, command: "add", button: "Create project", result: { item: { id: 7 } }, closed: [7] },
  { what: "New ongoing project", draw: (onClose) => <NewOngoing onClose={onClose} />, command: "ongoing_add", button: "Create ongoing project", result: { id: 7 }, closed: [7] },
  { what: "New exam", draw: (onClose) => <NewExam onClose={onClose} />, command: "add", button: "Add exam", result: { item: { id: 7 } }, closed: [true] },
  { what: "New break", draw: (onClose) => <BreakDialog edit={{ start: "2026-12-24", end: "2026-12-26" }} onClose={onClose} />, command: "vacation_add", button: "Add break", result: { message: "Break added" }, closed: [] },
]

for (const { what, draw, command, button, result, closed } of WINDOWS)
  describe(what, () => {
    async function created() {
      const made = { result, command_id: 1, generation: 1 }
      const waiting: ((_: unknown) => void)[] = []
      let slow = true // the first answer; an exam's prep, asked after it, is answered at once
      const onClose = vi.fn()
      const page = onePage("2026-12-22", draw(onClose), {
        settings: {}, areas: [], rules: [], vacations: { vacations: [] }, exam_focus_for: { days: null },
        [command]: () => (slow ? new Promise((go) => waiting.push(go)) : made),
      })
      await wait()
      const name = screen.queryByPlaceholderText(/^Name, e\.g\./)
      if (name) fireEvent.change(name, { target: { value: "Guitar" } })
      fireEvent.click(screen.getByRole("button", { name: button }))
      await wait()
      expect(waiting).toHaveLength(1)
      return { ...page, onClose, answer: async () => ((slow = false), act(() => waiting[0](made)), await wait(), await wait()) }
    }
    it("made, it closes", async () => {
      const { onClose, answer } = await created()
      await answer()
      expect(onClose.mock.calls).toEqual([closed])
    })
    it("closed before then, it leaves the page as it is", async () => {
      const { onClose, answer, unmount } = await created()
      unmount()
      await answer()
      expect(onClose).not.toHaveBeenCalled()
    })
  })
