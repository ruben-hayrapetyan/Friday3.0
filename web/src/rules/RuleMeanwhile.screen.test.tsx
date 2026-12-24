// The Rules page while an answer is on its way, or refused (24 Dec, the audit): a save closes only the edit it was for
// and an add clears only the words it sent, two steps made with one press are one Undo, a deleted rule isn't left open
// to edit, and Why? says only what it knows.
import { screen, waitFor, within } from "@testing-library/react"
import type { UserEvent } from "@testing-library/user-event"
import { afterEach, describe, expect, it } from "vitest"
import { friday, holdCommand, openFriday, sent } from "@/test/friday"
import { noAnswer, stub } from "@/test/stub"

type Rule = { name: string; sentence: string; enabled: boolean; strength: string; source: string; violated: string[]; wins_over?: string[] }
const rules = () => friday.q<Rule[]>("rules")
const rule = async (sentence: string) => (await rules()).find((r) => r.sentence === sentence)
const rowOf = (sentence: string) => screen.getByRole("switch", { name: new RegExp(`^Switch (off|on) ${sentence.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`) }).closest(".fr-rule-row") as HTMLElement
const editBox = () => within(document.querySelector('[data-tour="rule-new"][data-editing]') as HTMLElement)
const editing = () => document.querySelector<HTMLElement>("[data-tour=\"rule-new\"]")?.dataset.editing
const newBox = () => screen.getByRole("textbox", { name: "New rule" }) as HTMLInputElement
const press = async (user: UserEvent, sentence: string, name: string) => user.click(within(await waitFor(() => rowOf(sentence))).getByRole("button", { name }))
const moment = (ms = 300) => new Promise((r) => setTimeout(r, ms))

const undo: (() => void)[] = []
afterEach(() => undo.splice(0).reverse().forEach((f) => f()))
function held(name: string) {
  const h = holdCommand(name)
  undo.push(h.release, h.restore)
  return h
}
function answered(name: string, reply: (body: unknown) => unknown) {
  const s = stub(name, reply)
  undo.push(s.restore)
  return s
}

describe("a save answered after you've gone on to another rule", () => {
  it("leaves the other's edit open, with what you typed", async () => {
    const { user } = await openFriday("/rules")
    await press(user, "No work after 11pm", "Edit rule")
    const words = (await screen.findByRole("textbox", { name: "Rule" })) as HTMLInputElement
    await user.clear(words)
    await user.type(words, "no work after 10:30pm")
    await editBox().findByText("No work after 10:30pm")
    const save = held("rule_edit")
    await user.click(editBox().getByRole("button", { name: "Save" }))
    await press(user, "Gym between 8am and 12pm", "Edit rule")
    const other = (await screen.findByRole("textbox", { name: "Rule" })) as HTMLInputElement
    await waitFor(() => expect(other.value.toLowerCase()).toContain("gym"))
    await user.clear(other)
    await user.type(other, "gym between 9am and 12pm")
    save.release()
    expect(await screen.findByText(/^Saved: No work after 10:30pm/)).toBeTruthy()
    await moment()
    expect(editing()).toBe("you:gym-between-8am-and-12pm")
    expect((screen.getByRole("textbox", { name: "Rule" }) as HTMLInputElement).value).toBe("gym between 9am and 12pm")
  })

  it("words changed in the same edit since stay too, to save next", async () => {
    const { user } = await openFriday("/rules")
    await press(user, "No work after 10:30pm", "Edit rule")
    const words = (await screen.findByRole("textbox", { name: "Rule" })) as HTMLInputElement
    await user.clear(words)
    await user.type(words, "no work after 10pm")
    await editBox().findByText("No work after 10pm")
    const save = held("rule_edit")
    await user.click(editBox().getByRole("button", { name: "Save" }))
    await user.type(words, " on weekdays")
    save.release()
    expect(await screen.findByText(/^Saved: No work after 10pm/)).toBeTruthy()
    await moment()
    expect(words.value).toBe("no work after 10pm on weekdays")
    await user.clear(words) // as it was, for the tests after this one
    await user.type(words, "no work after 10:30pm")
    await editBox().findByText("No work after 10:30pm")
    await user.click(editBox().getByRole("button", { name: "Save" }))
    await waitFor(async () => expect(await rule("No work after 10:30pm")).toBeTruthy())
  })

  it("a built-in rule's too", async () => {
    const all = await rules()
    const [one, two] = ["deep_run", "daily_load"].map((name) => all.find((r) => r.name === name) as Rule)
    const { user } = await openFriday("/rules")
    await press(user, one.sentence, "Edit rule")
    await user.click(editBox().getByRole("button", { name: one.strength === "Prefer" ? "Strongly" : "Prefer" }))
    const save = held("rule_edit")
    await user.click(editBox().getByRole("button", { name: "Save" }))
    await press(user, two.sentence, "Edit rule")
    expect(editing()).toBe("daily_load")
    save.release()
    expect(await screen.findByText(/^Saved: /)).toBeTruthy()
    await moment()
    expect(editing()).toBe("daily_load")
  })

  it("the edit it was for closes, and the box is a new rule's again, empty", async () => {
    const { user } = await openFriday("/rules")
    await press(user, "No work after 10:30pm", "Edit rule")
    const words = await screen.findByRole("textbox", { name: "Rule" })
    await user.clear(words)
    await user.type(words, "no work after 11pm")
    await editBox().findByText("No work after 11pm")
    await user.click(editBox().getByRole("button", { name: "Save" }))
    await waitFor(() => expect(newBox().value).toBe(""))
  })
})

describe("words typed while the last rule is being added", () => {
  it("stay, for the next one; typed nothing, the box empties", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "no work after 9pm on sundays")
    await screen.findByText("No work after 9pm on Sun")
    const add = held("rule_add")
    await user.keyboard("{Enter}")
    await user.clear(newBox())
    await user.type(newBox(), "lunch before 1pm")
    add.release()
    await waitFor(async () => expect(await rule("No work after 9pm on Sun")).toBeTruthy())
    expect((await screen.findAllByText(/^Added/)).length).toBe(1)
    await moment()
    expect(newBox().value).toBe("lunch before 1pm")
    await screen.findByText("Lunch before 1pm")
    await user.keyboard("{Enter}")
    await waitFor(() => expect(newBox().value).toBe(""))
  })

  it("stay when it's the AI's rules being added", async () => {
    const action = { command: "rule_add", input: { text: "no work after 8:30pm on tuesdays", overrides: {}, strength: "Prefer" }, sentence: "No work after 8:30pm on Tue", error: null }
    answered("ask_claude", () => ({ command_id: null, result: { reply: "", actions: [action] } }))
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "blorp the zinger")
    await screen.findByText(/Friday can’t read this one itself/)
    await user.keyboard("{Enter}")
    await screen.findByText("No work after 8:30pm on Tue")
    const add = held("rule_add")
    await user.keyboard("{Enter}")
    await user.clear(newBox())
    await user.type(newBox(), "dinner before 8pm")
    add.release()
    expect(await screen.findByText("Applied 1 change")).toBeTruthy()
    await moment()
    expect(newBox().value).toBe("dinner before 8pm")
  })
})

describe("“Add this, and switch that one off”", () => {
  const type = async () => {
    const view = await openFriday("/rules")
    await view.user.type(await screen.findByRole("textbox", { name: "New rule" }), "Keep Saturday mornings free")
    return { ...view, swap: await screen.findByRole("button", { name: "Add this, and switch that one off" }) }
  }
  const there = async () => [(await rule("Keep Sat 8am–12pm free")) !== undefined, (await rule("Gym between 8am and 12pm"))?.enabled]

  it("is one change: one message, whose Undo takes back both", async () => {
    const { user, swap } = await type()
    await user.click(swap)
    await waitFor(async () => expect(await there()).toEqual([true, false]))
    expect(await screen.findAllByRole("button", { name: "Undo" })).toHaveLength(1)
    await waitFor(() => expect(newBox().value).toBe(""))
    await user.click(screen.getByRole("button", { name: "Undo" }))
    await waitFor(async () => expect(await there()).toEqual([false, true]))
  })

  it("⌘Z takes back both", async () => {
    const { user, swap } = await type()
    await user.click(swap)
    await waitFor(async () => expect(await there()).toEqual([true, false]))
    await waitFor(() => expect(newBox().value).toBe(""))
    ;(document.activeElement as HTMLElement).blur()
    await user.keyboard("{Meta>}z{/Meta}")
    await waitFor(async () => expect(await there()).toEqual([false, true]))
  })

  it("the other can't be switched off: the new one isn't left in beside it, and your words stay", async () => {
    const { user, swap } = await type()
    answered("rule_set", noAnswer)
    await user.click(swap)
    await waitFor(() => expect(sent.some((s) => s.name === "undo")).toBe(true))
    await waitFor(async () => expect(await there()).toEqual([false, true]))
    expect(newBox().value).toBe("Keep Saturday mornings free")
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull()
  })
})

describe("an edit into something said elsewhere", () => {
  it("says so before Save, which stays off, and offers no boxes for it", async () => {
    const { user } = await openFriday("/rules")
    await press(user, "No work after 11pm", "Edit rule")
    const words = await screen.findByRole("textbox", { name: "Rule" })
    for (const said of ["easy on saturdays", "gym at least 2 days apart"]) {
      await user.clear(words)
      await user.type(words, said)
      expect(await editBox().findByText(/add it as a new rule/)).toBeTruthy()
      expect(editBox().queryByText(/takes its place/)).toBeNull()
      expect((editBox().getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true)
      expect(editBox().queryByRole("textbox", { name: "What" })).toBeNull()
      expect(editBox().queryByRole("spinbutton")).toBeNull()
    }
  })
})

describe("a rule deleted while its pencil is open", () => {
  it("closes the edit, and the box is a new rule's, empty", async () => {
    await friday.c("rule_add", { text: "no work after 8pm on mondays", overrides: {}, strength: "Prefer" })
    const { user } = await openFriday("/rules")
    await press(user, "No work after 8pm on Mon", "Edit rule")
    await screen.findByRole("textbox", { name: "Rule" })
    await press(user, "No work after 8pm on Mon", "Delete rule")
    await waitFor(() => expect(newBox().value).toBe(""))
    expect(editing()).toBeUndefined()
    await waitFor(async () => expect(await rule("No work after 8pm on Mon")).toBeUndefined())
  })

  it("a built-in one too; another rule deleted leaves the edit as it is", async () => {
    await friday.c("rule_add", { text: "no work after 8pm on mondays", overrides: {}, strength: "Prefer" })
    const built = (await rules()).find((r) => r.name === "daily_load") as Rule
    const { user } = await openFriday("/rules")
    await press(user, built.sentence, "Edit rule")
    await press(user, "No work after 8pm on Mon", "Delete rule")
    await waitFor(async () => expect(await rule("No work after 8pm on Mon")).toBeUndefined())
    expect(editing()).toBe("daily_load")
    await press(user, built.sentence, "Delete rule")
    await waitFor(() => expect(newBox().value).toBe(""))
  })
})

describe("Why?", () => {
  const open = async () => {
    const { user } = await openFriday("/rules")
    const why = (await screen.findAllByRole("button", { name: "Why?" }))[0]
    const row = why.closest(".fr-rule-row") as HTMLElement
    await user.click(why)
    return { user, row, name: row.dataset.rule as string }
  }

  it("that couldn't be read says so, with Try again, never that Friday couldn't tell", async () => {
    const reads = [answered("rule_why", noAnswer), answered("rule_clash", noAnswer)]
    const { user, row } = await open()
    const again = await within(row).findByRole("button", { name: "Try again" })
    expect(within(row).getByRole("alert").textContent).toMatch(/couldn’t be read/)
    expect(within(row).queryByText(/couldn’t tell/)).toBeNull()
    reads.reverse().forEach((r) => r.restore())
    await user.click(again)
    expect((await within(row).findAllByText(/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun).*: .*needed (those hours|the time)$/, undefined, { timeout: 30_000 })).length).toBeGreaterThan(0)
  }, 60_000)

  it("answered with nothing says Friday couldn't tell", async () => {
    answered("rule_why", () => ({ rule: "x", sentence: "X", lines: [] }))
    answered("rule_clash", () => ({ rule: "x", other: null }))
    const { row } = await open()
    expect(await within(row).findByText(/couldn’t tell/)).toBeTruthy()
    expect(within(row).queryByRole("alert")).toBeNull()
  })

  it("a rule wins from now on only once that's saved; refused, you can answer again", async () => {
    const all = await rules()
    const other = all.find((r) => r.name === "you:gym-between-8am-and-12pm") as Rule
    answered("rule_why", () => ({ rule: "x", sentence: "X", lines: [] }))
    answered("rule_clash", () => ({ rule: "x", other: other.name, sentence: "This rule", other_sentence: "The other one", said: "It clashes with “The other one”. Which should win?", ask: true }))
    const refused = answered("rule_win", noAnswer)
    const { user, row } = await open()
    await user.click(await within(row).findByRole("button", { name: "This rule" }))
    await waitFor(() => expect(refused.asked).toHaveLength(1))
    await moment()
    expect(within(row).queryByText(/wins from now on/)).toBeNull()
    refused.restore()
    await user.click(within(row).getByRole("button", { name: "This rule" }))
    expect(await within(row).findByText(/“This rule” wins from now on/)).toBeTruthy()
  }, 60_000)
})
