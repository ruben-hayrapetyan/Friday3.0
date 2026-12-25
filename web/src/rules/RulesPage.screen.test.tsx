// Rules over Alex's sample: typing a rule shows how Friday read it, to correct and weigh before adding; what Friday
// can't read goes to the AI; every rule below has its switch, its strength and delete; rules that bend can ask what
// they're up against, and rules that contradict say so. Your week's paces are here too.
import { cleanup, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, holdCommand, openFriday, waitForSent } from "@/test/friday"
import { showsViolated } from "./order"

type Rule = { name: string; sentence: string; enabled: boolean; strength: string; source: string; background?: boolean; wins_over?: string[]; gives_way_to?: string[] }
const rules = () => friday.q<Rule[]>("rules")
const rule = async (sentence: string) => (await rules()).find((r) => r.sentence === sentence)

const box = () => screen.getByRole("textbox", { name: "New rule" })
/** The box a new rule is typed in, with Friday's reading of it. */
const newRule = () => within(box().closest('[data-tour="rule-new"]') as HTMLElement)
/** The rule's row: the switch's row, found by its sentence. */
const rowOf = (sentence: string) => screen.getByRole("switch", { name: new RegExp(`^Switch (off|on) ${sentence.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`) }).closest(".fr-rule-row") as HTMLElement

describe("the Rules page", () => {
  it("lists every rule with how many are on and yours, and the built-in rest folded away", async () => {
    await openFriday("/rules")
    expect(await screen.findByText(/^\d+ on, 3 of them yours$/)).toBeTruthy()
    expect(screen.getByText("No work after 11pm")).toBeTruthy()
    expect(screen.getAllByText("Yours").length).toBe(3)
    expect(screen.getAllByText("Built in").length).toBeGreaterThan(3)
    expect(screen.getByText(/How Friday fills in the rest \(\d+\)/)).toBeTruthy()
  })

  it("lists the rules strongest first, A–Z within each strength, the ones switched off last", async () => {
    // 23 Nov: "organize rules based on either importance or alphabetically"; your choice: strongest first, then A–Z
    await openFriday("/rules")
    await screen.findByText(/^\d+ on, 3 of them yours$/)
    const byName = new Map((await rules()).map((r) => [r.name, r]))
    const shown = [...document.querySelectorAll<HTMLElement>(".fr-rule-row[data-rule]")].map((row) => byName.get(row.dataset.rule as string) as Rule)
    const rank = (r: Rule) => [Number(!r.enabled), { Always: 0, Strongly: 1, Prefer: 2 }[r.strength] ?? 3] as const
    const firstFolded = shown.findIndex((r) => r?.background)
    const listed = (firstFolded < 0 ? shown : shown.slice(0, firstFolded)).filter(Boolean)
    for (let i = 1; i < listed.length; i++) {
      const [a, b] = [listed[i - 1], listed[i]]
      const [ra, rb] = [rank(a), rank(b)]
      const order = ra[0] - rb[0] || ra[1] - rb[1] || a.sentence.localeCompare(b.sentence, undefined, { sensitivity: "base" })
      expect(order, `${a.sentence} before ${b.sentence}`).toBeLessThanOrEqual(0)
    }
    expect(listed.length).toBeGreaterThan(3)
  })

  it("has no Rules lab: no link to one, no switch for it, and an old link to it opens Rules", async () => {
    // 15 Nov, the user: "i don't think we need a rules lab"
    await openFriday("/settings/advanced")
    await screen.findByText("Every setting")
    expect(screen.queryByText(/Rules lab/)).toBeNull()
    expect(screen.queryByRole("switch", { name: /Rules lab/ })).toBeNull()
    cleanup()
    await openFriday("/lab/rules/dials")
    await waitFor(() => expect(window.location.hash).toBe("#/rules"))
    expect(screen.queryByRole("link", { name: /Try new rule designs/ })).toBeNull()
  })

  it("has no row of examples under the box, and a rule typed is read as you type it", async () => {
    // 14 Nov: the "Try" row of 16 gray examples under the box was too many ("all of those [gray] boxes after try");
    // the box's placeholder is the one example left
    const { user } = await openFriday("/rules")
    expect((await screen.findByRole("textbox", { name: "New rule" })).getAttribute("placeholder")).toBe("I prefer eating lunch before 1pm")
    expect(screen.queryByText("Try")).toBeNull()
    for (const example of ["No work after 10pm", "Gym is optional", "Deep work in the morning"]) expect(screen.queryByRole("button", { name: example })).toBeNull()
    await user.type(box() as HTMLInputElement, "Deep work in the morning")
    expect(await screen.findByText("Friday read this as")).toBeTruthy()
    expect(await screen.findByText("Deep work between 8am and 12pm")).toBeTruthy()
    // what, when and which days, to correct
    expect((screen.getByRole("textbox", { name: "What" }) as HTMLInputElement).value).toBe("deep work")
    expect(screen.getByRole("button", { name: "Every day" }).getAttribute("aria-pressed")).toBe("true")
  })

  it("keeps showing its reading while the next one is read, rather than blinking away as you type", async () => {
    // 14 Nov: each keystroke's reading was a new query with nothing to show until the server answered, so the reading
    // and the button's words came and went while typing (a full check under load clicked "Ask" in such a gap)
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "No work after 10pm")
    expect(await screen.findByText("Friday read this as")).toBeTruthy()
    let blinked = false // the reading gone from the page at any moment until the next one shows
    const watch = new MutationObserver(() => (blinked ||= !document.body.textContent?.includes("Friday read this as")))
    watch.observe(document.body, { childList: true, subtree: true, characterData: true })
    await user.type(box(), " on weekdays")
    expect(await screen.findByText("No work after 10pm on weekdays")).toBeTruthy()
    watch.disconnect()
    expect(blinked).toBe(false)
  })

  it("adds a rule as read, at the strength you pick", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "No work after 10pm")
    expect(await screen.findByText("Friday read this as")).toBeTruthy()
    expect(screen.getByText(/Friday avoids those hours, unless it has to./)).toBeTruthy()
    await user.click(newRule().getByRole("button", { name: "Always" }))
    expect(await screen.findByText("Friday avoids those hours. It never bends.")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Add rule" }))
    const sent = await waitForSent("rule_add")
    expect(sent.body).toMatchObject({ text: "No work after 10pm", strength: "Always", overrides: {} })
    // the box clears, and the rule is listed with its switch
    await waitFor(() => expect((box() as HTMLInputElement).value).toBe(""))
    expect((await rule("No work after 10pm"))?.strength).toBe("Always")
  })

  it("says that a limit at Always gives way to a deadline, where hours never do", async () => {
    // 24 Dec, the user's answer: "At most 2 h a day" said it never bends, and the plan went past it for a deadline
    const { user } = await openFriday("/rules")
    expect(await screen.findByText(/Hours marked Always are never planned in. Most other rules, even at Always, give way when work would be late./)).toBeTruthy()
    expect(screen.queryByText(/never bend;/)).toBeNull()
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "At most 2 hours a day")
    await screen.findByText("At most 2 h a day")
    await user.click(newRule().getByRole("button", { name: "Always" }))
    expect(await newRule().findByText("Friday plans less on full days. Always holds it hardest, but it still gives way when work would be late.")).toBeTruthy()
    expect(newRule().queryByText(/never bends/)).toBeNull()
    await user.clear(box())
    await user.type(box(), "Put small tasks in small gaps and big ones in long blocks") // one with only a strength to pick
    await user.click(await newRule().findByRole("button", { name: "Always" }))
    expect(await newRule().findByText(/long free stretches for long work\. Always holds it hardest, but it still gives way/)).toBeTruthy()
  })

  it("corrects what Friday read: which days, when, and back to its reading", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "No gaming after 9pm")
    await screen.findByText("Friday read this as")
    await user.click(screen.getByRole("button", { name: "Weekdays" }))
    await user.click(await screen.findByRole("button", { name: "between" }))
    expect(await screen.findByRole("button", { name: "Use Friday’s reading" })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Use Friday’s reading" }))
    await waitFor(() => expect(screen.queryByRole("button", { name: "Use Friday’s reading" })).toBeNull())
    await user.click(screen.getByRole("button", { name: "Weekends" }))
    await screen.findByRole("button", { name: "Use Friday’s reading" })
    // ↩ in the box adds it, with the correction
    await user.click(box())
    await user.keyboard("{Enter}")
    const sent = await waitForSent("rule_add")
    expect(sent.body).toMatchObject({ text: "No gaming after 9pm", overrides: { days: ["sat", "sun"] } })
  })

  it("reads a cap with its hours to change, and says what it overlaps", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "At most 6 hours a day")
    expect(await screen.findByText("At most 6 h a day")).toBeTruthy()
    expect(await screen.findByText(/Overlaps/)).toBeTruthy()
    expect(screen.getByText(/the lower one is what counts/)).toBeTruthy()
    const hours = screen.getByRole("spinbutton")
    expect((hours as HTMLInputElement).value).toBe("6")
  })

  it("warns before adding a rule that contradicts one, and can add it in that one's place", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "Keep Saturday mornings free")
    expect(await screen.findByText(/Contradicts/)).toBeTruthy()
    expect(screen.getByText(/together they leave no time for gym on Saturdays/)).toBeTruthy()
    expect(screen.getByText(/Friday would bend one of them/)).toBeTruthy()
    await user.click(newRule().getByRole("button", { name: "Always" }))
    expect(await screen.findByText(/This one is Always, so that one would give way there./)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Add this, and switch that one off" }))
    expect((await waitForSent("rule_add")).body).toMatchObject({ text: "Keep Saturday mornings free", strength: "Always" })
    expect((await waitForSent("rule_set")).body).toEqual({ name: "you:gym-between-8am-and-12pm", enabled: false })
    await waitFor(async () => expect((await rule("Gym between 8am and 12pm"))?.enabled).toBe(false))
  })

  it("says how a pace for a day reads, with no strength to pick", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "Go easier on Saturdays")
    expect(await screen.findByText(/It shows under Your week./)).toBeTruthy()
    expect(screen.queryByText("Strength")).toBeNull()
  })

  it("says how a rule about events reads, and one placed close to its exam", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "Gym is optional")
    expect(await screen.findByText(/uses their time only when work would be late otherwise/)).toBeTruthy()
    await user.clear(box())
    await user.type(box(), "Exam prep as close to the exam as possible")
    expect(await screen.findByText(/unless work would be late./)).toBeTruthy()
    expect(screen.getByText("Strength")).toBeTruthy()
  })

  it("hands what Friday can't read to the AI, and adds what it ticks", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "blorp the zinger")
    expect(await screen.findByText(/Friday can’t read this one itself/)).toBeTruthy()
    const ask = await screen.findByRole("button", { name: /^Ask / })
    await user.click(ask)
    const asked = await waitForSent("ask_claude")
    expect(asked.body).toEqual({ text: "blorp the zinger", purpose: "rule" })
    // whatever it answers is shown here, before anything changes
    expect(await newRule().findByText(/read this as|had no rule to suggest|couldn’t read it/, undefined, { timeout: 20_000 })).toBeTruthy()
    // the sample's stand-in AI has no rule for it: the button asks again
    expect(newRule().getByRole("button", { name: /Ask again|Add/ })).toBeTruthy()
  })

  it("asks the AI to read again a rule Friday read, and goes back to Friday's reading", async () => {
    const { user } = await openFriday("/rules")
    await user.type(await screen.findByRole("textbox", { name: "New rule" }), "No work after 10pm on Sundays")
    await screen.findByText(/Friday read this as/)
    await user.click(screen.getByRole("button", { name: /Not what you meant\? Ask/ }))
    await waitForSent("ask_claude")
    await user.click(await screen.findByRole("button", { name: "Back to Friday’s reading" }, { timeout: 20_000 }))
    expect(await screen.findByText(/Friday read this as/)).toBeTruthy()
  })

  it("switches a rule off and on", async () => {
    const { user } = await openFriday("/rules")
    const off = await screen.findByRole("switch", { name: "Switch off No work after 11pm" })
    await user.click(off)
    expect((await waitForSent("rule_set")).body).toEqual({ name: "you:no-work-after-11pm", enabled: false })
    await waitFor(async () => expect((await rule("No work after 11pm"))?.enabled).toBe(false))
  })

  it("shows a rule switched off as off, and switches it on", async () => {
    const { user } = await openFriday("/rules")
    const on = await screen.findByRole("switch", { name: "Switch on No work after 11pm" })
    expect(on.getAttribute("aria-checked")).toBe("false")
    await user.click(on)
    expect((await waitForSent("rule_set")).body).toEqual({ name: "you:no-work-after-11pm", enabled: true })
    await waitFor(async () => expect((await rule("No work after 11pm"))?.enabled).toBe(true))
  })

  it("changes how strongly a rule holds", async () => {
    const { user } = await openFriday("/rules")
    const row = await waitFor(() => rowOf("No work after 9pm on Fri"))
    await user.click(within(row).getByRole("button", { name: "Strongly" }))
    expect((await waitForSent("rule_set")).body).toEqual({ name: "you:no-work-after-9pm-on-fri", strength: "Strongly" })
    await waitFor(async () => expect((await rule("No work after 9pm on Fri"))?.strength).toBe("Strongly"))
    // a built-in rule bends at most strongly: no Always to pick
    expect(within(rowOf("Wind down before bed")).queryByRole("button", { name: "Always" })).toBeNull()
  })

  it("deletes a rule of yours", async () => {
    const { user } = await openFriday("/rules")
    await screen.findByText("No work after 9pm on Fri")
    await user.click(within(rowOf("No work after 9pm on Fri")).getByRole("button", { name: "Delete rule" }))
    expect((await waitForSent("rule_remove")).body).toEqual({ name: "you:no-work-after-9pm-on-fri" })
    await waitFor(async () => expect(await rule("No work after 9pm on Fri")).toBeUndefined())
  })

  it("no longer lists a rule you deleted", async () => {
    await openFriday("/rules")
    await screen.findByText("No work after 11pm")
    expect(screen.queryByText("No work after 9pm on Fri")).toBeNull()
  })

  it("says on which days a rule is violated, and why in words", async () => {
    // 14 Nov: "Violated on Tue, Thu" and a Why? that names the work and its due, or the rule it clashes with; never
    // "Gives way in this plan", "What to?" or "Weighed far higher, it bends no less…"
    const { user } = await openFriday("/rules")
    const asks = await screen.findAllByRole("button", { name: "Why?" })
    expect(screen.queryByText(/Gives way in this plan/)).toBeNull()
    expect(screen.queryByRole("button", { name: "What to?" })).toBeNull()
    const violated = (await friday.q<(Rule & { violated: string[]; effect: string })[]>("rules")).filter(showsViolated)
    expect(asks.length).toBe(violated.length)
    for (const r of violated) {
      expect(r.effect).toMatch(/^Violated on (Mon|Tue|Wed|Thu|Fri|Sat|Sun)/)
      expect(within(document.querySelector(`[data-rule="${r.name}"]`) as HTMLElement).getByText(new RegExp(`^${r.effect}`))).toBeTruthy()
    }
    const why = asks[0]
    const row = why.closest(".fr-rule-row") as HTMLElement
    expect(why.getAttribute("aria-expanded")).toBe("false")
    await user.click(why)
    expect(why.getAttribute("aria-expanded")).toBe("true")
    // the work that took the time, said at once from the plan
    expect((await within(row).findAllByText(/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun).*: .*needed (those hours|the time)$/)).length).toBeGreaterThan(0)
    const said = await within(row).findByText(/clashes with|Friday couldn’t tell/, undefined, { timeout: 30_000 }).catch(() => null)
    expect(within(row).queryByText(/bends no less/)).toBeNull()
    // 15 Nov: a clash says why ("…: finishing Lab 9 2 days sooner splits it into 3 sittings instead of 1."), and asks
    // which should win only when your answer decides it
    const clash = await friday.q<{ ask: boolean; because: string }>("rule_clash", { name: row.dataset.rule as string })
    if (said?.textContent?.includes("clashes with") && !clash.ask) {
      expect(said.textContent).toMatch(/clashes with “[^”]+”: .+\.$/)
      expect(within(row).queryAllByRole("button").filter((b) => b.className.includes("btn-secondary"))).toEqual([])
    }
    if (said?.textContent?.includes("clashes with") && clash.ask) {
      expect(said.textContent).toMatch(/clashes with “[^”]+”: .+\. Which should win\?$/)
      const [mine] = within(row).getAllByRole("button").filter((b) => b.className.includes("btn-secondary"))
      await user.click(mine)
      expect((await waitForSent("rule_win")).body).toMatchObject({ winner: expect.any(String), loser: expect.any(String) })
      // the panel stays open, saying what was decided
      expect(await within(row).findByText(/wins from now on/)).toBeTruthy()
      expect(why.getAttribute("aria-expanded")).toBe("true")
    }
  }, 60_000)

  it("says which of two contradicting rules wins, and changes it on a click", async () => {
    await friday.c("rule_add", { text: "Keep Sunday mornings free", overrides: {}, strength: "Prefer" })
    await friday.c("rule_set", { name: "you:gym-between-8am-and-12pm", enabled: true })
    const { user } = await openFriday("/rules")
    const row = await waitFor(() => rowOf("Keep Sun 8am–12pm free"))
    expect(within(row).getByText(/Which should win\?/)).toBeTruthy()
    await user.click(within(row).getByRole("button", { name: "Keep Sun 8am–12pm free" }))
    const won = await waitForSent("rule_win")
    expect(won.body).toMatchObject({ winner: expect.stringContaining("sun"), loser: "you:gym-between-8am-and-12pm" })
    await waitFor(async () => expect((await rule("Keep Sun 8am–12pm free"))?.wins_over?.length).toBeGreaterThan(0))
  })

  it("shows the winner on both rules, and swaps it from either", async () => {
    const { user } = await openFriday("/rules")
    const wins = await screen.findByRole("button", { name: /Wins over “Gym between 8am and 12pm”/ })
    expect(screen.getByRole("button", { name: /Gives way to “Keep Sun 8am–12pm free”/ })).toBeTruthy()
    // swapped on both rows at once, before Friday answers (20 Dec, goal 3: "every action shows at once")
    const held = holdCommand("rule_win")
    try {
      await user.click(wins)
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Gives way to “Gym between 8am and 12pm”/ })).toBeTruthy()
        expect(screen.getByRole("button", { name: /Wins over “Keep Sun 8am–12pm free”/ })).toBeTruthy()
      }, { timeout: 1500 })
    } finally {
      held.release()
      held.restore()
    }
    expect((await waitForSent("rule_win")).body).toMatchObject({ winner: "you:gym-between-8am-and-12pm" })
    await waitFor(async () => expect((await rule("Gym between 8am and 12pm"))?.wins_over?.length).toBeGreaterThan(0))
  })

  it("steps a day of your week through the paces", async () => {
    const { user } = await openFriday("/rules")
    const sat = await screen.findByRole("button", { name: /^Sat(?!urday)/ }) // not the small month's "Saturday, November 14"
    expect(sat.getAttribute("title")).toMatch(/every week/)
    const before = sat.textContent
    await user.click(sat)
    const sent = await waitForSent("settings_set")
    expect(sent.body).toMatchObject({ key: "pace", value: { weekly: { sat: expect.any(String) } } })
    const pace = (sent.body as { value: { weekly: { sat: string } } }).value.weekly.sat
    expect(before).not.toContain(pace)
    await waitFor(async () => expect(((await friday.q("settings")) as { pace: { weekly: Record<string, string> } }).pace.weekly.sat).toBe(pace))
  })

  it("shows a day's pace set for every week", async () => {
    await openFriday("/rules")
    const sat = await screen.findByRole("button", { name: /^Sat(?!urday)/ }) // not the small month's "Saturday, November 14"
    expect(sat.textContent).toBe("SatEasy")
  })
})
