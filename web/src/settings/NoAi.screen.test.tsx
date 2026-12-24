// "None" as the AI (24 Dec, the user's answer: "None: Friday plans and times as always. Nothing is sent to an AI."): the
// last card in Settings → Integrations → AI; then every button and menu that needs an AI opens the way to choose one
// instead of failing, nothing is sent, and nothing says "Claude".

import { screen, waitFor, within } from "@testing-library/react"
import { beforeEach, describe, expect, it } from "vitest"
import { friday, openFriday, sent, waitForSent } from "@/test/friday"
import { openIntegration } from "./screen.test.helpers"

const provider = async () => (await friday.q<{ llm: { provider: string } }>("settings")).llm.provider
const choose = (which: string) => friday.c("settings_set", { key: "llm", value: { provider: which } })
const asksOf = () => sent.filter((s) => ["ask_ai", "ask_claude", "ai_check"].includes(s.name))
const theAiBox = async () => within(await screen.findByRole("dialog", { name: "AI" }))

beforeEach(() => void sent.splice(0))

describe("the None card", () => {
  it("is the last one, says what it means, and choosing it asks no AI from then on", async () => {
    const { user, dialog } = await openIntegration("AI, Ready", "AI")
    const cards = within(within(dialog).getByRole("radiogroup", { name: "Which AI" })).getAllByRole("radio")
    const none = cards.at(-1)!
    expect(none.textContent).toBe("NoneFriday plans and times as always. Nothing is sent to an AI.")
    expect(within(dialog).queryByText(/wait until you choose one/)).toBeNull()
    await user.click(none)
    // at once, before the server has answered
    expect(within(dialog).getByText("Mail, documents, Slack and Ask wait until you choose one.")).toBeTruthy()
    expect((await waitForSent("settings_set")).body).toEqual({ key: "llm", value: { provider: "none" } })
    await waitFor(() => expect(none.getAttribute("aria-checked")).toBe("true"))
    await waitFor(async () => expect(await provider()).toBe("none"))
    await waitFor(() => expect(within(dialog).queryByText(/Friday reads with/)).toBeNull())
    expect(within(dialog).queryByRole("button", { name: "Check it works" })).toBeNull()
    await waitFor(() => expect(within(dialog).queryByRole("slider", { name: "Daily reads" })).toBeNull())
    expect(within(dialog).getByText("AI · None")).toBeTruthy()
    // and back: one press
    await user.click(within(dialog).getByRole("radio", { name: /^Claude/ }))
    expect(await within(dialog).findByText("Friday reads with Claude.")).toBeTruthy()
    expect(within(dialog).queryByText(/wait until you choose one/)).toBeNull()
  })
})

describe("with None, what needs an AI says where to choose one", () => {
  beforeEach(async () => void (await choose("none")))

  it("the plan's menu and Ask's window", async () => {
    const { user } = await openFriday("/")
    await user.click(await screen.findByRole("button", { name: "Plan" }))
    const row = await screen.findByRole("button", { name: /Ask AI/ })
    await waitFor(() => expect(row.textContent).toContain("Choose an AI first, in Settings")) // once it's known
    await user.click(row)
    const ask = within(await screen.findByRole("dialog", { name: "Ask AI" }))
    expect(ask.getByText("No AI is chosen, so nothing is asked yet. Choose one in Settings → Integrations → AI, then ask.")).toBeTruthy()
    expect(ask.queryByRole("button", { name: "Ask" })).toBeNull()
    await user.type(ask.getByRole("textbox", { name: "What you want" }), "move my 5pm{Control>}{Enter}{/Control}")
    expect(asksOf()).toEqual([])
    await user.click(ask.getByRole("button", { name: "Choose an AI" }))
    expect((await theAiBox()).getByRole("radiogroup", { name: "Which AI" })).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/Ask Claude|Claude's/)
  })

  it("a line Friday can't read, on the To-do page", async () => {
    const { user } = await openFriday("/todo")
    await user.type(await screen.findByLabelText("Add anything else…"), "zxq blorp wibble frob")
    const ask = await screen.findByRole("button", { name: /Ask AI to read this/ })
    expect(screen.queryByText("No AI is chosen.")).toBeNull() // not at every line you type
    await user.click(ask)
    await user.click(await screen.findByRole("button", { name: "Choose an AI" }))
    expect(await theAiBox()).toBeTruthy()
    expect(asksOf()).toEqual([])
  })

  it("a rule in your own words", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "be nicer to me when it rains")
    await user.click(await screen.findByRole("button", { name: "Set up an AI" }))
    expect(await theAiBox()).toBeTruthy()
    expect(asksOf()).toEqual([])
  })

  for (const [box, dialog, says] of [
    [/^Gmail/, "Gmail", "No AI is chosen, so new mail waits unread."],
    [/^iCloud Mail/, "iCloud Mail", "No AI is chosen, so new mail waits unread."],
    [/^Slack/, "Slack", "No AI is chosen, so your mentions wait unread."],
    [/^Syllabus upload/, "Syllabus upload", "No AI is chosen, so documents wait unread."],
    [/^Ask the AI/, "Ask the AI", "No AI is chosen, so there's none to ask yet."],
  ] as const)
    it(`the ${dialog} box`, async () => {
      const { user, dialog: open } = await openIntegration(box, dialog)
      expect(within(open).getByText(says)).toBeTruthy()
      expect(open.textContent).not.toContain("Claude")
      await user.click(within(open).getByRole("button", { name: "Choose an AI" }))
      expect(await theAiBox()).toBeTruthy()
    })

  it("a syllabus uploaded waits, and says why", async () => {
    await friday.c("document_add", { name: "Bio 101", content: "PS1 is due Friday." })
    const { dialog } = await openIntegration(/^Syllabus upload/, "Syllabus upload")
    expect(await within(dialog).findByText(/waits to be read\. No AI is chosen: choose one in Settings → Integrations → AI\./)).toBeTruthy()
  })
})
