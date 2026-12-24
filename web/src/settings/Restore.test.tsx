// @vitest-environment happy-dom
// "Restore" in Settings → Integrations (24 Dec, the user's answer), its box with Friday's answers given: the drawing's
// words, step by step; what it asks of Friday and when; and what it does with a refusal. Restore.screen.test.tsx goes
// back to a backup for real.
import { act, cleanup, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { never, onePage, refused } from "@/test/onePage"
import { Restore } from "./Restore"

afterEach(() => (cleanup(), vi.restoreAllMocks()))

const LAST = "friday-2026-12-24.db"
const NIGHTS = [
  { file: LAST, name: "last night, 3:30am", at: "2026-12-24T03:30", before: false },
  { file: "friday-2026-12-23.db", name: "Wed, Dec 23, 3:30am", at: "2026-12-23T03:30", before: false },
]
const LOOK = { file: LAST, name: "last night, 3:30am", said: "What you did since then goes: 6 to-dos added, 4 ticked off.", nothing: false }
const KEPT = "before-2026-12-24T1405.db"
const list = (over: object = {}) => ({ backups: NIGHTS, restored: null, come_back: null, ...over })
const gone = (name: string, come_back: string | null) => ({ command_id: null, generation: 90, result: { message: `Friday is as it was ${name}.`, name, come_back } })

/** The box, with a Friday that remembers what it went back to. */
function box(over: Record<string, unknown> = {}, start = list()) {
  let now = start
  const user = userEvent.setup()
  const page = onePage("2026-12-24", <Restore />, {
    backups: () => now,
    backup_look: LOOK,
    backup_restore: ({ body }: { body: Record<string, unknown> }) => {
      const back = body.file === KEPT
      now = back ? list() : list({ restored: LOOK.name, come_back: KEPT })
      return back ? gone("today, 2:05pm", null) : gone(LOOK.name, KEPT)
    },
    ...over,
  })
  const asked = (name: string) => page.asked.filter((a) => a.name === name)
  return { ...page, user, askedFor: asked }
}
const button = (name: string | RegExp) => screen.findByRole("button", { name })

describe("Restore", () => {
  it("goes there and back as drawn, in the drawing's words", async () => {
    const { user, askedFor } = box()
    expect(document.body.textContent).toContain("RestoreFriday keeps one from each night. A file you downloaded works too.")
    await user.click(await button("Restore…"))
    const which = within(await screen.findByRole("group", { name: "Which one?" }))
    await which.findByRole("button", { name: "Last night, 3:30am" })
    expect(which.getAllByRole("button").map((b) => b.textContent)).toEqual(["Last night, 3:30am", "Wed, Dec 23, 3:30am", "Choose a file…", "Cancel"])
    await user.click(which.getByRole("button", { name: "Last night, 3:30am" }))
    const ask = await screen.findByRole("group", { name: "Go back to last night, 3:30am?" })
    expect(ask.textContent).toContain("What you did since then goes: 6 to-dos added, 4 ticked off. Friday first keeps a backup of how things are now, so you can come back. Your calendars aren’t touched.")
    expect(within(ask).getAllByRole("button").map((b) => b.textContent)).toEqual(["Restore it", "Cancel"])
    expect(askedFor("backup_restore")).toEqual([]) // looking changes nothing
    await user.click(within(ask).getByRole("button", { name: "Restore it" }))
    expect((await screen.findByText("Friday is as it was last night, 3:30am.")).getAttribute("role")).toBe("status") // said aloud too
    expect(askedFor("backup_restore").map((a) => a.body)).toEqual([{ file: LAST }])
    expect(screen.queryByRole("button", { name: "Restore…" })).toBeNull()
  })

  it("comes back to today straight away when nothing was done since", async () => {
    const { user, askedFor } = box({ backup_look: { ...LOOK, file: KEPT, name: "today, 2:05pm", nothing: true } }, list({ restored: LOOK.name, come_back: KEPT }))
    await user.click(await button("Come back to today"))
    expect(await button("Restore…")).toBeTruthy()
    expect(askedFor("backup_look").map((a) => a.params.get("file"))).toEqual([KEPT])
    expect(askedFor("backup_restore").map((a) => a.body)).toEqual([{ file: KEPT }])
    expect(await screen.findByText("Friday is as it was today, 2:05pm.")).toBeTruthy() // said, as no line stays
  })

  it("says what goes first when something was done since", async () => {
    const { user, askedFor } = box({ backup_look: { file: KEPT, name: "today, 2:05pm", said: "What you did since then goes: 1 to-do added.", nothing: false } }, list({ restored: LOOK.name, come_back: KEPT }))
    await user.click(await button("Come back to today"))
    const ask = await screen.findByRole("group", { name: "Go back to today, 2:05pm?" })
    expect(ask.textContent).toContain("1 to-do added.")
    expect(askedFor("backup_restore")).toEqual([])
    await user.click(within(ask).getByRole("button", { name: "Cancel" }))
    expect(await button("Come back to today")).toBeTruthy() // where it was
    await user.click(await button("Come back to today"))
    await user.click(await button("Restore it"))
    expect(await button("Restore…")).toBeTruthy()
  })

  it("after a page is opened again, or in another window, says what Friday is as of", async () => {
    box({}, list({ restored: "Wed, Dec 23, 3:30am", come_back: KEPT }))
    expect(await screen.findByText("Friday is as it was Wed, Dec 23, 3:30am.")).toBeTruthy()
  })

  it("one of how things were before you went back says so in the list", async () => {
    const { user } = box({}, list({ backups: [{ file: KEPT, name: "today, 2:05pm", at: "2026-12-24T14:05", before: true }, ...NIGHTS] }))
    await user.click(await button("Restore…"))
    expect((await button(/^Today, 2:05pm/)).textContent).toBe("Today, 2:05pmbefore you went back")
  })

  it("a new Friday, with none yet, says when the first is made and still takes a file", async () => {
    const { user } = box({}, list({ backups: [] }))
    await user.click(await button("Restore…"))
    expect(await screen.findByText("Friday makes its first one tonight.")).toBeTruthy()
    expect(await button("Choose a file…")).toBeTruthy()
  })
})

describe("a file you downloaded", () => {
  const pick = async (user: ReturnType<typeof userEvent.setup>) => user.upload(await screen.findByLabelText("A backup you downloaded"), new File(["x"], "friday-2026-12-20.db"))

  it("is sent, looked at, and gone back to by the same question", async () => {
    const { user, askedFor } = box({ backup: { file: "chosen.db" }, backup_look: { ...LOOK, file: "chosen.db", name: "Sun, Dec 20, 3:30am" } })
    await user.click(await button("Restore…"))
    await pick(user)
    expect(await screen.findByRole("group", { name: "Go back to Sun, Dec 20, 3:30am?" })).toBeTruthy()
    expect(askedFor("backup")).toHaveLength(1)
    await user.click(await button("Restore it"))
    await vi.waitFor(() => expect(askedFor("backup_restore").map((a) => a.body)).toEqual([{ file: "chosen.db" }]))
  })

  it("that isn't a backup is refused in words, where you chose it, and another can be chosen", async () => {
    let good = false
    const { user, askedFor } = box({ backup: { file: "chosen.db" }, backup_look: () => (good ? LOOK : refused("That file isn't a backup of Friday's")) })
    await user.click(await button("Restore…"))
    await pick(user)
    expect((await screen.findByRole("alert")).textContent).toBe("That file isn't a backup of Friday's")
    expect(screen.getByRole("group", { name: "Which one?" })).toBeTruthy()
    good = true
    await pick(user)
    expect(await screen.findByRole("group", { name: "Go back to last night, 3:30am?" })).toBeTruthy()
    expect(askedFor("backup_restore")).toEqual([])
  })
})

describe("while it's on its way, and when it's refused", () => {
  it("one press goes back once, and says it's going", async () => {
    const { user, askedFor } = box({ backup_restore: never })
    await user.click(await button("Restore…"))
    await user.click(await button("Last night, 3:30am"))
    await user.click(await button("Restore it"))
    const going = (await button("Going back…")) as HTMLButtonElement
    expect(going.disabled).toBe(true)
    await user.click(going)
    await user.keyboard("{Escape}")
    expect(screen.getByRole("group", { name: "Go back to last night, 3:30am?" })).toBeTruthy()
    expect(askedFor("backup_restore")).toHaveLength(1)
  })

  it("a refusal is said, and the question stays, to press again", async () => {
    const { user } = box({ backup_restore: refused("Friday is in the middle of something. Nothing has changed: try again in a moment") })
    await user.click(await button("Restore…"))
    await user.click(await button("Last night, 3:30am"))
    await user.click(await button("Restore it"))
    expect(await screen.findByText(/Nothing has changed: try again in a moment/)).toBeTruthy()
    expect(((await button("Restore it")) as HTMLButtonElement).disabled).toBe(false)
    expect(screen.queryByText(/^Friday is as it was/)).toBeNull()
  })
})

describe("by the keyboard", () => {
  it("the focus goes with you, and Escape steps out without doing anything", async () => {
    const { user, askedFor } = box()
    ;(await button("Restore…")).focus()
    await user.keyboard("{Enter}")
    expect(document.activeElement).toBe(await screen.findByRole("group", { name: "Which one?" }))
    await button("Last night, 3:30am")
    await user.tab()
    await user.keyboard("{Enter}")
    const ask = await screen.findByRole("group", { name: "Go back to last night, 3:30am?" })
    await vi.waitFor(() => expect(document.activeElement).toBe(ask)) // not the button: Enter twice mustn't do it
    await user.keyboard("{Enter}")
    expect(askedFor("backup_restore")).toEqual([])
    await user.keyboard("{Escape}")
    await vi.waitFor(async () => expect(document.activeElement).toBe(await button("Restore…")))
    await user.keyboard("{Enter}{Escape}")
    await vi.waitFor(async () => expect(document.activeElement).toBe(await button("Restore…")))
  })

  it("the page opening takes no focus", async () => {
    box({}, list({ restored: LOOK.name, come_back: KEPT }))
    await button("Come back to today")
    await act(async () => {})
    expect(document.activeElement).toBe(document.body)
  })
})
