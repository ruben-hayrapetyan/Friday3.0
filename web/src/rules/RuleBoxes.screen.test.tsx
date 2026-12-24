// The boxes that correct Friday's reading of a rule, and asking the AI (23 Dec, the audit): what's typed stays as
// typed, a blank or half-made part is never sent or saved, a late or failed answer is said or dropped.
import { act, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, openFriday, sent, waitForSent } from "@/test/friday"
import { later, noAnswer, stub } from "@/test/stub"

type Rule = { name: string; sentence: string; enabled: boolean; source: string }
const rules = () => friday.q<Rule[]>("rules")
const box = () => screen.getByRole("textbox", { name: "New rule" }) as HTMLInputElement
const newRule = () => within(box().closest('[data-tour="rule-new"]') as HTMLElement)
const what = () => newRule().getByRole("textbox", { name: "What" }) as HTMLInputElement
const addButton = () => newRule().getByRole("button", { name: "Add rule" }) as HTMLButtonElement

async function typeRule(words: string, read: string | RegExp) {
  const view = await openFriday("/rules")
  await view.user.type(await screen.findByRole("textbox", { name: "New rule" }), words)
  await screen.findByText(read)
  return view
}

describe("the What and Hours boxes", () => {
  it("What shows each letter as typed, and the rule is added with it", async () => {
    const { user } = await typeRule("No gaming after 9pm", "Gaming before 9pm")
    await user.clear(what())
    expect(what().value).toBe("") // not the old word, put back
    for (let n = 1; n <= "chess club".length; n++) {
      await user.type(what(), "chess club"[n - 1])
      expect(what().value).toBe("chess club".slice(0, n))
    }
    expect(await screen.findByText("Chess club before 9pm")).toBeTruthy()
    expect(what().value).toBe("chess club") // the answer for an earlier letter doesn't undo a later one
    await user.click(addButton())
    expect((await waitForSent("rule_add")).body).toMatchObject({ text: "No gaming after 9pm", overrides: { subject: "chess club" } })
  })

  it("an answer for the first letters, come late, leaves the rest as typed", async () => {
    const { user } = await typeRule("No gaming after 9pm", "Gaming before 9pm")
    await user.clear(what())
    await user.type(what(), "ch")
    await screen.findByText("Ch before 9pm") // answered, the box still at it
    await user.type(what(), "ess")
    expect(what().value).toBe("chess")
    expect(await screen.findByText("Chess before 9pm")).toBeTruthy()
    expect(what().value).toBe("chess")
  })

  it("Hours takes two digits, says its range, and never sends nothing or 60", async () => {
    const { user } = await typeRule("At most 6 hours a day", "At most 6 h a day")
    const hours = () => newRule().getByRole("spinbutton", { name: "Hours" }) as HTMLInputElement
    await user.clear(hours())
    expect(hours().value).toBe("")
    expect(newRule().getByText(/from 1 to 16/)).toBeTruthy()
    expect(addButton().disabled).toBe(true)
    await user.type(hours(), "10")
    expect(hours().value).toBe("10")
    expect(await screen.findByText("At most 10 h a day")).toBeTruthy()
    expect(newRule().queryByText(/from 1 to 16/)).toBeNull()
    await user.type(hours(), "0") // 100
    expect(newRule().getByText(/from 1 to 16/)).toBeTruthy()
    expect(addButton().disabled).toBe(true)
    await new Promise((r) => setTimeout(r, 500))
    expect(screen.queryByText("At most 100 h a day")).toBeNull()
    expect(screen.queryByText("At most 0 h a day")).toBeNull()
    expect(screen.getByText("At most 10 h a day")).toBeTruthy() // the reading stays at the last that made sense
  })
})

// 24 Dec, the audit: typing "reading" there kept only readings out of Saturday mornings, and the rule still said "Keep
// Sat 8am–12pm free". Time kept free is free of all work.
describe("time kept free", () => {
  it("has its days to change, and no What", async () => {
    const { user } = await typeRule("keep saturday mornings free", "Keep Sat 8am–12pm free")
    expect(newRule().queryByRole("textbox", { name: "What" })).toBeNull()
    expect(newRule().queryByText("What")).toBeNull()
    await user.click(newRule().getByRole("button", { name: "Weekdays" }))
    expect(await screen.findByText("Keep weekdays 8am–12pm free")).toBeTruthy()
  })
})

describe("a part left blank or half made", () => {
  it("clearing What or the time keeps the reading and its boxes", async () => {
    const { user } = await typeRule("Piano between 8am and 12pm", "Piano between 8am and 12pm")
    const read = stub("rule_read", () => undefined)
    try {
      await user.clear(what())
      await new Promise((r) => setTimeout(r, 600))
      expect(screen.getByText("Friday read this as")).toBeTruthy()
      expect(what().value).toBe("")
      expect(addButton().disabled).toBe(true) // nothing to add it for yet
      await user.type(what(), "yoga")
      expect(await screen.findByText("Yoga between 8am and 12pm")).toBeTruthy()
      const at = newRule().getByRole("textbox", { name: "At" }) as HTMLInputElement
      await user.clear(at)
      await user.tab()
      await new Promise((r) => setTimeout(r, 600))
      expect(screen.getByText("Yoga between 8am and 12pm")).toBeTruthy()
      expect(at.value).toBe("8am") // put back
      const until = newRule().getByRole("textbox", { name: "Until" }) as HTMLInputElement
      await user.clear(until)
      await user.tab()
      expect(until.value).toBe("12pm")
      // no blank ever went to Friday
      for (const { url } of read.asked) expect(decodeURIComponent(url)).not.toMatch(/"(subject|at|until)":""/)
    } finally {
      read.restore()
    }
  })

  it("picking between gives an end to it, never “and None”", async () => {
    const { user } = await typeRule("No gaming after 9pm", "Gaming before 9pm")
    for (const pick of ["between", "not between"]) {
      await user.click(newRule().getByRole("button", { name: pick }))
      expect(await screen.findByText(pick === "between" ? "Gaming between 9pm and 11pm" : "No gaming between 9pm and 11pm")).toBeTruthy()
      expect((newRule().getByRole("textbox", { name: "Until" }) as HTMLInputElement).value).toBe("11pm")
      expect(document.body.textContent).not.toContain("and None")
    }
  })

  it("an end you gave stays when you go from between to not between", async () => {
    const { user } = await typeRule("Piano between 8am and 12pm", "Piano between 8am and 12pm")
    await user.click(newRule().getByRole("button", { name: "not between" }))
    expect(await screen.findByText("No piano between 8am and 12pm")).toBeTruthy()
  })

  // 23 Dec, the audit: a rule that lacks a part comes back read, with no sentence and what's missing said instead
  it("what a rule still lacks is said, with its boxes there to say it, and it isn't added until then", async () => {
    const read = { kind: "days", subject: "work", rel: "not_on", at: null, until: null, days: null as string[] | null, amount: null }
    const answers = stub("rule_read", (_, url) => {
      const days = /sat/.test(decodeURIComponent(url)) ? ["sat", "sun"] : null
      return { reading: { ...read, days }, strength: "Prefer", sentence: days ? "No work on weekends" : "", effect: days ? "Friday avoids those hours" : "Pick at least one day", conflicts: [] }
    })
    try {
      const { user } = await typeRule("No work on", "Pick at least one day.")
      expect(newRule().queryByText("Friday read this as")).toBeNull()
      expect(box().closest('[data-tour="rule-new"]')!.querySelector(".fr-h")).toBeNull() // no blank rule
      expect(newRule().queryByText(/unless it has to/)).toBeNull()
      expect(addButton().disabled).toBe(true)
      await user.type(box(), "{Enter}")
      expect(sent.some((s) => s.name === "rule_add")).toBe(false)
      await user.click(newRule().getByRole("button", { name: "Weekends" }))
      expect(await screen.findByText("No work on weekends")).toBeTruthy()
      expect(newRule().queryByText(/Pick at least one day/)).toBeNull()
      expect(addButton().disabled).toBe(false)
    } finally {
      answers.restore()
    }
  })

  it("a rule about days has no Every day to pick: it would keep it from none", async () => {
    await typeRule("No homework on Sundays", /^No homework on Sun/)
    expect(newRule().getByRole("button", { name: "Weekends" })).toBeTruthy()
    expect(newRule().queryByRole("button", { name: "Every day" })).toBeNull()
  })
})

const RULE_ANSWER = (sentence: string) => ({ command_id: null, result: { reply: "", actions: [{ command: "rule_add", input: { text: sentence }, sentence, error: null }] } })

describe("asking the AI", () => {
  it("drops an answer for words changed since, and Enter adds what's there now", async () => {
    const answer = later<unknown>()
    const ai = stub("ask_claude", () => answer.promise)
    try {
      const { user } = await openFriday("/rules")
      await user.type(await screen.findByRole("textbox", { name: "New rule" }), "blorp the zinger")
      await screen.findByText(/Friday can’t read this one itself/)
      await user.keyboard("{Enter}")
      await waitFor(() => expect(ai.asked).toHaveLength(1))
      await user.clear(box())
      await user.type(box(), "No chess after 9pm")
      await screen.findByText("Chess before 9pm")
      // the old answer is still coming: the new rule can be added all the same
      await act(async () => answer.give(RULE_ANSWER("Zinger only on Mondays")))
      await new Promise((r) => setTimeout(r, 100))
      expect(screen.queryByText("Zinger only on Mondays")).toBeNull()
      await user.keyboard("{Enter}")
      expect((await waitForSent("rule_add")).body).toMatchObject({ text: "No chess after 9pm" })
    } finally {
      ai.restore()
    }
  })

  it("the new rule is added while the old answer is still coming", async () => {
    const ai = stub("ask_claude", () => new Promise(() => undefined))
    try {
      const { user } = await openFriday("/rules")
      await user.type(await screen.findByRole("textbox", { name: "New rule" }), "blorp the zinger")
      await screen.findByText(/Friday can’t read this one itself/)
      await user.keyboard("{Enter}")
      await waitFor(() => expect(ai.asked).toHaveLength(1))
      await user.clear(box())
      await user.type(box(), "No poker after 9pm")
      await screen.findByText("Poker before 9pm")
      await user.keyboard("{Enter}")
      expect((await waitForSent("rule_add")).body).toMatchObject({ text: "No poker after 9pm" })
    } finally {
      ai.restore()
    }
  })

  it("counts the seconds, and Stop stops waiting", async () => {
    const answer = later<unknown>()
    const ai = stub("ask_claude", () => answer.promise)
    try {
      const { user } = await openFriday("/rules")
      await user.type(await screen.findByRole("textbox", { name: "New rule" }), "blorp the zinger")
      await screen.findByText(/Friday can’t read this one itself/)
      await user.keyboard("{Enter}{Enter}") // asked once
      expect(await newRule().findByText(/^Asking .+… [1-9]\d*s$/)).toBeTruthy()
      await user.click(newRule().getByRole("button", { name: "Stop" }))
      expect(await screen.findByText(/Friday can’t read this one itself/)).toBeTruthy()
      await act(async () => answer.give(RULE_ANSWER("Zinger only on Mondays")))
      await new Promise((r) => setTimeout(r, 100))
      expect(screen.queryByText("Zinger only on Mondays")).toBeNull()
      expect(screen.queryByText(/couldn’t read it/)).toBeNull() // stopping isn't a failure
      expect(ai.asked).toHaveLength(1)
      await user.click(newRule().getByRole("button", { name: /^Ask / })) // and it can be asked again
      await waitFor(() => expect(ai.asked).toHaveLength(2))
    } finally {
      ai.restore()
    }
  })
})

describe("when Friday can't be reached", () => {
  it("a rule that couldn't be read says so, with Try again", async () => {
    let up = false
    const read = stub("rule_read", () => (up ? undefined : noAnswer()))
    try {
      const { user } = await openFriday("/rules")
      await user.type(await screen.findByRole("textbox", { name: "New rule" }), "No bridge after 9pm")
      expect((await newRule().findByRole("alert")).textContent).toMatch(/Friday's server didn't answer/)
      await user.click(box())
      await user.keyboard("{Enter}")
      expect((await newRule().findByRole("alert")).textContent).toMatch(/Friday's server didn't answer/)
      expect(sent.some((s) => s.name === "rule_add")).toBe(false)
      up = true
      await user.click(newRule().getByRole("button", { name: "Try again" }))
      expect(await screen.findByText("Bridge before 9pm")).toBeTruthy()
      expect(newRule().queryByRole("alert")).toBeNull()
    } finally {
      read.restore()
    }
  })

  it("the list says so too, and counts nothing it hasn't read", async () => {
    const answer = later<void>()
    let up = false
    const list = stub("rules", () => (up ? undefined : answer.promise.then(noAnswer)))
    try {
      const { user } = await openFriday("/rules")
      await screen.findByRole("textbox", { name: "New rule" })
      expect(screen.queryByText(/of them yours/)).toBeNull() // still reading
      answer.give()
      expect(await screen.findByText(/Your rules couldn’t be read/)).toBeTruthy()
      expect(screen.queryByText(/of them yours/)).toBeNull()
      up = true
      await user.click(screen.getByRole("button", { name: "Try again" }))
      expect(await screen.findByText(/^\d+ on, \d+ of them yours$/)).toBeTruthy()
    } finally {
      list.restore()
    }
  })

  it("the count of yours is of those that are on", async () => {
    const yours = (await rules()).filter((r) => r.source === "you")
    const on = yours.filter((r) => r.enabled)
    await friday.c("rule_set", { name: on[0].name, enabled: false })
    await openFriday("/rules")
    const all = (await rules()).filter((r) => r.enabled)
    expect(await screen.findByText(`${all.length} on, ${on.length - 1} of them yours`)).toBeTruthy()
    await friday.c("rule_set", { name: on[0].name, enabled: true })
  })
})
