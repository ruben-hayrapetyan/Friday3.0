// ⌘Z takes back the last thing you saw change, and says what it did (23 Dec, the audit). A change shows before Friday has
// answered it, but ⌘Z knew only the answered ones: pressed in between, it undid the change before. An undo the server
// never got was forgotten, and one refused in a group stopped the rest without a word of what had been undone.
import { QueryClient } from "@tanstack/react-query"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Toast } from "@/components/Toasts"
import { asOne, clearLanes, lanesOf, runCommand, undoAll, undoLast } from "./useCommand"

afterEach(() => (vi.unstubAllGlobals(), clearLanes()))

type Sent = { name: string; body: Record<string, unknown>; answer: (status?: number, body?: unknown) => void; lose: () => void }

/** A server whose answers come when the test says: each command as it was sent, with its id counting up from `from`. */
function server(from: number) {
  const sent: Sent[] = []
  let id = from
  vi.stubGlobal(
    "fetch",
    vi.fn(
      (url: string, init: RequestInit) =>
        new Promise<Response>((done, fail) => {
          const name = String(url).split("/api/c/")[1]
          const mine = name === "undo" ? null : ++id
          sent.push({
            name,
            body: JSON.parse(String(init.body)),
            answer: (status = 200, body = { command_id: mine, result: {} }) => done(new Response(JSON.stringify(body), { status })),
            lose: () => fail(new TypeError("Failed to fetch")),
          })
        }),
    ),
  )
  const next = async (n: number) => (await vi.waitFor(() => expect(sent.length).toBeGreaterThanOrEqual(n)), sent[n - 1])
  return { sent, next }
}

function page() {
  const client = new QueryClient()
  client.setQueryData(["items"], [{ id: 1, title: "Essay", status: "todo" }, { id: 2, title: "Reading", status: "todo" }])
  const toasts: Toast[] = []
  return { client, toasts, toast: (t: Toast) => void toasts.push(t) }
}
const undone = (sent: Sent[]) => sent.filter((s) => s.name === "undo").map((s) => s.body.command_id)
const pause = () => new Promise((r) => setTimeout(r, 30))

describe("⌘Z pressed before Friday has answered the change on screen", () => {
  it("undoes that change, not the one before it", async () => {
    const { client, toast } = page()
    const s = server(100)
    const first = runCommand(client, toast, "done", { id: 1 })
    ;(await s.next(1)).answer()
    await first
    void runCommand(client, toast, "done", { id: 2 })
    const second = await s.next(2)
    void undoLast(client, toast)
    await pause()
    expect(undone(s.sent)).toEqual([]) // nothing to undo until it's saved
    second.answer()
    ;(await s.next(3)).answer()
    expect(undone(s.sent)).toEqual([102])
  })

  it("pressed twice, undoes it and the one before", async () => {
    const { client, toast } = page()
    const s = server(110)
    const first = runCommand(client, toast, "done", { id: 1 })
    ;(await s.next(1)).answer()
    await first
    void runCommand(client, toast, "done", { id: 2 })
    const second = await s.next(2)
    void undoLast(client, toast)
    void undoLast(client, toast)
    second.answer()
    await vi.waitFor(() => expect(undone(s.sent).sort()).toEqual([111, 112]))
  })

  // 24 Dec, the audit: twenty to-dos being marked done, one after another, and another ticked meanwhile and answered at
  // once: ⌘Z took back all twenty and left the tick, the last thing done
  it("a slower, older change still on its way isn't the last thing you did; pressed again, it is", async () => {
    const { client, toast } = page()
    const s = server(114)
    const slow = runCommand(client, toast, "done", { id: 1 })
    const older = await s.next(1)
    const quick = runCommand(client, toast, "done", { id: 2 })
    ;(await s.next(2)).answer()
    await quick
    void undoLast(client, toast)
    ;(await s.next(3)).answer()
    await pause()
    expect(undone(s.sent)).toEqual([116]) // the tick, answered already
    void undoLast(client, toast)
    await pause()
    expect(undone(s.sent)).toEqual([116]) // the older one waits for its answer
    older.answer()
    await slow
    ;(await s.next(4)).answer()
    expect(undone(s.sent)).toEqual([116, 115])
  })

  it("undoes nothing older when that change was refused: it said why, and is off the screen", async () => {
    const { client, toasts, toast } = page()
    const s = server(120)
    const first = runCommand(client, toast, "done", { id: 1 })
    ;(await s.next(1)).answer()
    await first
    void runCommand(client, toast, "done", { id: 2 })
    const second = await s.next(2)
    void undoLast(client, toast)
    second.answer(422, { message: "Not that one" })
    await vi.waitFor(() => expect(toasts.at(-1)?.message).toBe("Not that one"))
    await pause()
    expect(undone(s.sent)).toEqual([])
    void undoLast(client, toast) // pressed again: the one before, now the last thing changed
    await vi.waitFor(() => expect(undone(s.sent)).toEqual([121]))
  })

  it("doesn't wait for one that shows nothing yet", async () => {
    const { client, toast } = page()
    const s = server(130)
    const first = runCommand(client, toast, "done", { id: 1 })
    ;(await s.next(1)).answer()
    await first
    void runCommand(client, toast, "rule_add", { text: "no work after 9pm" }) // Friday still reads it
    await s.next(2)
    void undoLast(client, toast)
    await vi.waitFor(() => expect(undone(s.sent)).toEqual([131]))
  })

  it("undoes the newest of two answered the other way round", async () => {
    const { client, toast } = page()
    const s = server(140)
    const first = runCommand(client, toast, "done", { id: 1 })
    const second = runCommand(client, toast, "done", { id: 2 })
    ;(await s.next(2)).answer()
    await second
    s.sent[0].answer()
    await first
    void undoLast(client, toast)
    await vi.waitFor(() => expect(undone(s.sent)).toEqual([142]))
  })

  it("in the middle of several made as one, takes them all back once they're sent", async () => {
    const { client, toast } = page()
    const s = server(150)
    const both = asOne(async () => {
      const ids: number[] = []
      for (const id of [1, 2]) {
        const out = await runCommand(client, toast, "done", { id }, { part: true })
        if (out?.command_id != null) ids.push(out.command_id)
      }
      return ids
    })
    ;(await s.next(1)).answer()
    const second = await s.next(2)
    void undoLast(client, toast)
    await pause()
    expect(undone(s.sent)).toEqual([])
    second.answer()
    ;(await s.next(3)).answer()
    ;(await s.next(4)).answer()
    expect(await both).toEqual([151, 152])
    expect(undone(s.sent)).toEqual([152, 151])
  })
})

describe("an undo that doesn't go through", () => {
  it("the server never got is there for the next ⌘Z, and for Try again", async () => {
    const { client, toasts, toast } = page()
    const s = server(200)
    const change = runCommand(client, toast, "done", { id: 1 })
    ;(await s.next(1)).answer()
    await change
    void undoLast(client, toast)
    ;(await s.next(2)).lose()
    await vi.waitFor(() => expect(toasts.at(-1)).toMatchObject({ tone: "error", action: { label: "Try again" } }))
    void undoLast(client, toast) // the server is back
    ;(await s.next(3)).answer()
    await vi.waitFor(() => expect(toasts.at(-1)?.message).toBe("Undone"))
    expect(undone(s.sent)).toEqual([201, 201])
    void undoLast(client, toast)
    expect(toasts.at(-1)?.message).toBe("Nothing to undo")
  })

  it("nor does it come before a newer change", async () => {
    const { client, toasts, toast } = page()
    const s = server(210)
    const change = runCommand(client, toast, "done", { id: 1 })
    ;(await s.next(1)).answer()
    await change
    void undoLast(client, toast)
    const lost = await s.next(2)
    const newer = runCommand(client, toast, "done", { id: 2 })
    ;(await s.next(3)).answer()
    await newer
    lost.lose()
    await vi.waitFor(() => expect(toasts.at(-1)?.tone).toBe("error"))
    void undoLast(client, toast)
    await vi.waitFor(() => expect(undone(s.sent)).toEqual([211, 212]))
  })

  it("refused, says why and isn't tried again", async () => {
    const { client, toasts, toast } = page()
    const s = server(220)
    const change = runCommand(client, toast, "done", { id: 1 })
    ;(await s.next(1)).answer()
    await change
    void undoLast(client, toast)
    ;(await s.next(2)).answer(409, { message: "That can't be undone any more" })
    await vi.waitFor(() => expect(toasts.at(-1)).toEqual({ message: "That can't be undone any more", tone: "error" }))
    void undoLast(client, toast)
    expect(toasts.at(-1)?.message).toBe("Nothing to undo")
  })

  it("for one of several, undoes the others and says how many", async () => {
    const { client, toasts, toast } = page()
    const s = server(230)
    void undoAll(client, toast, [231, 232, 233])
    ;(await s.next(1)).answer()
    ;(await s.next(2)).answer(409, { message: "Gym has changed since" })
    ;(await s.next(3)).answer()
    await vi.waitFor(() => expect(toasts).toEqual([{ message: "Undid 2 of 3. Gym has changed since", tone: "error" }]))
    expect(undone(s.sent)).toEqual([233, 232, 231])
    void undoLast(client, toast)
    expect(toasts.at(-1)?.message).toBe("Nothing to undo")
  })

  it("for the rest of several, the server gone halfway, keeps only those for ⌘Z", async () => {
    const { client, toasts, toast } = page()
    const s = server(240)
    void undoAll(client, toast, [241, 242, 243])
    ;(await s.next(1)).answer()
    ;(await s.next(2)).lose()
    await vi.waitFor(() => expect(toasts.at(-1)?.message).toMatch(/^Undid 1 of 3\. /))
    void undoLast(client, toast)
    ;(await s.next(3)).answer()
    ;(await s.next(4)).answer()
    await vi.waitFor(() => expect(toasts.at(-1)?.message).toBe("Undone"))
    expect(undone(s.sent)).toEqual([243, 242, 242, 241])
  })
})

describe("two quick changes to one thing known by another name than its id", () => {
  // the 16 Nov fault (hours set to 5h then 4h, saved as 5h) was still there for these: both were sent at once
  it.each([
    ["rule_set", { name: "R1", enabled: false }, { name: "R1", enabled: true }],
    ["vacation_tick", { date: "2026-12-26", item_id: 4, ticked: true }, { date: "2026-12-26", item_id: 4, ticked: false }],
    ["pace", { name: "sprint" }, { name: "easy" }],
    ["event_optional", { title: "Gym", mode: "optional" }, { title: "Gym", mode: "kept" }],
    // 24 Dec, the audit: a calendar's switch (its id is text), a pace's sliders, how the week felt, which rule wins, and a
    // meal or nap begun and ended had no lane of their own either
    ["calendar_set", { id: "work@example.com", on: false }, { id: "work@example.com", on: true }],
    ["pace_save", { name: "sprint", capacity: 0.9 }, { name: "sprint", capacity: 0.8 }],
    ["week_note", { week: "2026-11-09", feel: "good" }, { week: "2026-11-09", feel: "heavy" }],
    ["rule_win", { winner: "R1", loser: "R2" }, { winner: "R2", loser: "R1" }],
    ["add", { text: "essay due fri" }, { text: "lab report due fri" }], // to-dos are in the order you typed them (27 Dec)
  ] as const)("%s: the second waits for the first's answer", async (name, one, two) => {
    const { client, toast } = page()
    const s = server(300)
    const first = runCommand(client, toast, name, one as never)
    const second = runCommand(client, toast, name, two as never)
    await s.next(1)
    await pause()
    expect(s.sent.map((x) => x.body)).toEqual([one])
    s.sent[0].answer()
    ;(await s.next(2)).answer()
    expect(s.sent.map((x) => x.body)).toEqual([one, two])
    await Promise.all([first, second])
  })

  it("Start, then Space at once: the stop waits for the start, which it would have found nothing to stop before", async () => {
    const { client, toast } = page()
    const s = server(310)
    void runCommand(client, toast, "start", { id: 1 })
    void runCommand(client, toast, "stop", {})
    await s.next(1)
    await pause()
    expect(s.sent.map((x) => x.name)).toEqual(["start"])
    s.sent[0].answer()
    ;(await s.next(2)).answer()
    expect(s.sent.map((x) => x.name)).toEqual(["start", "stop"])
  })

  it.each([
    ["meal_start", "meal_end"],
    ["nap_start", "nap_end"],
    ["pace_save", "pace_delete"],
  ] as const)("%s, then %s at once: in that order", async (one, two) => {
    const { client, toast } = page()
    const s = server(320)
    void runCommand(client, toast, one, { name: "sprint" } as never)
    void runCommand(client, toast, two, { name: "sprint" } as never)
    await s.next(1)
    await pause()
    expect(s.sent.map((x) => x.name)).toEqual([one])
    s.sent[0].answer()
    ;(await s.next(2)).answer()
    expect(s.sent.map((x) => x.name)).toEqual([one, two])
  })

  it("two calendars', or two paces', changes go at once", () => {
    expect(lanesOf("calendar_set", { id: "a", on: true })).not.toEqual(lanesOf("calendar_set", { id: "b", on: true }))
    expect(lanesOf("pace_save", { name: "a" })).not.toEqual(lanesOf("pace_save", { name: "b" }))
    expect(lanesOf("rule_win", { winner: "R1", loser: "R2" }).sort()).toEqual(["rule R1", "rule R2"]) // and after a change to either
  })

  it("a start still waits for an earlier change to its task, and Done for the start", () => {
    expect(lanesOf("start", { id: 4 }).sort()).toEqual(["id 4", "timer"])
    expect(lanesOf("done", { id: 4 })).toEqual(["id 4"])
    expect(lanesOf("stop", {})).toEqual(["timer"])
    expect(lanesOf("started_at", { at: "2026-10-19T10:00" })).toEqual(["timer"])
    expect(lanesOf("rule_set", { name: "R1" })).not.toEqual(lanesOf("rule_set", { name: "R2" }))
    expect(lanesOf("add", { title: "New" })).toEqual(["add"])
    expect(lanesOf("sync", {})).toEqual([]) // nothing of yours it changes: no waiting
  })
})
