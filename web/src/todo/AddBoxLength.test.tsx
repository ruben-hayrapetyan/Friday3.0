// @vitest-environment happy-dom
// The add box's length as you type (24 Dec, change 7: "~3h: 2h to 4h"): what the line reads as and what Friday would
// give it come in one answer, for the kind, tag and length the box has beside the line.
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { AddBox } from "./AddBox"

afterEach(() => (cleanup(), vi.restoreAllMocks()))

const settings = { presets: { Assignment: {}, Reading: {} }, school: true }
const chip = () => screen.getByTitle("How long it takes")
const type = (text: string) => fireEvent.change(screen.getByRole("textbox", { name: /Add a/ }), { target: { value: text } })
const read = (fields: Record<string, unknown>, guess: unknown) => ({ fields, spans: [{}], warnings: [], guess })
const GUESS = { minutes: 180, detail: { method: "usual", range: [120, 240] } }

it("Friday's length and how sure, in the same answer as the rest of the line", async () => {
  const { asked } = onePage("2026-12-24", <AddBox onAdded={() => {}} />, { areas: [], settings, parse: read({ title: "chem problems 1-12", preset: "Assignment" }, GUESS), "*": {} })
  type("chem problems 1-12")
  await waitFor(() => expect(chip().textContent).toBe("~3h: 2h to 4h"))
  expect(asked.filter((a) => a.name === "parse")).toHaveLength(1)
})

it("typed in the line, it's yours; and a time of its own has none", async () => {
  onePage("2026-12-24", <AddBox onAdded={() => {}} />, { areas: [], settings, "*": {}, parse: ({ params }: { params: URLSearchParams }) => (params.get("text")?.includes("4h") ? read({ title: "lab report", duration_units: 16 }, null) : read({ title: "dentist", start_local: "2026-12-26T15:00" }, null)) })
  type("lab report 4h")
  await waitFor(() => expect(chip().textContent).toBe("4h, yours"))
  type("dentist sat 3pm")
  await waitFor(() => expect(chip().textContent).toBe("Length: Friday guesses"))
})

it("the kind you pick, and the section's tag, are what it's guessed for", async () => {
  const { asked } = onePage("2026-12-24", <AddBox onAdded={() => {}} fill={{ area: "CHEM 2090" }} />, { areas: [], settings, parse: read({ title: "ch 4" }, GUESS), "*": {} })
  type("ch 4")
  await waitFor(() => expect(chip().textContent).toBe("~3h: 2h to 4h"))
  expect(asked.at(-1)?.params.get("section_area")).toBe("CHEM 2090")
  fireEvent.click(screen.getByTitle("What sort of work"))
  fireEvent.click(await screen.findByRole("button", { name: "Reading" }))
  await waitFor(() => expect(asked.filter((a) => a.name === "parse").at(-1)?.params.get("preset")).toBe("Reading"))
})
