// What the Rules page says, over Alex's sample (14 Nov): no built-in rules for work "marked" spread or clustered, and
// spreading said as a rule for the work it names; exam focus is a rule here like any other.
import { screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, openFriday, waitForSent } from "@/test/friday"

type Rule = { name: string; sentence: string; type: string }

describe("spreading, said as a rule", () => {
  it("lists no built-in rule for marked work", async () => {
    await openFriday("/rules")
    await screen.findByText("Deadlines come first")
    expect(screen.queryByText("Spread out what you marked spread")).toBeNull()
    expect(screen.queryByText("Keep clustered work on few days")).toBeNull()
    expect((await friday.q<Rule[]>("rules")).some((r) => r.name === "spread" || r.name === "cluster")).toBe(false)
  })

  it("reads spreading the work you name, and adds it", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "spread my essays over several days")
    expect(await screen.findByText("Spread essays over several days")).toBeTruthy()
    expect(screen.getByText(/a share a day/)).toBeTruthy()
    expect((screen.getByRole("textbox", { name: "What" }) as HTMLInputElement).value).toBe("essays")
    expect(screen.queryByText("Days")).toBeNull() // each one's own days: not which weekdays
    await user.click(screen.getByRole("button", { name: "Add rule" }))
    expect((await waitForSent("rule_add")).body).toMatchObject({ text: "spread my essays over several days" })
    await waitFor(async () => expect((await friday.q<Rule[]>("rules")).find((r) => r.sentence === "Spread essays over several days")?.type).toBe("spread"))
  })

  it("reads keeping work together", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "keep problem sets on few days")
    expect(await screen.findByText("Keep problem sets on as few days as possible")).toBeTruthy()
  })
})

describe("exam focus, a rule", () => {
  it("reads from your words with its days to change, and no strength to pick", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "focus on exams 5 days before")
    expect(await screen.findByText("Focus on an exam's course 5 days before it")).toBeTruthy()
    expect(((await screen.findByRole("spinbutton", { name: "Days before" })) as HTMLInputElement).value).toBe("5")
    expect(screen.queryByText("Strength")).toBeNull()
    await user.click(screen.getByRole("button", { name: "Add rule" }))
    await waitFor(async () => expect((await friday.q<Rule[]>("rules")).find((r) => r.type === "exam_focus")?.sentence).toBe("Focus on an exam's course 5 days before it"))
  })

  it("is listed in Rules with its switch, and the pencil opens its days", async () => {
    const { user } = await openFriday("/rules")
    const off = await screen.findByRole("switch", { name: "Switch off Focus on an exam's course 5 days before it" })
    const row = off.closest(".fr-rule-row") as HTMLElement
    await user.click(within(row).getByRole("button", { name: "Edit rule" }))
    expect(((await screen.findByRole("spinbutton", { name: "Days before" })) as HTMLInputElement).value).toBe("5")
  })
})

// 19 Nov: "On the day of a prelim, spend the time until the prelim studying for it" was read as "the day before",
// took the place of a 5-day rule while saying "Added", and couldn't be found in Rules ("i added a rule but i cna't see
// it in my rules - is this a bug?"); your answer "yes fix"
describe("an exam's own day", () => {
  const said = "On the day of a prelim, spend the time until the prelim studying for it"

  it("reads as its own day, says which rule it takes the place of, and lists your words with it", async () => {
    await friday.c("rule_add", { text: "focus on exams 5 days before", overrides: {}, strength: "Always" })
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), said)
    expect(await screen.findByText("Focus on an exam's course on its day, until it starts")).toBeTruthy()
    expect(((await screen.findByRole("spinbutton", { name: "Days before" })) as HTMLInputElement).value).toBe("0")
    expect(screen.getByText("This takes the place of “Focus on an exam's course 5 days before it”: there's one rule like it.")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Add rule" }))
    expect(await screen.findByText(`You wrote: “${said}”`, {}, { timeout: 10_000 })).toBeTruthy()
    await waitFor(async () => expect((await friday.q<Rule[]>("rules")).filter((r) => r.type === "exam_focus").map((r) => r.sentence)).toEqual(["Focus on an exam's course on its day, until it starts"]))
  })
})

// 24 Dec, the user's answer: this is the two rules it says; Friday had asked what was meant
describe("two times kept free in one sentence", () => {
  const both = ["Keep every day 5pm–10pm free", "Keep weekends free"]

  it("reads as two rules, says both and adds both", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "Keep evenings and weekends free")
    expect(await screen.findByText("Friday read this as 2 rules")).toBeTruthy()
    for (const rule of both) expect(screen.getByText(rule)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Add 2 rules" }))
    expect((await waitForSent("rule_add")).body).toMatchObject({ text: "Keep evenings and weekends free" })
    await waitFor(async () => expect((await friday.q<Rule[]>("rules")).map((r) => r.sentence)).toEqual(expect.arrayContaining(both)))
  })

  // 25 Dec, the user's yes: with one of the two there already, it adds the other; the sentence was refused whole
  it("adds the one you don't have, and says which you do", async () => {
    await friday.c("rule_add", { text: "keep sundays free" })
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "Keep mornings and sundays free")
    expect(await screen.findByText("Friday read this as 2 rules")).toBeTruthy()
    expect(screen.getAllByText("You have this one already.")).toHaveLength(1)
    await user.click(screen.getByRole("button", { name: "Add rule" }))
    await waitForSent("rule_add")
    await waitFor(async () => {
      const now = (await friday.q<Rule[]>("rules")).map((r) => r.sentence)
      expect(["Keep every day 8am–12pm free", "Keep Sun free"].map((rule) => now.filter((s) => s === rule).length)).toEqual([1, 1])
    })
  })
})
