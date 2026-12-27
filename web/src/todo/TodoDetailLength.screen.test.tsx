// A to-do's length in its details (24 Dec, change 7): Friday's range, why, and what's left, all saying the same. While
// it was timed, the number stood still beside a mark and words that moved.
import { cleanup, configure, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import type { Item, Schemas } from "@/api/client"
import { dur } from "@/lib/format"
import { addDays, fromMin, toMin } from "@/lib/time"
import { friday, openFriday } from "@/test/friday"
import { stub } from "@/test/stub"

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
  const item = (await friday.c<{ result: { item: Item } }>("add", { title, preset: "Assignment", due: `${addDays(today, 6)}T23:59`, ...over })).result.item
  made.push(item.id)
  return item
}
const kept = async (id: number) => (await friday.q<Detail>("item", { id: String(id) })).item
async function opened(id: number) {
  await openFriday(`/todo?item=${id}`)
  return (await screen.findByText("Planned sessions", {}, { timeout: 15_000 })).closest("aside") as HTMLElement
}
/** The number, the words under it, where the mark is, and what's left under the bar. */
const seen = (aside: HTMLElement) => {
  const words = aside.querySelector("[data-length-by]")
  return {
    number: within(aside).getByRole("button", { name: /^More/ }).previousElementSibling?.textContent,
    words: words?.textContent ?? "",
    mark: (words?.querySelector("[data-track] b") as HTMLElement | null)?.style.left,
    left: aside.querySelector("[data-left]")?.textContent,
  }
}

describe("how long it takes, in its details", () => {
  it("Friday's: the range as a track, and why", async () => {
    const item = await add("Linear algebra problem set 4: problems 1-8")
    const [low, high] = (await kept(item.id)).length_range as [number, number]
    const { number, words, mark, left } = seen(await opened(item.id))
    expect(number).toBe(dur(item.duration_min as number))
    expect(words).toContain(`${dur(low)} to ${dur(high)}, most likely ${number}: 8 problems`)
    expect(parseFloat(mark ?? "")).toBeGreaterThan(0)
    expect(left).toBeUndefined() // nothing done yet: the whole of it
  })

  it("yours: that it's yours, and what Friday would say", async () => {
    const item = await add("Linear algebra problem set 5: problems 1-8", { duration_min: 240 })
    const { number, words, mark } = seen(await opened(item.id))
    expect(number).toBe("4h")
    expect(words).toMatch(/^Your length\. Friday would say .+ to .+, most likely .+\.$/)
    expect(mark).toBeTruthy()
  })

  it("half done: what's left as the server has it, once", async () => {
    const item = await add("Linear algebra problem set 6: problems 1-8")
    await friday.c("progress", { id: item.id, share: 0.5 })
    const now = await kept(item.id)
    const aside = await opened(item.id)
    expect(seen(aside).left).toBe(`You’re halfway: about ${dur(now.remaining_min as number)} left.`)
    expect(within(aside).getByText("Done so far: half")).toBeTruthy()
    // 25 Dec, looked at in a browser: with time on it they were three narrow columns, "Log / time" and "Start / over"
    const line = within(aside).getByText("Done so far: half").parentElement as HTMLElement
    expect(line.style.flexWrap).toBe("wrap") // a second line, never words broken in two
    for (const said of ["Log time", "Start over"]) {
      const piece = within(line).getByRole("button", { name: said }).parentElement as HTMLElement
      expect([piece.parentElement, piece.style.whiteSpace]).toEqual([line, "nowrap"])
    }
    expect(seen(aside).number).toBe(dur(now.duration_min as number))
  })

  it("while it's timed, the number, the mark, the words and what's left move together", async () => {
    const item = await add("Linear algebra problem set 7: problems 1-8")
    const at = seen(await opened(item.id))
    await friday.c("start", { id: item.id }) // timed for real, so the server says what will be left as it goes on
    undo.push(() => friday.c("stop", { id: item.id }))
    const real = await friday.q<Schemas["StatusOut"]>("status")
    const after = (await kept(item.id)).left_after as number[]
    const ran = (item.duration_min as number) + 60 // an hour past the guess
    const { now } = await clock()
    undo.push(stub("status", () => ({ ...real, timer: { item_id: item.id, title: item.title, started: fromMin(toMin(now) - ran), minutes: ran, elapsed_s: ran * 60 } })).restore)
    cleanup() // the page from before it was timed
    const aside = await opened(item.id)
    const left = Math.floor(after[Math.min(ran / 15, after.length - 1)] / 15 + 0.5) * 15
    expect(left).toBeGreaterThanOrEqual(15)
    const whole = dur(ran + left)
    await waitFor(() => expect(seen(aside).number).toBe(whole)) // once it has read what's being timed
    const later = seen(aside)
    expect(later.words).toContain(`most likely ${whole}:`)
    expect(later.left).toMatch(new RegExp(`^About ${dur(left)} left`))
    expect(parseFloat(later.mark ?? "")).toBeGreaterThan(parseFloat(at.mark ?? ""))
  })
})
