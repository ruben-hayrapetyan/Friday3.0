// Breaks (tests/features.toml: vacations): Settings → Breaks → Add a break, named, its days chosen and Off, is added
// (vacation_add) and its days are break days on the calendar; opened again, its meals switch and its name change it
// as you go (vacation_edit); Delete break takes it away (vacation_delete). A Light break from today shows on the
// plan as a list for the day (vacation_day), and ticking a thing on it counts it (vacation_tick). Checked on the page
// and on the server.

const settle = async (check, what, ms = 20_000) => {
  for (let end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 300))) if (await check()) return
  throw new Error(`waited ${ms / 1000}s for ${what}`)
}
const named = async (q, name) => (await q("vacations")).vacations.find((v) => v.name === name)
/** A date field set as a person picks a day: its value, then the events a date picker sends. */
const setDate = (evaluate, label, value) =>
  evaluate(`(() => {
    const el = document.querySelector('input[aria-label="${label}"]')
    if (!el) return false
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, "${value}")
    el.dispatchEvent(new Event("input", { bubbles: true }))
    el.dispatchEvent(new Event("change", { bubbles: true }))
    return true
  })()`)
const breakDay = async (q, date) => (await q("calendar", { start: date, days: 1 })).days[0].vacation

export default [
  {
    name: "Add a break, named, on chosen days and Off, is added and its days are break days",
    async run({ open, click, type, has, until, q, evaluate, day, expect }) {
      const [first, last] = [day(8), day(9)]
      expect(!(await breakDay(q, first)), "the day is a break day already")
      await open("/settings/breaks")
      await click("Add a break")
      await has("A new break")
      await type("Name", "E2E trip")
      await evaluate(`[...document.querySelectorAll("[role=dialog] button.fr-well")][0]?.click()`) // the Days row
      await until(`!!document.querySelector('input[aria-label="First day"]')`, 10_000, "the day pickers")
      expect(await setDate(evaluate, "First day", first), "no First day field")
      expect(await setDate(evaluate, "Last day", last), "no Last day field")
      await has("2 days")
      await click("Work during the break") // Friday's own menu (25 Nov: it opened a panel the dialog's width)
      await click("Off")
      await click("Add break")
      await settle(async () => !!(await named(q, "E2E trip")), "the break on the server")
      const v = await named(q, "E2E trip")
      expect(v.start === first && v.end === last && v.mode === "off", `added as ${JSON.stringify(v)}`)
      await has("E2E trip")
      const said = await breakDay(q, first)
      expect(said && said.name === "E2E trip", `the calendar's ${first} isn't the break: ${JSON.stringify(said)}`)
      expect(!(await breakDay(q, day(10))), "the day after the break is a break day")
    },
  },
  {
    name: "a break opened again changes as you go: its meals switch and its name",
    async run({ open, click, type, has, until, q, press, expect }) {
      const v = await named(q, "E2E trip")
      await open("/settings/breaks")
      await click("E2E trip")
      await has("Changes are saved as you make them.")
      await click("Plan meals during the break")
      await settle(async () => (await named(q, "E2E trip"))?.plan_meals === !v.plan_meals, "meals switched on the server")
      await type("Name", "E2E trip away", { enter: true })
      await settle(async () => !!(await named(q, "E2E trip away")), "the new name on the server")
      expect((await named(q, "E2E trip away")).id === v.id, "renaming made another break")
      await click("Done")
      await until(`!document.body.innerText.includes("Changes are saved as you make them.")`, 10_000, "the break closed")
      await has("E2E trip away")
    },
  },
  {
    name: "Delete break takes it off the page, the server and the calendar",
    async run({ open, click, has, until, q, day, expect }) {
      await open("/settings/breaks")
      await click("E2E trip away")
      await click("Delete break")
      await settle(async () => !(await named(q, "E2E trip away")), "the break gone from the server")
      await until(`!document.body.innerText.includes("E2E trip away")`, 10_000, "the break gone from the page")
      expect(!(await breakDay(q, day(8))), "its day is still a break day")
    },
  },
  {
    name: "a Light break from today is a list on the plan; ticking a thing counts it, unticking takes it back",
    async run({ open, click, has, until, q, c, planned, evaluate, day, expect }) {
      const today = day(0)
      const made = await c("vacation_add", { name: "E2E light days", start: today, end: day(1), mode: "light", work_min: 120 })
      try {
        await planned()
        const list = await settle(async () => (await q("vacation_day", { date: today })).items?.length > 0, "the day's list on the server", 60_000).then(() => q("vacation_day", { date: today }))
        const thing = list.items.find((t) => !t.ticked && !t.done)
        expect(thing, `nothing to tick on today's list: ${JSON.stringify(list.items)}`)
        await open("/")
        await has("E2E light days")
        // today's list under its date, each thing's tick named for it (20 Dec: the list moved from a drawer beside the
        // calendar into it, its next three under each break day's date)
        const own = `[role=checkbox][aria-label=${JSON.stringify(thing.title)}]`
        await until(`!!document.querySelector(${JSON.stringify(own)})`, 10_000, `${thing.title}'s tick under today's date`)
        await evaluate(`document.querySelector(${JSON.stringify(own)}).click()`)
        await settle(async () => (await q("vacation_day", { date: today })).items.find((t) => t.item_id === thing.item_id)?.ticked, "ticked on the server")
        await until(`document.body.innerText.includes("1/")`, 10_000, "the day's count going up")
        // the day view has the whole list, ticked things too: unticked there
        await evaluate(`[...document.querySelectorAll('[role=group][aria-label=View] button')].find((b) => b.innerText.trim() === "Day")?.click()`)
        await until(`[...document.querySelectorAll(".fr-hover")].some((r) => r.innerText.includes(${JSON.stringify(thing.title)}) && r.querySelector('[role=checkbox][aria-label="Mark not done"]'))`, 10_000, `${thing.title} ticked, in the day's list`)
        const untick = await evaluate(`(() => {
          const row = [...document.querySelectorAll(".fr-hover")].find((r) => r.innerText.includes(${JSON.stringify(thing.title)}) && r.querySelector('[role=checkbox]'))
          const b = row?.querySelector('[role=checkbox][aria-label="Mark not done"]')
          if (!b) return false
          b.click()
          return true
        })()`)
        expect(untick, "no Mark not done once ticked")
        await settle(async () => !(await q("vacation_day", { date: today })).items.find((t) => t.item_id === thing.item_id)?.ticked, "unticked on the server")
      } finally {
        await c("vacation_delete", { id: made.result.id ?? (await named(q, "E2E light days")).id })
      }
      expect(!(await named(q, "E2E light days")), "the light break wasn't deleted")
    },
  },
  {
    // 6 Dec: nothing held a menu's list to 440px but the length of its longest hint: this list was 440px in Chrome on
    // a Mac and 441 on Linux, where the first test here failed. A hint a little longer (another font, other words) wraps.
    name: "the Work list is 440px wide at most however long a hint is: a longer hint wraps inside it",
    async run({ open, click, has, until, evaluate, expect }) {
      await open("/settings/breaks")
      await click("Add a break")
      await has("A new break")
      await click("Work during the break")
      const list = `document.querySelector('[role=listbox][aria-label="Work during the break"]')`
      await until(`!!${list}`, 10_000, "the Work list")
      const seen = await evaluate(`(() => {
        const list = ${list}
        const hint = list.querySelector(".fr-menu-hint")
        // a line's height, from one word set as the hint is (the hint itself is on two lines already where its words
        // measure a pixel over: Chrome on Linux)
        const word = hint.cloneNode(false)
        word.textContent = "Off"
        hint.after(word)
        const line = word.getBoundingClientRect().height
        word.remove()
        hint.textContent += " And a few more words than it has today, as another font or another language would give it."
        const box = list.getBoundingClientRect()
        const words = hint.getBoundingClientRect()
        return { width: box.width, inside: words.left >= box.left && words.right <= box.right, lines: words.height / line }
      })()`)
      expect(seen.width <= 440, `the list is ${seen.width}px wide with a longer hint (at most 440)`)
      expect(seen.inside, "the longer hint runs out of the list")
      expect(seen.lines >= 1.9, `the longer hint is on ${seen.lines} lines, not wrapped`)
    },
  },
]
