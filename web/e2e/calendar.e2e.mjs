// The calendar's days and tags (tests/features.toml: calendar): the Plan page's day headers as the server's calendar
// has them (today marked, a week, a day, three days, Next and Previous and back), a deadline's red count on its day
// that opens it and goes once it's done, a break on its days, and a tag on a block's card following a rename. Each
// checked on the page and against the server.

async function server(check, said, ms = 20_000) {
  for (let end = Date.now() + ms; ; await new Promise((r) => setTimeout(r, 250))) {
    const found = await check()
    if (found) return found
    if (Date.now() > end) throw new Error(`the server didn't come to: ${said}`)
  }
}

/** The dates of the day headers on the page, in order. */
const HEADS = `[...new Set([...document.querySelectorAll('[data-tour="calendar"] [data-drop-day]')].map((el) => el.getAttribute("data-drop-day")))]`
const heads = (until, n) => until(`((d) => d.length === ${n} && d)(${HEADS})`, 10_000, `${n} day headers`)
const plus = (date, n) => {
  const d = new Date(`${date}T12:00:00`)
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}
const tap = (until, selector, said = selector) =>
  until(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; el.click(); return true })()`, 10_000, said)

// The month's scrolling column, and what shows of it: the title, the weekday names' place, the week at the top, the
// days dimmed and the 1sts in sight, and the sidebar's small month.
const BOX = `document.querySelector(".fr-month-day")?.closest("[data-month-scroll], .fr-panel")`
const MONTH = `(() => {
  const box = ${BOX}
  if (!box) return null
  const at = box.getBoundingClientRect()
  const cells = [...box.querySelectorAll(".fr-month-day")]
  const seen = cells.filter((c) => { const r = c.getBoundingClientRect(); return r.bottom > at.top + 2 && r.top < at.bottom - 130 })
  const names = [...document.querySelectorAll("div, span")].find((e) => !e.children.length && e.textContent === "Wed" && e.getBoundingClientRect().left > 300)
  const heads = [...document.querySelectorAll(".fr-h")].map((e) => e.textContent.replace(/\\s+/g, " ").trim())
  return JSON.stringify({
    title: document.querySelector("[data-testid=day-arrows]").parentElement.querySelector(".fr-h").textContent,
    mini: heads.filter((h) => /^[A-Z][a-z]+ \\d{4}$/.test(h)).pop(),
    top: Math.round(box.scrollTop),
    names: Math.round(names?.getBoundingClientRect().top ?? -1),
    topDays: seen.slice(0, 7).map((c) => c.dataset.dropDay),
    dimmed: seen.filter((c) => Number(getComputedStyle(c).opacity) < 0.9).map((c) => c.dataset.dropDay),
    firsts: seen.filter((c) => c.dataset.dropDay.endsWith("-01")).map((c) => c.querySelector(".fr-h").textContent.replace(/\\s+/g, " ").trim()),
  })
})()`
const MONTH_FILLED = `((month) => [...document.querySelectorAll(".fr-month-day")].some((c) => c.dataset.dropDay.startsWith(month) && c.querySelector("[data-block-key]")))`
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
/** The month `by` months from `today`'s: "2027-01"; and as the title says it. */
const monthOf = (today, by) => new Date(Date.UTC(Number(today.slice(0, 4)), Number(today.slice(5, 7)) - 1 + by, 1)).toISOString().slice(0, 7)
const titleOf = (today, by) => `${MONTHS[Number(monthOf(today, by).slice(5, 7)) - 1]} ${monthOf(today, by).slice(0, 4)}`

export default [
  {
    name: "the week's day headers are the server's calendar days, today among them, and Next, Previous and back step a week",
    async run({ open, click, until, q, expect }) {
      await open("/")
      const week = await heads(until, 7)
      const cal = await q("calendar", { start: week[0], days: 7 })
      expect(JSON.stringify(cal.days.map((d) => d.date)) === JSON.stringify(week), `headers ${week} aren't the calendar's ${cal.days.map((d) => d.date)}`)
      expect(week.includes(cal.today), `today ${cal.today} isn't among ${week}`)
      await click("Next")
      const next = await until(`((d) => d.length === 7 && d[0] === ${JSON.stringify(plus(week[0], 7))} && d)(${HEADS})`, 10_000, "next week's headers")
      expect(next[6] === plus(week[0], 13), `next week ends ${next[6]}`)
      await click("Previous")
      await click("Previous")
      await until(`${HEADS}[0] === ${JSON.stringify(plus(week[0], -7))}`, 10_000, "last week's headers")
      await click("Today")
      await until(`${HEADS}[0] === ${JSON.stringify(week[0])}`, 10_000, "back to this week")
      await click("This week") // what it says now: already there, nothing moves
      expect((await heads(until, 7))[0] === week[0], "This week moved the week")
    },
  },
  {
    name: "Day shows today alone and 3 days three days; Week brings the seven back",
    async run({ open, click, until, q, expect }) {
      await open("/")
      const today = (await q("calendar")).today
      await click("Day")
      const one = await heads(until, 1)
      expect(one[0] === today, `the day view shows ${one[0]}, not today ${today}`)
      await click("3 days")
      const three = await heads(until, 3)
      expect(three.includes(today) && three[1] === plus(three[0], 1) && three[2] === plus(three[0], 2), `3 days: ${three}`)
      await click("Week")
      await heads(until, 7)
    },
  },
  {
    name: "a deadline is a red count on its day that opens it; done, it's gone from the day",
    async run({ open, click, has, until, q, c, day, expect, planned }) {
      const due = `${day(1)}T17:00`
      const id = (await c("add", { title: "E2E grant form", duration_min: 30, firmness: "hard", due })).result.item.id
      const dues = (await q("calendar", { start: day(1), days: 1 })).dues
      expect(dues.some((d) => d.item_id === id && d.due === due), "the server's calendar has no due marker for it")
      await planned()
      await open("/")
      const count = `[data-drop-day="${day(1)}"] button.fr-due-count`
      const label = await until(`document.querySelector(${JSON.stringify(count)})?.getAttribute("aria-label")`, 10_000, "a due count on tomorrow")
      expect(label.includes("E2E grant form"), `tomorrow's count says ${label}`)
      expect(label.startsWith(`${dues.length} due`), `the count says ${label}, the server has ${dues.length} due`)
      await tap(until, count, "tomorrow's due count")
      await click("E2E grant form")
      await has("E2E grant form", ".fr-block-card")
      await has("Due", ".fr-block-card")
      await c("done", { id })
      await server(async () => !(await q("calendar", { start: day(1), days: 1 })).dues.some((d) => d.item_id === id), "its marker gone")
      await open("/")
      await heads(until, 7)
      const after = await until(`(document.querySelector(${JSON.stringify(count)})?.getAttribute("aria-label") ?? "none") + " "`, 10_000)
      expect(!after.includes("E2E grant form"), `tomorrow still counts it: ${after}`)
    },
  },
  {
    name: "a break shows on its days, as the server's calendar marks them",
    async run({ open, has, until, q, c, day, expect }) {
      const first = day(2)
      const made = await c("vacation_add", { name: "E2E long weekend", start: first, end: day(3), mode: "off" })
      try {
        const marked = (await q("calendar", { start: day(1), days: 4 })).days.map((d) => d.vacation?.name ?? null)
        expect(JSON.stringify(marked) === JSON.stringify([null, "E2E long weekend", "E2E long weekend", null]), `the server marks ${marked}`)
        await open("/")
        const week = await heads(until, 7)
        if (week.includes(first)) await has("E2E long weekend", '[data-tour="calendar"]')
      } finally {
        await c("vacation_delete", { id: made.result.vacation.id })
      }
      expect(!(await q("calendar", { start: day(1), days: 4 })).days.some((d) => d.vacation), "the break is still on the calendar")
    },
  },
  {
    name: "a block's card names its tag, and a renamed tag is the new name there and in the tag list",
    async run({ open, has, until, q, c, day, planned, expect }) {
      const tag = (await c("area_add", { name: "E2E Zoology", color: "green" })).result
      try {
        const id = (await c("add", { title: "E2E owl pellets", duration_min: 60, area: "E2E Zoology", due: `${day(2)}T20:00` })).result.item.id
        await planned()
        const block = await server(async () => (await q("item", { id })).blocks.find((b) => b.state === null), "a block for it")
        await open("/")
        if (!(await until(`!!document.querySelector('[data-block-key="${block.key}"]')`, 5000).catch(() => false))) return console.log("      (its block isn't in this week's view: skipped)")
        await tap(until, `[data-block-key="${block.key}"]`, "its block")
        await has("E2E Zoology", ".fr-block-card")
        await c("area_edit", { id: tag.id, name: "E2E Zoology 2" })
        expect((await q("areas")).some((a) => a.id === tag.id && a.name === "E2E Zoology 2"), "the tag list doesn't have the new name")
        await open("/")
        await tap(until, `[data-block-key="${block.key}"]`, "its block again")
        await has("E2E Zoology 2", ".fr-block-card")
        await c("drop", { id })
      } finally {
        await c("area_edit", { id: tag.id, archived: true })
      }
    },
  },
  {
    // 22 Dec, the user: "the scrolling on the months, on the friday app is really bad": a long scroll moved the page 43
    // pixels, took the weekday names off the top and stopped in the same month.
    name: "the month scrolls on past its end: the title follows, the weekday names stay, the next month is filled in",
    async run({ open, press, until, evaluate, page, expect, wait, q }) {
      await page("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
      await open("/")
      await press("m")
      await until(MONTH, 10_000, "the month")
      await wait(600)
      const start = JSON.parse(await evaluate(MONTH))
      const wheel = async (by) => {
        for (let left = Math.abs(by); left > 0; left -= 120) (await page("Input.dispatchMouseEvent", { type: "mouseWheel", x: 800, y: 480, deltaX: 0, deltaY: Math.sign(by) * 120 }), await wait(16))
        await wait(500)
        return JSON.parse(await evaluate(MONTH))
      }
      const today = (await q("calendar", { start: "2026-01-01", days: "1" })).today
      expect(start.title === titleOf(today, 0), `opens on ${start.title}, today is ${today}`)
      expect(start.topDays.includes(`${today.slice(0, 7)}-01`), `the month's first week isn't at the top: ${start.topDays}`)
      // distances that end mid-month, however tall the weeks are (132px with nothing in them yet, more once filled in):
      // 960px each way ended on a month's edge, and a busy Mac's was the month beyond
      const down = await wheel(720)
      expect(down.title === titleOf(today, 1), `after scrolling down 720px the title says ${down.title}`)
      expect(down.names === start.names, `the weekday names moved from ${start.names} to ${down.names}`)
      expect(down.mini === down.title, `the small month says ${down.mini}, the calendar ${down.title}`)
      expect(down.dimmed.every((d) => !d.startsWith(monthOf(today, 1))) && down.dimmed.length > 0, `dimmed: ${down.dimmed.slice(0, 3)}`)
      expect(down.firsts.some((f) => /^[A-Z][a-z]{2} 1$/.test(f)), `the 1st doesn't say its month: ${down.firsts}`)
      await until(`${MONTH_FILLED}(${JSON.stringify(monthOf(today, 1))})`, 10_000, "the next month's events, without stepping to it")
      const up = await wheel(-1320)
      expect(up.title === titleOf(today, -1), `after scrolling back up 1,320px the title says ${up.title}`)
      // on and on: no end at a month's or a year's
      let far = up
      for (let i = 0; i < 4; i++) far = await wheel(1920)
      expect(far.top > up.top + 7000, `7,680px of scrolling moved the page ${far.top - up.top}px`)
    },
  },
  {
    name: "Next, Previous and Today glide the month there, land its first week at the top, and a turn of the wheel stops it",
    async run({ open, press, click, until, evaluate, page, expect, wait, q }) {
      await open("/")
      await press("m")
      await until(MONTH, 10_000, "the month")
      await wait(600)
      const today = (await q("calendar", { start: "2026-01-01", days: "1" })).today
      const from = JSON.parse(await evaluate(MONTH)).top
      await evaluate(`(() => { window.__tops = []; const b = ${BOX}; const f = () => { window.__tops.push(b.scrollTop); if (window.__tops.length < 40) requestAnimationFrame(f) }; requestAnimationFrame(f); return true })()`)
      await press("]")
      await wait(900)
      const next = JSON.parse(await evaluate(MONTH))
      const frames = await evaluate("window.__tops")
      expect(new Set(frames.map(Math.round)).size > 6, `it swapped the month in ${new Set(frames.map(Math.round)).size} steps instead of gliding`)
      expect(next.title === titleOf(today, 1) && next.topDays.includes(`${monthOf(today, 1)}-01`), `] shows ${next.title} with ${next.topDays} at the top`)
      await press("]")
      await press("]")
      await wait(900)
      const third = JSON.parse(await evaluate(MONTH))
      expect(third.title === titleOf(today, 3) && third.topDays.includes(`${monthOf(today, 3)}-01`), `two more, pressed fast: ${third.title}, ${third.topDays}`)
      await click("Today")
      await wait(900)
      const back = JSON.parse(await evaluate(MONTH))
      expect(back.title === titleOf(today, 0) && Math.abs(back.top - from) < 3, `Today shows ${back.title}, ${back.top - from}px from where it began`)
      // scrolled a little within the month, Today still brings its first week back to the top
      await page("Input.dispatchMouseEvent", { type: "mouseWheel", x: 800, y: 480, deltaX: 0, deltaY: 120 })
      await wait(400)
      await click("This month")
      await wait(900)
      expect(Math.abs(JSON.parse(await evaluate(MONTH)).top - from) < 3, "Today left the month scrolled")
      // a turn of the wheel on the way takes over: the page stays where your hand left it
      await press("]")
      await wait(80)
      await page("Input.dispatchMouseEvent", { type: "mouseWheel", x: 800, y: 480, deltaX: 0, deltaY: -40 })
      await wait(900)
      const held = JSON.parse(await evaluate(MONTH))
      expect(!held.topDays.includes(`${monthOf(today, 1)}-01`), `the glide went on to ${held.topDays[0]} over the wheel`)
    },
  },
]
