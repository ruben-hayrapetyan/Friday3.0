// A to-do's details as things stand now (23 Dec, the audit): its buttons go by what's being timed, its sessions are those
// still ahead, a break day has a list and no times, and one that can't be read says so and can be closed.
import { configure, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import type { Block, Item, Schemas } from "@/api/client"
import { addDays, fromMin, toMin } from "@/lib/time"
import { friday, openFriday, waitForSent } from "@/test/friday"
import { later, noAnswer, stub } from "@/test/stub"

configure({ asyncUtilTimeout: 8000 })

type Detail = Schemas["ItemDetail"]
const made: number[] = []
const undo: (() => unknown)[] = []
afterEach(async () => {
  for (const back of undo.splice(0).reverse()) await back()
  for (const id of made.splice(0)) await friday.c("drop", { id }).catch(() => {})
})
const clock = () => friday.q<{ today: string; now: string }>("calendar", { start: "2026-01-01", days: "1" })
async function add(title: string, over: object = {}) {
  const { today } = await clock()
  const item = (await friday.c<{ result: { item: Item } }>("add", { title, preset: "Assignment", due: `${addDays(today, 6)}T23:59`, duration_min: 120, ...over })).result.item
  made.push(item.id)
  return item
}
async function detailOf(id: number) {
  const f = await openFriday(`/todo?item=${id}`)
  const aside = (await screen.findByText("Planned sessions", {}, { timeout: 15_000 })).closest("aside") as HTMLElement
  return { ...f, aside }
}
/** What the item query says of `id` from now on, changed: what the sample never would say. */
async function said(id: number, change: Partial<Detail>) {
  const detail = { ...(await friday.q<Detail>("item", { id: String(id) })), ...change }
  undo.push(stub("item", (_, url) => (url.includes(`id=${id}`) ? detail : undefined)).restore)
}

describe("the timer's buttons in a to-do's details", () => {
  it("offer Start while the plan has it on now and nothing is timed", async () => {
    const item = await add("Essay on now")
    const { now } = await clock()
    const block = { key: `T${item.id}@${now}`, item_id: item.id, title: item.title, area: null, preset: "Assignment", start: fromMin(toMin(now) - 30), end: fromMin(toMin(now) + 60), fixed: false }
    const real = await friday.q<Schemas["NowOut"]>("now")
    undo.push(stub("now", () => ({ ...real, current: block, current_source: "block" })).restore)
    const { user, aside } = await detailOf(item.id)
    await user.click(await within(aside).findByRole("button", { name: "Start now" }))
    expect((await waitForSent("start")).body).toEqual({ id: item.id })
    undo.push(() => friday.c("stop", {}))
    // being timed, it's Pause
    await user.click(await within(aside).findByRole("button", { name: "Pause" }))
    expect((await waitForSent("stop")).body).toEqual({ id: item.id })
    expect(await within(aside).findByRole("button", { name: /^(Start now|Resume)$/ })).toBeTruthy()
  })

  it("offer Pause for one timed alongside another, which goes on", async () => {
    const [essay, lab] = [await add("Essay beside"), await add("Lab report beside")]
    await friday.c("start", { id: essay.id })
    await friday.c("start", { id: lab.id, alongside: true })
    undo.push(async () => (await friday.c("stop", { id: lab.id }), await friday.c("stop", { id: essay.id })))
    const { user, aside } = await detailOf(essay.id)
    const pause = await within(aside).findByRole("button", { name: "Pause" })
    expect(within(aside).queryByRole("button", { name: /^(Start now|Resume|Switch|Alongside)$/ })).toBeNull()
    await user.click(pause)
    expect((await waitForSent("stop")).body).toEqual({ id: essay.id })
    await waitFor(async () => {
      const status = await friday.q<{ timer: { item_id: number } | null; alongside: unknown[] }>("status")
      expect(status.timer?.item_id).toBe(lab.id)
      expect(status.alongside).toEqual([])
    })
  })
})

describe("its planned sessions", () => {
  const block = (item: Item, start: string, minutes: number, state: Block["state"] = null) =>
    ({ key: `T${item.id}@${start}`, item_id: item.id, title: item.title, start, end: fromMin(toMin(start) + minutes), fixed: false, state }) as unknown as Block

  it("are those still ahead: one that's over isn't Planned, counted, or what See on plan shows", async () => {
    const item = await add("Two sittings")
    const { now, today } = await clock()
    const over = block(item, fromMin(toMin(now) - 180), 60)
    const ahead = block(item, `${addDays(today, 1)}T08:30`, 60)
    const why = stub("why", () => ({ sentence: "Because.", block_key: ahead.key }))
    undo.push(why.restore)
    await said(item.id, { blocks: [over, ahead] })
    const { aside } = await detailOf(item.id)
    const line = await within(aside).findByRole("button", { name: /8:30am–9:30am/ })
    expect(line.textContent).toContain("Planned · Friday decides")
    expect(within(aside).getAllByText("Planned · Friday decides")).toHaveLength(1)
    expect(within(aside).getByText("Planned sessions").nextElementSibling?.textContent).toBe("1")
    await waitFor(() => expect(why.asked.length).toBeGreaterThan(0))
    for (const a of why.asked) expect(decodeURIComponent(a.url)).toContain(ahead.key)
  })

  it("with only a missed one behind, say it was missed, and why nothing is planned", async () => {
    const item = await add("Missed it")
    const { now } = await clock()
    await said(item.id, { blocks: [block(item, fromMin(toMin(now) - 180), 60, "missed")], note: "No room before its due" })
    const { aside } = await detailOf(item.id)
    expect(await within(aside).findByText("Nothing planned: no room before its due.")).toBeTruthy()
    expect(within(aside).getByText("Missed")).toBeTruthy()
    expect(within(aside).queryByText(/Friday decides/)).toBeNull()
    expect(within(aside).queryByRole("button", { name: "See on plan" })).toBeNull()
  })

  it("on a break day are on that day's list, with no times, as its row says", async () => {
    const item = await add("On a break")
    const { today } = await clock()
    const day = addDays(today, 3)
    await friday.c("vacation_add", { name: "Trip", start: day, end: day, mode: "light" })
    undo.push(async () => {
      for (const v of (await friday.q<{ vacations: { id: number; name: string }[] }>("vacations")).vacations) if (v.name === "Trip") await friday.c("vacation_delete", { id: v.id })
    })
    await said(item.id, { blocks: [block(item, `${day}T10:00`, 60)] })
    const { aside } = await detailOf(item.id)
    expect(await within(aside).findByText("Sun's list")).toBeTruthy() // Thursday Nov 12 and three days
    expect(within(aside).queryByText(/10am/)).toBeNull()
  })
})

describe("a to-do's details that can't be shown", () => {
  it("of one that's gone say so, with Close", async () => {
    const { user } = await openFriday("/todo?item=999999")
    expect(await screen.findByText(/isn't there any more/)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Close" }))
    await waitFor(() => expect(window.location.hash).toBe("#/todo"))
    expect(screen.queryByText(/isn't there any more/)).toBeNull()
  })
  it("say they're being read, then that Friday didn't answer", async () => {
    const item = await add("Not read")
    const answer = later<void>()
    undo.push(stub("item", () => answer.promise.then(noAnswer)).restore)
    await openFriday(`/todo?item=${item.id}`)
    const aside = (await screen.findByText("Reading…")).closest("aside") as HTMLElement
    expect(within(aside).getByRole("button", { name: "Close" })).toBeTruthy()
    answer.give()
    await waitFor(() => expect(within(aside).queryByText("Reading…")).toBeNull())
    expect(within(aside).getByRole("alert").textContent).toMatch(/\w/)
  })
})

describe("the due's picker in the details", () => {
  it("closes with Escape from its empty box, and the details stay", async () => {
    const item = await add("Escape the due")
    const { user, aside } = await detailOf(item.id)
    await user.click(within(aside).getByRole("button", { name: /11:59pm/ }))
    await user.click(within(aside).getByRole("textbox", { name: "Due" }))
    await user.keyboard("{Escape}")
    await waitFor(() => expect(within(aside).queryByRole("textbox", { name: "Due" })).toBeNull())
    expect(screen.getByText("Planned sessions")).toBeTruthy()
  })
})
