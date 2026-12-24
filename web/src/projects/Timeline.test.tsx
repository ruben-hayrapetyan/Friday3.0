// @vitest-environment happy-dom
// A project's timeline: what's said beside the bars can be read, whichever way blocks are painted.
import { cleanup, screen } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import type { Item, Schemas } from "@/api/client"
import { given } from "@/test/given"
import { onePage } from "@/test/onePage"
import { Timeline } from "./Timeline"

const DAY = "2026-11-12"
const step = (id: number, title: string, status = "todo") => ({ id, title, status, parent_id: 1, amount: "fixed", waiting_on: [] }) as unknown as Item
const block = (item_id: number, start: string, end: string) => ({ item_id, start, end, key: `T${item_id}@${start}`, title: "" })
const project = { item: { id: 1, title: "Essay", area: null, preset: "Project", due: `${DAY.slice(0, 8)}16T17:00` }, status: "on_track", children: [], planned_finish: null, step_finish: {}, step_note: {} } as unknown as Schemas["ProjectOut"]

afterEach(() => (cleanup(), localStorage.clear()))

// 24 Dec, the audit: with Solid blocks "2pm–3:30pm" beside a bar was in the color of words on the bar: 1.09 to 1 on the
// dark page, 1.12 on paper
describe("the time beside a step's bars", () => {
  for (const blocks of ["Soft", "Solid"])
    for (const theme of ["Light", "Dark"])
      it(`is a gray for words on the page, not the ink of words on paint (${blocks}, ${theme})`, async () => {
        localStorage.setItem("friday-look-v8", JSON.stringify({ blocks, theme }))
        const plan = { blocks: [block(2, `${DAY}T14:00`, `${DAY}T15:30`), block(3, `${DAY}T16:00`, `${DAY}T17:00`), block(3, `${DAY}T18:00`, `${DAY}T19:00`), block(4, `${DAY}T10:00`, `${DAY}T11:00`)] }
        onePage(DAY, <Timeline p={project} steps={[step(2, "Outline"), step(3, "Draft"), step(4, "Read", "done")]} tone="" />, { plan, settings: {}, areas: [] })
        for (const said of ["2pm–3:30pm", "2 sessions, 2h", "10am–11am"]) expect((await screen.findByText(said)).style.color).toMatch(/^var\(--color-neutral-(300|400|500)\)$/)
        const bar = screen.getByLabelText("Outline · Thu 2pm–3:30pm")
        expect(String(given(bar).background).includes("24%")).toBe(blocks === "Soft") // the bar itself as the look has it
      })
})
