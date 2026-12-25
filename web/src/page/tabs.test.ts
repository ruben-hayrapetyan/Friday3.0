// One Friday for every tab (change 1): the first tab runs it, the others ask it, and the next one takes over when that
// tab closes. Each tab here is its worker's part, over a made-up channel and turn; the Friday counts what it's asked.
import { describe, expect, it, vi } from "vitest"
import type { FromFriday, ToFriday } from "./messages"
import { oneForAll, type Between, type Told } from "./tabs"

const settled = () => new Promise<void>((done) => setTimeout(done, 5))
const asks = (id: number, url = "/api/q/items"): ToFriday => ({ id, method: "GET", url, headers: {}, body: null })

/** A browser: its channel between tabs, and whose turn it is to run Friday. */
function browser() {
  const open = new Set<Between>()
  const turns: (() => void)[] = []
  let taken = false
  function tab(friday: (asked: ToFriday) => string | Promise<string> = () => "[]", starts: Promise<void> = Promise.resolve(), built = 1) {
    const heard: FromFriday[] = []
    let tell: (told: Told) => void = () => undefined
    let going = false
    const channel: Between = {
      onmessage: null,
      postMessage: (data) => open.forEach((other) => other !== channel && open.has(channel) && queueMicrotask(() => open.has(other) && other.onmessage?.({ data: structuredClone(data) }))),
    }
    open.add(channel)
    const turn = () =>
      new Promise<void>((mine) => {
        const go = () => ((taken = going = true), mine())
        if (taken) turns.push(go)
        else go()
      })
    const ask = oneForAll({
      built,
      page: (said) => heard.push(said),
      others: channel,
      turn,
      start: async (telling) => {
        tell = telling
        await starts
        return (asked) => {
          const said = friday(asked)
          const answer = (body: string) => ({ id: asked.id, status: 200, body })
          return typeof said === "string" ? answer(said) : said.then(answer)
        }
      },
    })
    const close = () => {
      open.delete(channel)
      if (going) (taken = false), turns.shift()?.()
    }
    return { heard, ask, close, tell: (told: Told) => tell(told) }
  }
  return tab
}

describe("several tabs of Friday", () => {
  it("has the first run it, and the second ask the first", async () => {
    const tab = browser()
    const run = vi.fn(() => '"yours"')
    const first = tab(run)
    const second = tab(() => "a second Friday over the same week")
    second.ask(asks(1))
    first.ask(asks(1, "/api/q/plan"))
    await settled()
    expect(first.heard).toEqual([{ ready: true }, { id: 1, status: 200, body: '"yours"' }])
    expect(second.heard).toEqual([{ ready: true }, { id: 1, status: 200, body: '"yours"' }])
    expect(run).toHaveBeenCalledTimes(2)
  })

  it("tells every tab what changed, whichever changed it", async () => {
    const tab = browser()
    const [first, second] = [tab(), tab()]
    await settled()
    first.tell({ event: "items.changed", data: "{}" })
    await settled()
    for (const t of [first, second]) expect(t.heard).toContainEqual({ event: "items.changed", data: "{}" })
  })

  it("answers a tab opened long after, and one that asked before Friday was ready", async () => {
    const tab = browser()
    let ready = () => {}
    const first = tab(undefined, new Promise((done) => (ready = done)))
    const second = tab()
    first.ask(asks(1))
    second.ask(asks(1))
    await settled()
    expect([first.heard, second.heard]).toEqual([[], []])
    ready()
    await settled()
    const third = tab()
    await settled()
    third.ask(asks(9))
    await settled()
    expect([first.heard, second.heard, third.heard].map((h) => h.length)).toEqual([2, 2, 2])
    expect(third.heard[1]).toMatchObject({ id: 9, status: 200 })
  })

  it("goes on when the tab that ran it closes: the next takes over, and what wasn't answered is asked again", async () => {
    const tab = browser()
    const first = tab()
    const taking = vi.fn(() => '"the second\'s"')
    const [second, third] = [tab(taking), tab()]
    await settled()
    first.close()
    third.ask(asks(5)) // to nobody, for a moment
    second.ask(asks(6))
    await settled()
    expect(second.heard).toContainEqual({ id: 6, status: 200, body: '"the second\'s"' })
    expect(third.heard).toContainEqual({ id: 5, status: 200, body: '"the second\'s"' })
    expect(taking).toHaveBeenCalledTimes(2)
    expect(second.heard.filter((said) => "ready" in said), "opened again, so what it missed is read again").toHaveLength(2)
  })

  it("gives way to a newer version's tab: every older one is told, and none of them answers it", async () => {
    // an older Friday would answer a newer page in shapes it doesn't know, and must not open a week the newer one changed
    const tab = browser()
    const older = vi.fn(() => '"the older\'s"')
    const [first, second] = [tab(older), tab(older)]
    await settled()
    const third = tab(() => '"the newer\'s"', undefined, 2)
    third.ask(asks(3))
    await settled()
    for (const t of [first, second]) expect(t.heard).toEqual([{ ready: true }, { newer: true }])
    expect(third.heard, "waits for its turn").toEqual([])
    first.close() // what their pages do: they open again, as the newer version
    await settled()
    expect(third.heard, "the next older one, its turn come before its page has gone").toEqual([])
    second.close()
    await settled()
    expect(third.heard).toEqual([{ ready: true }, { id: 3, status: 200, body: '"the newer\'s"' }])
    expect(older).not.toHaveBeenCalled()
  })

  it("is told of a newer version while its own Friday is still starting", async () => {
    const tab = browser()
    const first = tab(undefined, new Promise(() => undefined))
    tab(undefined, undefined, 2)
    await settled()
    expect(first.heard).toEqual([{ newer: true }])
  })

  it("leaves a newer version's tabs alone, and is answered by them", async () => {
    // opened with no internet, from files kept here before: opening it again would only bring the same ones
    const tab = browser()
    const newer = tab(() => '"the newer\'s"', undefined, 2)
    await settled()
    const older = tab()
    older.ask(asks(4))
    await settled()
    expect(newer.heard).toEqual([{ ready: true }])
    expect(older.heard).toEqual([{ ready: true }, { id: 4, status: 200, body: '"the newer\'s"' }])
  })

  it("says so in every tab when Friday can't start, and in one opened after", async () => {
    const tab = browser()
    const first = tab(undefined, Promise.reject(new Error("no room to keep your week")))
    const second = tab()
    second.ask(asks(1))
    await settled()
    const third = tab()
    await settled()
    for (const t of [first, second, third]) expect(t.heard).toEqual([{ failed: "no room to keep your week" }])
    const other = browser()(undefined, Promise.reject({ name: "ErrnoError", errno: 44 }))
    await settled()
    expect(other.heard).toEqual([{ failed: '{"name":"ErrnoError","errno":44}' }])
  })

  it("passes on what takes a plan first once it's there, to the tab that asked, and answers the rest meanwhile", async () => {
    const tab = browser()
    const made: (() => void)[] = []
    const friday = ({ url }: ToFriday) => (url.endsWith("whatif") ? new Promise<string>((said) => made.push(() => said("tried"))) : "at once")
    const first = tab(friday)
    const second = tab(friday)
    await settled()
    first.ask(asks(1, "/api/q/whatif"))
    second.ask(asks(2, "/api/q/whatif"))
    first.ask(asks(3))
    second.ask(asks(4))
    await settled()
    const answers = (of: typeof first) => of.heard.filter((said) => "id" in said).map((said) => [said.id, said.body])
    expect([answers(first), answers(second)]).toEqual([[[3, "at once"]], [[4, "at once"]]])
    made.forEach((done) => done())
    await settled()
    expect([answers(first), answers(second)]).toEqual([[[3, "at once"], [1, "tried"]], [[4, "at once"], [2, "tried"]]])
  })

  it("asks the next tab when the one making a plan for it closes", async () => {
    const tab = browser()
    const first = tab(() => new Promise<string>(() => undefined))
    const second = tab(() => "from the second")
    await settled()
    second.ask(asks(1, "/api/q/whatif"))
    await settled()
    first.close()
    await settled()
    expect(second.heard).toContainEqual({ id: 1, status: 200, body: "from the second" })
  })
})
