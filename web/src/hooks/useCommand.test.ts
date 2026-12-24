import { QueryClient, QueryObserver } from "@tanstack/react-query"
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import type { Toast } from "@/components/Toasts"
import { pending } from "@/plan/pending"
import { mealsKey, sleepKey } from "./queries"
import { whatIf } from "@/whatif/store"
import { clearLanes, inTurn, laneOf, runCommand, runTogether, type Together, undoAll, undoLast, undoTogether } from "./useCommand"

const items = [{ id: 1, title: "PS5" }, { id: 2, title: "laundry" }] as Item[]
const withoutItem = (client: QueryClient, input: { id: number }) =>
  client.setQueryData<Item[]>(["items"], (all) => all?.filter((i) => i.id !== input.id))

function answer(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })))
}

function setup() {
  const client = new QueryClient()
  client.setQueryData(["items"], items)
  const toasts: Toast[] = []
  return { client, toasts, toast: (t: Toast) => toasts.push(t) }
}

afterEach(() => (vi.unstubAllGlobals(), clearLanes()))

describe("a command", () => {
  it("shows its change at once and offers undo; its quick placement comes with the plan, not as ghosts", async () => {
    const { client, toasts, toast } = setup()
    const ghost = { key: "T1@2026-10-19T10:00", item_id: 1, title: "PS5", start: "2026-10-19T10:00", end: "2026-10-19T11:00" }
    answer(200, { command_id: 7, result: { item: {} }, provisional: [ghost] })
    const running = runCommand(client, toast, "done", { id: 2 }, { optimistic: withoutItem })
    await vi.waitFor(() => expect(client.getQueryData<Item[]>(["items"])?.map((i) => i.id)).toEqual([1]))
    await running
    expect(client.getQueryData(["ghosts"])).toBeUndefined()
    expect(toasts.map((t) => [t.message, t.action?.label])).toEqual([["Marked done", "Undo"]])
  })

  it("rolls back and shows the server's message when it fails", async () => {
    const { client, toasts, toast } = setup()
    answer(422, { field: "id", message: "That item (T2) isn't there any more" })
    await runCommand(client, toast, "done", { id: 2 }, { optimistic: withoutItem })
    expect(client.getQueryData(["items"])).toEqual(items)
    expect(toasts).toEqual([{ message: "That item (T2) isn't there any more", tone: "error" }])
  })

  it("that fails with nothing shown for it leaves what was read meanwhile, not the list from before it", async () => {
    // the audit, 12 Nov: a failed pin put back the to-dos as they were when it was sent, over a refresh that came
    // while it waited, and with the stream live nothing read them again. (Pin shows at once since 18 Dec; a rule said
    // in words is one that still shows nothing until Friday has read it.)
    const { client, toasts, toast } = setup()
    let refuse = (_: Response) => {}
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((answer) => (refuse = answer))))
    const running = runCommand(client, toast, "rule_add", { text: "no work after 9pm" })
    const fresh = [...items, { id: 3, title: "added on the phone" }] as Item[]
    client.setQueryData(["items"], fresh) // a refresh lands while the pin waits
    refuse(new Response(JSON.stringify({ message: "That time is in the past" }), { status: 422 }))
    await running
    expect(client.getQueryData(["items"])).toEqual(fresh)
    expect(toasts).toEqual([{ message: "That time is in the past", tone: "error" }])
  })

  it.each([[200, { command_id: 19, result: { message: "ok" } }], [422, { field: "id", message: "Not that one" }]] as const)(
    "a list being read when it's sent is read again once Friday answers (%s), not left unread",
    async (status, body) => {
      // 18 Dec: a change shown at once stops reads under way of what it may change (they'd bring back the list from
      // before it); one stopped was never read again, so a page whose first read it was stayed empty (the Calendars
      // page, while a setting changed)
      const { client, toast } = setup()
      let reads = 0
      const queryFn = () => (++reads === 1 ? new Promise<never>(() => {}) : Promise.resolve([{ id: 1, name: "School" }]))
      const unsubscribe = new QueryObserver(client, { queryKey: ["areas"], queryFn }).subscribe(() => {})
      await vi.waitFor(() => expect(reads).toBe(1))
      answer(status, body)
      await runCommand(client, toast, "pace_delete", { name: "sprint" })
      await vi.waitFor(() => expect(client.getQueryData(["areas"])).toEqual([{ id: 1, name: "School" }]))
      unsubscribe()
    },
  )

  it("undoes several commands newest first, as one action", async () => {
    const { client, toasts, toast } = setup()
    const fetch = vi.fn(async (_url: string, _init: RequestInit) => new Response(JSON.stringify({ command_id: null, result: {} })))
    vi.stubGlobal("fetch", fetch)
    await undoAll(client, toast, [3, 4, 5])
    const undone = fetch.mock.calls.map(([, init]) => JSON.parse(String(init.body)).command_id)
    expect(undone).toEqual([5, 4, 3])
    expect(toasts.map((t) => t.message)).toEqual(["Undone"])
  })
})

describe("a change shown at once on the calendar (Skip, Unpin)", () => {
  // 18 Dec: an instant change laid over the plan (plan/pending.ts) is the command's own: it goes when the command is
  // refused, and stays only until the plan that has it comes; made outside the command's, a refused skip kept its
  // time off the calendar for two minutes
  const plan = { generation: 4, blocks: [{ key: "T2@2026-10-19T10:00", item_id: 2, pinned: "preferred" }], fixed: [] }
  const shown = () => pending.apply(plan as never) as unknown as typeof plan
  afterEach(() => pending.clear())

  it.each([["skip"], ["unpin"]] as const)("%s refused: the calendar as it was, at once", async (name) => {
    const { client, toast } = setup()
    answer(422, { field: "id", message: "Not that one" })
    await runCommand(client, toast, name, { id: 2 })
    expect(shown()).toEqual(plan)
  })

  it.each([["skip"], ["unpin"]] as const)("%s answered: kept until a plan has it, then let go", async (name) => {
    const { client, toast } = setup()
    answer(200, { command_id: 9, result: { message: "ok" }, generation: 5 })
    await runCommand(client, toast, name, { id: 2 })
    expect(shown()).not.toEqual(plan)
    expect(pending.apply({ ...plan, generation: 5 } as never)).toEqual({ ...plan, generation: 5 })
  })
})

describe("several commands as one change (Ask Claude's, a triage option's)", () => {
  // the audit, 31 Oct: Claude's changes applied, then ⌘Z undid the pin made before them
  const server = (fail?: string) => {
    let id = 20
    const fetch = vi.fn(async (url: string, init: RequestInit) => {
      const name = String(url).split("/api/c/")[1]
      if (!name) return new Response("{}") // a question, not a command
      if (name === fail) return new Response(JSON.stringify({ field: "id", message: "That item (T9) isn't there any more" }), { status: 422 })
      return new Response(JSON.stringify({ command_id: name === "undo" ? null : ++id, result: { undone: JSON.parse(String(init.body)).command_id } }))
    })
    vi.stubGlobal("fetch", fetch)
    return fetch
  }
  const sent = (fetch: ReturnType<typeof server>) => fetch.mock.calls.filter(([url]) => String(url).includes("/api/c/")).map(([url, init]) => [String(url).split("/api/c/")[1], JSON.parse(String(init.body)).command_id ?? null])

  it("run in order, and ⌘Z takes them all back, newest first", async () => {
    const { client, toast } = setup()
    const fetch = server()
    expect(await runTogether(client, toast, [{ command: "edit", input: { id: 1 } }, { command: "pin", input: { id: 2 } }])).toEqual({ ids: [21, 22], staged: [] })
    undoLast(client, toast)
    await vi.waitFor(() => expect(sent(fetch).slice(2)).toEqual([["undo", 22], ["undo", 21]]))
  })

  it("one that fails takes back those before it, and says why", async () => {
    const { client, toasts, toast } = setup()
    const fetch = server("pin")
    expect(await runTogether(client, toast, [{ command: "edit", input: { id: 1 } }, { command: "pin", input: { id: 9 } }])).toBeNull()
    expect(sent(fetch)).toEqual([["edit", null], ["pin", null], ["undo", 21]])
    expect(toasts[0]).toEqual({ message: "That item (T9) isn't there any more", tone: "error" })
  })

  it("undone from the toast, ⌘Z doesn't try them again", async () => {
    const { client, toasts, toast } = setup()
    server()
    const { ids } = (await runTogether(client, toast, [{ command: "edit", input: { id: 1 } }])) as Together
    await undoAll(client, toast, ids)
    undoLast(client, toast)
    expect(toasts.at(-1)?.message).toBe("Nothing to undo")
  })

  // 23 Dec, the audit: an undo refused looked like one that worked to what offered it
  it("undone says whether it was", async () => {
    const { client, toasts, toast } = setup()
    server()
    const done = (await runTogether(client, toast, [{ command: "edit", input: { id: 1 } }])) as Together
    expect(await undoTogether(client, toast, done)).toBe(true)
    server("undo")
    expect(await undoTogether(client, toast, done)).toBe(false)
    expect(toasts.at(-1)?.tone).toBe("error")
  })

  // 23 Dec, the audit: in What if, "Applied 0 changes", and an Undo that said "Undone" and took nothing back
  describe("in What if", () => {
    const start = () => (whatIf.start(), whatIf.here(true))
    const tried = () => whatIf.get().changes.map((c) => c.command)
    afterEach(() => (whatIf.stop(), whatIf.here(false)))

    it("what's tried is told from what's made, and undone from both", async () => {
      const { client, toasts, toast } = setup()
      const fetch = server()
      start()
      whatIf.stage("drop", { id: 4 })
      const done = (await runTogether(client, toast, [{ command: "edit", input: { id: 1 } }, { command: "done", input: { id: 2 } }, { command: "pin", input: { id: 3 } }])) as Together
      expect([done.ids, done.staged.length, tried()]).toEqual([[21], 2, ["drop", "edit", "pin"]])
      whatIf.stage("skip", { id: 5 }) // one tried since stays too
      expect(await undoTogether(client, toast, done)).toBe(true)
      expect(tried()).toEqual(["drop", "skip"])
      expect(sent(fetch).filter(([name]) => name === "undo")).toEqual([["undo", 21]])
      expect(toasts.at(-1)?.message).toBe("Undone")
    })

    it("only tried: taken out of What if, and nothing sent; once more, there's nothing to undo", async () => {
      const { client, toasts, toast } = setup()
      const fetch = server()
      start()
      const done = (await runTogether(client, toast, [{ command: "edit", input: { id: 1 } }])) as Together
      expect(await undoTogether(client, toast, done)).toBe(true)
      expect([tried(), toasts.at(-1)?.message]).toEqual([[], "Taken out of What if"])
      expect(await undoTogether(client, toast, done)).toBe(false)
      expect(toasts.at(-1)?.message).toBe("Nothing to undo")
      expect(sent(fetch)).toEqual([])
    })

    it("a step that fails takes back what was tried before it", async () => {
      const { client, toast } = setup()
      server("done")
      start()
      whatIf.stage("drop", { id: 4 })
      expect(await runTogether(client, toast, [{ command: "edit", input: { id: 1 } }, { command: "done", input: { id: 2 } }])).toBeNull()
      expect(tried()).toEqual(["drop"])
    })
  })
})

describe("a nap", () => {
  it("shows in the Now bar the moment you tap, with no other sleep tap, and goes when you're up", async () => {
    const { client, toast } = setup()
    client.setQueryData(sleepKey(), { on: true, next: "done", napping: null })
    answer(200, { command_id: 9, result: { message: "Napping since 2:10pm" } })
    await runCommand(client, toast, "nap_start", {})
    const sleep = client.getQueryData<{ next: string | null; napping: { start: string } | null }>(sleepKey())
    expect(sleep?.next).toBeNull()
    expect(sleep?.napping?.start).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/)
    answer(200, { command_id: 10, result: { message: "Nap: 25 min" } })
    await runCommand(client, toast, "nap_end", {})
    expect(client.getQueryData<{ napping: unknown }>(sleepKey())?.napping).toBeNull()
  })
})

describe("the calendar card's other changes, at once (18 Dec)", () => {
  // the audit for "every action instant": a sitting put right or removed, time you took given back, an event's category,
  // a repeat deleted or ended from one of its times, each waited for the plan to be read again
  const at = (h: string) => `2026-10-19T${h}`
  type F = { id: number; title: string; series_id?: number; start: string; end: string; category?: string | null; category_by?: string | null; event_kind?: string }
  const lecture = (id: number, day: string): F => ({ id, title: "Lecture", series_id: 9, start: `${day}T10:00`, end: `${day}T11:00`, category: null, category_by: null })
  const plan = {
    generation: 4,
    blocks: [{ key: "T5@2026-10-21T13:00", item_id: 5, start: "2026-10-21T13:00", end: "2026-10-21T14:00" }],
    sessions: [{ key: `S4@${at("09:00")}`, item_id: 4, start: at("09:00"), end: at("10:00") }],
    fixed: [lecture(20, "2026-10-19"), lecture(21, "2026-10-21"), lecture(22, "2026-10-23"), { id: 30, title: "Your time", event_kind: "shove", start: at("15:00"), end: at("16:00") }, { id: 31, title: "Lab", start: at("13:00"), end: at("14:00") }] as F[],
  }
  type P = typeof plan
  const run = async (name: string, input: object, ok = true) => {
    pending.clear() // each change on the plan as it was
    const { client, toast } = setup()
    answer(ok ? 200 : 422, ok ? { command_id: 12, result: { message: "ok", description: "Every week" }, generation: 5 } : { field: "id", message: "Not that one" })
    await runCommand(client, toast, name as never, input as never)
    return pending.apply(plan as never) as unknown as P
  }
  afterEach(() => pending.clear())

  it("a sitting's times put right, or removed", async () => {
    const moved = await run("sitting_edit", { id: 4, start: at("09:00"), end: at("10:00"), new_start: at("09:15"), new_end: at("10:30") })
    expect(moved.sessions).toEqual([{ key: `S4@${at("09:15")}`, item_id: 4, start: at("09:15"), end: at("10:30") }])
    expect((await run("sitting_delete", { id: 4, start: at("09:00"), end: at("10:00") })).sessions).toEqual([])
  })

  it("time you took given back", async () => {
    expect((await run("unshove", { id: 30 })).fixed.map((f) => f.id)).toEqual([20, 21, 22, 31])
  })

  it("an event's category, for every event with its title", async () => {
    const chosen = await run("event_category", { id: 21, category: "Class" })
    expect(chosen.fixed.filter((f) => f.title === "Lecture").map((f) => [f.category, f.category_by])).toEqual([["Class", "you"], ["Class", "you"], ["Class", "you"]])
    expect(chosen.fixed.find((f) => f.id === 31)).toEqual(plan.fixed[4])
  })

  it("a repeat deleted from one of its times, or ended at one, the ones before kept", async () => {
    expect((await run("series_delete", { id: 9, from_id: 21 })).fixed.map((f) => f.id)).toEqual([20, 30, 31])
    expect((await run("series_delete", { id: 9 })).fixed.map((f) => f.id)).toEqual([30, 31])
    expect((await run("series_end", { id: 9, last_id: 21 })).fixed.map((f) => f.id)).toEqual([20, 21, 30, 31])
    expect((await run("series_end", { id: 9, last: "2026-10-19" })).fixed.map((f) => f.id)).toEqual([20, 30, 31])
  })

  it.each([["sitting_delete", { id: 4, start: at("09:00"), end: at("10:00") }], ["unshove", { id: 30 }], ["series_delete", { id: 9 }]])("%s refused: as it was", async (name, input) => {
    expect(await run(name, input, false)).toEqual(plan)
  })
})

describe("the Inbox's lists, when Friday refuses what was taken off them at once (24 Dec, the audit)", () => {
  // OK on archived work, a learned change answered, a comparison or a rule clash answered: each left the Inbox at once,
  // and, refused, was gone until something else had the page read the list again
  const inbox = { archived: [{ id: 5, title: "Quiz prep", why: "due passed" }], suggestions: [] }
  const learning = { suggested: { version: 7 } }
  const questions = { comparisons: [{ id: 3 }] }
  const clashes = [{ rule: "R1", other: "R2" }]
  const taken = (client: QueryClient) => void client.setQueryData(["inbox"], { ...inbox, archived: [] })
  it.each([
    ["archived_ok", { id: 5 }, ["inbox"], inbox, taken],
    ["archived_restore", { id: 5 }, ["inbox"], inbox, taken],
    ["learn_reject", { version: 7 }, ["learning"], learning, undefined],
    ["compare_answer", { id: 3, answer: "a" }, ["questions"], questions, undefined],
    ["rule_win", { winner: "R1", loser: "R2" }, ["rule_clashes"], clashes, undefined],
  ] as const)("%s: it's back at once", async (name, input, key, data, optimistic) => {
    const { client, toasts, toast } = setup()
    client.setQueryData(key, data)
    answer(500, { message: "Friday is busy" })
    await runCommand(client, toast, name, input as never, { optimistic })
    expect(client.getQueryData(key)).toEqual(data)
    expect(toasts.at(-1)?.tone).toBe("error")
  })

  it("a read of the Inbox under way can't bring back what you just dealt with", async () => {
    const { client, toast } = setup()
    let late = (_: unknown) => {}
    client.setQueryData(["inbox"], inbox)
    const unsubscribe = new QueryObserver(client, { queryKey: ["inbox"], queryFn: () => new Promise((done) => (late = done)) }).subscribe(() => {})
    await vi.waitFor(() => expect(client.isFetching()).toBe(1))
    let done = (_: Response) => {}
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((answer) => (done = answer))))
    const running = runCommand(client, toast, "archived_ok", { id: 5 }, { optimistic: taken })
    await vi.waitFor(() => expect(client.getQueryData<typeof inbox>(["inbox"])?.archived).toEqual([]))
    late(inbox) // read before the OK was saved
    await new Promise((r) => setTimeout(r, 20))
    expect(client.getQueryData<typeof inbox>(["inbox"])?.archived).toEqual([])
    done(new Response(JSON.stringify({ command_id: 9, result: {} }), { status: 200 }))
    await running
    unsubscribe()
  })
})

describe("Settings lists changed, at once (18 Dec)", () => {
  // the audit for "every action instant": a tag added or renamed, a calendar switched, a pace saved or deleted, a rule
  // switched off, a kind added or deleted, each waited for the list to be read again
  const areas = [{ id: 1, name: "School", color: "#3b82f6", archived: false }]
  const google = [{ id: "g1", name: "Classes", primary: false, on: true, kind: "auto", trusted: false, last_sync: null, error: null }]
  const mac = [{ id: "m1", name: "Home", primary: false, on: false, kind: "auto", trusted: false, last_sync: null, error: null }]
  const paces = { default: "steady", paces: { steady: { capacity: 0.7, rest: 0.2 }, sprint: { capacity: 0.9, rest: 0.1 } }, now_label: "steady", now_dials: {}, period_end: null }
  const rules = [{ name: "R1", sentence: "No work after 9pm", strength: "Prefer", enabled: true }]
  const settings = { presets: { Assignment: { a: 1 }, Reading: { b: 2 } }, kind_order: ["Reading", "Assignment"] }
  const run = async (name: string, input: object, ok = true) => {
    const { client, toast } = setup()
    client.setQueryData(["areas"], areas)
    client.setQueryData(["google_calendars"], google)
    client.setQueryData(["mac_calendars"], mac)
    client.setQueryData(["paces"], paces)
    client.setQueryData(["rules"], rules)
    client.setQueryData(["settings"], settings)
    answer(ok ? 200 : 422, ok ? { command_id: 13, result: { message: "ok" } } : { field: "name", message: "Not that" })
    await runCommand(client, toast, name as never, input as never)
    const read = <T,>(key: string) => client.getQueryData<T>([key]) as T
    return { areas: read<typeof areas>("areas"), google: read<typeof google>("google_calendars"), mac: read<typeof mac>("mac_calendars"), paces: read<typeof paces>("paces"), rules: read<typeof rules>("rules"), settings: read<typeof settings>("settings") }
  }

  it("a tag added, renamed or put away", async () => {
    expect((await run("area_add", { name: "Work", color: "#ef4444" })).areas.map((a) => [a.name, a.color, a.archived])).toEqual([["School", "#3b82f6", false], ["Work", "#ef4444", false]])
    expect((await run("area_edit", { id: 1, name: "Uni" })).areas[0]).toEqual({ ...areas[0], name: "Uni" })
    expect((await run("area_edit", { id: 1, archived: true })).areas[0].archived).toBe(true)
  })

  it("a calendar switched on, given a kind, trusted: Google's or the Mac's", async () => {
    expect((await run("calendar_set", { id: "g1", on: false, kind: "Class" })).google[0]).toMatchObject({ on: false, kind: "Class", trusted: false })
    const macs = await run("calendar_set", { id: "m1", mac: true, on: true, trusted: true })
    expect([macs.mac[0].on, macs.mac[0].trusted, macs.google]).toEqual([true, true, google])
  })

  it("a pace saved or deleted", async () => {
    expect((await run("pace_save", { name: "sprint", capacity: 0.95 })).paces.paces.sprint).toEqual({ capacity: 0.95, rest: 0.1 })
    expect((await run("pace_save", { name: "exam week", capacity: 0.8, rest: 0.1 })).paces.paces["exam week" as "steady"]).toEqual({ capacity: 0.8, rest: 0.1 })
    expect(Object.keys((await run("pace_delete", { name: "sprint" })).paces.paces)).toEqual(["steady"])
  })

  it("a rule switched off or made stronger", async () => {
    expect((await run("rule_set", { name: "R1", enabled: false })).rules[0]).toEqual({ ...rules[0], enabled: false })
    expect((await run("rule_set", { name: "R1", strength: "Always" })).rules[0].strength).toBe("Always")
  })

  it("a kind added as a copy of one, or deleted", async () => {
    expect((await run("kind_add", { name: "Lab", like: "Assignment" })).settings.presets).toEqual({ ...settings.presets, Lab: { a: 1 } })
    const gone = (await run("kind_remove", { name: "Reading", move_to: "Assignment" })).settings
    expect([Object.keys(gone.presets), gone.kind_order]).toEqual([["Assignment"], ["Assignment"]])
  })

  it.each([["area_add", { name: "Work" }], ["calendar_set", { id: "g1", on: false }], ["pace_delete", { name: "sprint" }], ["rule_set", { name: "R1", enabled: false }], ["kind_remove", { name: "Reading", move_to: "Assignment" }]])(
    "%s refused: as it was",
    async (name, input) => {
      const after = await run(name, input, false)
      expect(after).toEqual({ areas, google, mac, paces, rules, settings })
    },
  )
})

describe("a break added or deleted, at once (18 Dec)", () => {
  // the audit for "every action instant": the calendar showed a new break, and lost a deleted one, only once read again
  type Away = { id: number; name: string; mode: string; day_n: number; days: number; work_min: number; keep_sleep: boolean; things: number }
  const day = (date: string, vacation: Away | null = null) => ({ date, cap_hours: 6, pace: null, bedtime: "23:00", core: "23:30", wake: "07:00", vacation })
  const trip: Away = { id: 4, name: "Trip", mode: "off", day_n: 1, days: 1, work_min: 0, keep_sleep: false, things: 0 }
  const calendar = { today: "2026-10-19", days: [day("2026-10-19"), day("2026-10-20"), day("2026-10-21"), day("2026-10-22", trip)] }
  const vacations = { vacations: [{ id: 4, name: "Trip", start: "2026-10-22", end: "2026-10-22", days: 1, mode: "off", work_min: 0 }] }
  const settings = { breaks: { work_min: 90, keep_sleep: true } }
  const run = async (name: string, input: object, ok = true) => {
    const { client, toast } = setup()
    client.setQueryData(["calendar", "2026-10-19", 7], calendar)
    client.setQueryData(["vacations"], vacations)
    client.setQueryData(["settings"], settings)
    answer(ok ? 200 : 422, ok ? { command_id: 14, result: { message: "ok" } } : { field: "start", message: "Not then" })
    await runCommand(client, toast, name as never, input as never)
    return { calendar: client.getQueryData<typeof calendar>(["calendar", "2026-10-19", 7]), vacations: client.getQueryData<typeof vacations>(["vacations"]) }
  }

  it("added: its days on the calendar, Light with your usual work, and in the breaks list", async () => {
    const added = await run("vacation_add", { start: "2026-10-20", end: "2026-10-21", mode: "light" })
    expect(added.calendar?.days.map((d) => d.vacation && [d.vacation.name, d.vacation.mode, d.vacation.day_n, d.vacation.days, d.vacation.work_min, d.vacation.keep_sleep])).toEqual([
      null, ["Break", "light", 1, 2, 90, true], ["Break", "light", 2, 2, 90, true], trip && ["Trip", "off", 1, 1, 0, false],
    ])
    expect(added.vacations?.vacations.map((v) => [v.name, v.start, v.end, v.days])).toEqual([["Trip", "2026-10-22", "2026-10-22", 1], ["Break", "2026-10-20", "2026-10-21", 2]])
    const named = await run("vacation_add", { name: "Fall break", start: "2026-10-19", end: "2026-10-19", mode: "off", work_min: 30 })
    expect(named.calendar?.days[0].vacation).toMatchObject({ name: "Fall break", mode: "off", work_min: 30 })
  })

  it("deleted: off the calendar and the list", async () => {
    const gone = await run("vacation_delete", { id: 4 })
    expect([gone.calendar?.days[3].vacation, gone.vacations?.vacations]).toEqual([null, []])
  })

  it.each([["vacation_add", { start: "2026-10-20", end: "2026-10-21", mode: "light" }], ["vacation_delete", { id: 4 }]])("%s refused: as it was", async (name, input) => {
    expect(await run(name, input, false)).toEqual({ calendar, vacations })
  })
})

describe("a repeat stopped, started again, spaced or retagged, at once (18 Dec)", () => {
  // the audit for "every action instant": Settings → Repeating's switches and the calendar waited to be read again
  beforeAll(() => vi.useFakeTimers({ now: new Date(2026, 9, 19, 9, 0), toFake: ["Date"] })) // Monday 19 October, 9am, here
  afterAll(() => vi.useRealTimers())
  const row = { id: 9, title: "Gym", area: "Health", fixed: true, pattern: "Every Mon, Wed", next: "2026-10-19T17:00", source: "you", active: true, min_gap_days: null, next_id: 21, rule: "", ends: null, left: null }
  const gym = (id: number, day: string) => ({ id, title: "Gym", area: "Health", notes: null, series_id: 9, start: `${day}T17:00`, end: `${day}T18:00` })
  const plan = { generation: 4, blocks: [], sessions: [], fixed: [gym(20, "2026-10-12"), gym(21, "2026-10-19"), gym(22, "2026-10-21"), { id: 31, title: "Lab", area: null, notes: null, series_id: null, start: "2026-10-19T13:00", end: "2026-10-19T14:00" }] }
  type P = typeof plan
  const run = async (name: string, input: object, ok = true) => {
    pending.clear()
    const { client, toast } = setup()
    client.setQueryData(["series_list"], [row])
    answer(ok ? 200 : 422, ok ? { command_id: 15, result: { message: "ok", description: "Every Mon", rule: "", id: 9, occurrences: 2 }, generation: 5 } : { field: "id", message: "Not that one" })
    await runCommand(client, toast, name as never, input as never)
    return { rows: client.getQueryData<(typeof row)[]>(["series_list"]), plan: pending.apply(plan as never) as unknown as P }
  }
  afterEach(() => pending.clear())

  it("stopped: switched off, with no next time, and its times from today off the calendar", async () => {
    const stopped = await run("series_stop", { id: 9 })
    expect(stopped.rows?.[0]).toMatchObject({ active: false, next: null, next_id: null })
    expect(stopped.plan.fixed.map((f) => f.id)).toEqual([20, 31])
  })

  it("started again: switched on (its times come back as Friday plans them)", async () => {
    const { client, toast } = setup()
    client.setQueryData(["series_list"], [{ ...row, active: false }])
    answer(200, { command_id: 16, result: { id: 9, rule: "", description: "Every Mon", occurrences: 2 } })
    await runCommand(client, toast, "series_resume", { id: 9 })
    expect(client.getQueryData<(typeof row)[]>(["series_list"])?.[0].active).toBe(true)
  })

  it("spaced: at least so many days apart, or not", async () => {
    expect((await run("series_spacing", { id: 9, days: 2 })).rows?.[0].min_gap_days).toBe(2)
    expect((await run("series_spacing", { id: 9, days: null })).rows?.[0].min_gap_days).toBeNull()
  })

  it("its tag or title changed from a day on: the list, and its times from then", async () => {
    const retagged = await run("series_edit", { id: 9, area: "Fitness", from_date: "2026-10-19" })
    expect(retagged.rows?.[0].area).toBe("Fitness")
    expect(retagged.plan.fixed.map((f) => [f.id, f.area])).toEqual([[20, "Health"], [21, "Fitness"], [22, "Fitness"], [31, null]])
    const renamed = await run("series_edit", { id: 9, title: "Climbing" })
    expect([renamed.rows?.[0].title, renamed.plan.fixed.map((f) => f.title)]).toEqual(["Climbing", ["Climbing", "Climbing", "Climbing", "Lab"]])
  })

  it.each([["series_stop", { id: 9 }], ["series_spacing", { id: 9, days: 2 }], ["series_edit", { id: 9, title: "Climbing" }]])("%s refused: as it was", async (name, input) => {
    expect(await run(name, input, false)).toEqual({ rows: [row], plan })
  })
})

describe("an event made optional, a pace from today, work logged, categories merged, at once (18 Dec)", () => {
  // the audit for "every action instant": each waited for what it changes to be read again
  beforeAll(() => vi.useFakeTimers({ now: new Date(2026, 9, 19, 9, 0), toFake: ["Date"] })) // Monday 19 October, 9am
  afterAll(() => vi.useRealTimers())
  const plan = { generation: 4, blocks: [], sessions: [], fixed: [{ id: 20, title: "Seminar", category: "Class", start: "2026-10-19T13:00", end: "2026-10-19T14:00" }, { id: 21, title: "Gym", category: "Sport", start: "2026-10-19T17:00", end: "2026-10-19T18:00" }] }
  const essay = { id: 1, title: "Essay", done_min: 30, remaining_min: 90, duration_min: 120 }
  const paces = { default: "steady", paces: { steady: { capacity: 0.7, rest: 0.2 }, sprint: { capacity: 0.9, rest: 0.1 } }, now_label: "steady", now_dials: { capacity: 0.7, rest: 0.2 }, period_end: null }
  const settings = { categories: { categories: [{ name: "Class" }, { name: "Lecture" }, { name: "Sport" }] } }
  const run = async (name: string, input: object, ok = true) => {
    pending.clear()
    const { client, toast } = setup()
    client.setQueryData(["event_mode", "Gym"], { mode: "kept", rule: null, covered_by: [] })
    client.setQueryData(["items"], [essay])
    client.setQueryData(["item", 1], { item: essay })
    client.setQueryData(["paces"], paces)
    client.setQueryData(["settings"], settings)
    answer(ok ? 200 : 422, ok ? { command_id: 17, result: { message: "ok", label: "x", dials: {}, start_date: "2026-10-19", end_date: null }, generation: 5 } : { field: "name", message: "Not that" })
    await runCommand(client, toast, name as never, input as never)
    return {
      mode: client.getQueryData<{ mode: string }>(["event_mode", "Gym"]),
      items: client.getQueryData<(typeof essay)[]>(["items"]),
      item: client.getQueryData<{ item: typeof essay }>(["item", 1]),
      paces: client.getQueryData<typeof paces>(["paces"]),
      settings: client.getQueryData<typeof settings>(["settings"]),
      plan: pending.apply(plan as never) as unknown as typeof plan & { sessions: { key: string; item_id: number; start: string; end: string }[] },
    }
  }
  afterEach(() => pending.clear())

  it("an event made optional, or kept: its pane says so", async () => {
    expect((await run("event_optional", { title: "Gym", mode: "optional" })).mode?.mode).toBe("optional")
  })

  it("a pace from today: the one in effect now, by name, or Custom dials (core/pace.py pace_label)", async () => {
    expect((await run("pace", { name: "sprint" })).paces).toMatchObject({ now_label: "sprint", now_dials: { capacity: 0.9, rest: 0.1 } })
    expect((await run("pace", { capacity: 0.8 })).paces).toMatchObject({ now_label: "Custom", now_dials: { capacity: 0.8, rest: 0.2 } })
    expect((await run("pace", { capacity: 0.9, rest: 0.1 })).paces?.now_label).toBe("sprint")
    expect((await run("pace", { name: "sprint", start: "2026-10-26" })).paces).toEqual(paces) // next week's: not now
  })

  it("work logged on a to-do: counted on it, and on the calendar where you did it", async () => {
    const logged = await run("log", { id: 1, start: "2026-10-19T07:00", end: "2026-10-19T07:45" })
    expect([logged.items?.[0].done_min, logged.items?.[0].remaining_min, logged.item?.item.done_min]).toEqual([75, 45, 75])
    expect(logged.plan.sessions).toEqual([expect.objectContaining({ key: "S1@2026-10-19T07:00", item_id: 1, title: "Essay", start: "2026-10-19T07:00", end: "2026-10-19T07:45" })])
  })

  it("a category merged into another: gone from the list, its events in the other", async () => {
    const merged = await run("category_merge", { name: "Class", into: "Lecture" })
    expect(merged.settings?.categories.categories.map((c) => c.name)).toEqual(["Lecture", "Sport"])
    expect(merged.plan.fixed.map((f) => f.category)).toEqual(["Lecture", "Sport"])
  })

  it.each([["event_optional", { title: "Gym", mode: "optional" }], ["pace", { name: "sprint" }], ["log", { id: 1, start: "2026-10-19T07:00", end: "2026-10-19T07:45" }], ["category_merge", { name: "Class", into: "Lecture" }]])(
    "%s refused: as it was",
    async (name, input) => {
      const after = await run(name, input, false)
      expect([after.mode?.mode, after.items, after.paces, after.settings, after.plan]).toEqual(["kept", [essay], paces, settings, plan])
    },
  )
})

describe("Delete and Pin, from wherever they're sent, at once (18 Dec)", () => {
  // found classifying every command: Delete waited from a block's card, a to-do's detail, a project's step and the
  // Inbox; Pin here and the selection's pin waited too. Both are instant wherever they come from.
  const block = (item: number, start: string, end: string) => ({ key: `T${item}@${start}`, item_id: item, title: `T${item}`, start, end, pinned: null as string | null })
  const plan = { generation: 4, sessions: [], blocks: [block(2, "2026-10-20T09:00", "2026-10-20T10:00"), block(5, "2026-10-20T13:00", "2026-10-20T14:00"), block(5, "2026-10-21T13:00", "2026-10-21T14:00")], fixed: [{ id: 7, title: "Dentist", start: "2026-10-20T15:00", end: "2026-10-20T16:00" }] }
  const project = { item: { id: 10, title: "Thesis" }, children: [{ id: 2, title: "Outline", parent_id: 10 }, { id: 3, title: "Draft", parent_id: 10 }] }
  const status = { timer: { item_id: 2, title: "T2", started: "2026-10-20T09:00" }, alongside: [{ item_id: 5, title: "T5", started: "2026-10-20T09:10" }] }
  const run = async (name: string, input: object, ok = true) => {
    pending.clear()
    const { client, toast } = setup()
    client.setQueryData(["projects"], [project])
    client.setQueryData(["status"], status)
    client.setQueryData(["now"], { current: { item_id: 2, title: "T2" } })
    answer(ok ? 200 : 422, ok ? { command_id: 18, result: { message: "ok", item: {} }, generation: 5 } : { field: "id", message: "Not that one" })
    await runCommand(client, toast, name as never, input as never)
    return {
      items: client.getQueryData<Item[]>(["items"]),
      projects: client.getQueryData<(typeof project)[]>(["projects"]),
      status: client.getQueryData<typeof status>(["status"]),
      now: client.getQueryData<{ current: { item_id: number } | null }>(["now"]),
      plan: pending.apply(plan as never) as unknown as typeof plan,
    }
  }
  afterEach(() => pending.clear())

  it("deleted: off the lists, its project's steps, the calendar and the Now bar; its timer stops", async () => {
    const gone = await run("drop", { id: 2 })
    expect(gone.items?.map((i) => i.id)).toEqual([1])
    expect(gone.projects?.[0].children.map((c) => c.id)).toEqual([3])
    expect(gone.plan.blocks.map((b) => b.item_id)).toEqual([5, 5])
    // what still goes on is what's on now (24 Dec, the audit: the bar said "Free until 4pm" beside its timer)
    expect([gone.status?.timer?.item_id, gone.status?.alongside, gone.now?.current?.item_id]).toEqual([5, [], 5])
    expect((await run("drop", { id: 7 })).plan.fixed).toEqual([])
  })

  it("pinned: the block it names moves there and holds; one at that time already, held there", async () => {
    const moved = await run("pin", { id: 5, start: "2026-10-21T16:00", end: "2026-10-21T17:00", kind: "preferred", from_start: "2026-10-21T13:00", from_end: "2026-10-21T14:00" })
    expect(moved.plan.blocks.map((b) => [b.key, b.pinned])).toEqual([["T2@2026-10-20T09:00", null], ["T5@2026-10-20T13:00", null], ["T5@2026-10-21T16:00", "preferred"]])
    const here = await run("pin", { id: 5, start: "2026-10-20T13:00", end: "2026-10-20T14:00", kind: "locked" })
    expect(here.plan.blocks.map((b) => b.pinned)).toEqual([null, "locked", null])
  })

  it.each([["drop", { id: 2 }], ["pin", { id: 5, start: "2026-10-21T16:00", end: "2026-10-21T17:00", kind: "preferred", from_start: "2026-10-21T13:00" }]])("%s refused: as it was", async (name, input) => {
    const after = await run(name, input, false)
    expect([after.items, after.projects, after.status, after.plan]).toEqual([items, [project], status, plan])
  })
})

describe("a meal, nap or sleep time put right on Meals & sleep", () => {
  // 18 Dec, the audit for "every action instant": each waited for Friday to read the period again
  const lunch = { id: 3, kind: "lunch", date: "2026-10-19", start: "2026-10-19T12:00", end: "2026-10-19T12:30", minutes: 30, skipped: false, nth: 1 }
  const meals = { on: true, days: [{ date: "2026-10-19", meals: [lunch] }] }
  const night = { date: "2026-10-18", bed: "2026-10-18T23:00", up: "2026-10-19T07:00", bed_id: 7, up_id: 8, slept_min: 480, planned_min: 480 }
  const nap = { id: 5, date: "2026-10-19", start: "2026-10-19T14:00", end: "2026-10-19T14:20", minutes: 20 }
  const sleep = { on: true, nights: [night], naps: [nap] }
  type M = typeof meals
  type S = typeof sleep
  const run = async (name: string, input: object, ok = true) => {
    const { client, toast } = setup()
    client.setQueryData(mealsKey(), meals)
    client.setQueryData(mealsKey(4), meals)
    client.setQueryData(sleepKey(), sleep)
    answer(ok ? 200 : 422, ok ? { command_id: 11, result: { message: "Saved" } } : { field: "id", message: "Not that one" })
    await runCommand(client, toast, name as never, input as never)
    return { m: client.getQueryData<M>(mealsKey()), m4: client.getQueryData<M>(mealsKey(4)), s: client.getQueryData<S>(sleepKey()) }
  }

  it("a meal's times changed, removed or logged after the fact, in every period", async () => {
    const edited = await run("meal_edit", { id: 3, end: "2026-10-19T12:45" })
    expect(edited.m?.days[0].meals[0]).toMatchObject({ end: "2026-10-19T12:45", minutes: 45 })
    expect(edited.m4?.days[0].meals[0]).toMatchObject({ end: "2026-10-19T12:45", minutes: 45 })
    expect((await run("meal_remove", { id: 3 })).m?.days[0].meals).toEqual([])
    const logged = (await run("meal_log", { kind: "snack", start: "2026-10-19T16:00", end: "2026-10-19T16:10" })).m
    expect(logged?.days[0].meals.map((x) => [x.kind, x.minutes])).toEqual([["lunch", 30], ["snack", 10]])
    const yesterday = (await run("meal_log", { kind: "dinner", start: "2026-10-18T19:00", end: "2026-10-18T19:40" })).m
    expect(yesterday?.days.map((d) => [d.date, d.meals.map((x) => x.kind)])).toEqual([["2026-10-19", ["lunch"]], ["2026-10-18", ["dinner"]]])
  })

  it("a nap's times changed, removed or logged after the fact", async () => {
    expect((await run("nap_edit", { id: 5, start: "2026-10-19T13:50" })).s?.naps[0]).toMatchObject({ start: "2026-10-19T13:50", minutes: 30 })
    expect((await run("nap_remove", { id: 5 })).s?.naps).toEqual([])
    const logged = (await run("nap_log", { start: "2026-10-19T16:00", end: "2026-10-19T16:15" })).s?.naps
    expect(logged?.map((x) => [x.start, x.minutes])).toEqual([["2026-10-19T16:00", 15], ["2026-10-19T14:00", 20]])
  })

  it("a sleep tap moved or removed, and the night's sleep with it", async () => {
    expect((await run("sleep_mark_edit", { id: 8, at: "2026-10-19T07:30" })).s?.nights[0]).toMatchObject({ up: "2026-10-19T07:30", slept_min: 510 })
    expect((await run("sleep_mark_remove", { id: 7 })).s?.nights[0]).toMatchObject({ bed: null, bed_id: null, slept_min: null })
  })

  it.each([["meal_edit", { id: 3, end: "2026-10-19T12:45" }], ["nap_remove", { id: 5 }], ["sleep_mark_edit", { id: 8, at: "2026-10-19T07:30" }]])(
    "%s refused: as it was",
    async (name, input) => {
      const after = await run(name, input, false)
      expect([after.m, after.s]).toEqual([meals, sleep])
    },
  )
})

describe("a setting changed", () => {
  // the audit, 12 Nov: no setting showed before Friday answered, and two quick clicks each wrote the whole list back
  // from the settings as they were before either
  it("shows at once, the whole setting or only what it names for a setting saved in part, and goes back when refused", async () => {
    const { client, toast } = setup()
    const was = { calendar_look: { toolbar: ["Work"], show_past_plan: true }, pace: { default: "Normal", by_day: {} } }
    client.setQueryData(["settings"], was)
    let refuse = (_: Response) => {}
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((answer) => (refuse = answer))))
    const look = runCommand(client, toast, "settings_set", { key: "calendar_look", value: { toolbar: [], show_past_plan: false } })
    await vi.waitFor(() => expect(client.getQueryData(["settings"])).toMatchObject({ calendar_look: { toolbar: [], show_past_plan: false } }))
    refuse(new Response(JSON.stringify({ command_id: 4, result: { message: "Saved calendar_look" } })))
    await look
    const pace = runCommand(client, toast, "settings_set", { key: "pace", value: { by_day: { sat: "Easy" } } })
    await vi.waitFor(() => expect(client.getQueryData(["settings"])).toMatchObject({ pace: { default: "Normal", by_day: { sat: "Easy" } } }))
    refuse(new Response(JSON.stringify({ message: "No such pace" }), { status: 422 }))
    await pace
    expect(client.getQueryData<typeof was>(["settings"])?.pace).toEqual(was.pace)
  })

  it("the week's first day changed alone keeps the timezone, as Friday does (24 Dec, the audit)", async () => {
    const { client, toast } = setup()
    client.setQueryData(["settings"], { time: { timezone: "America/New_York", day_start: "04:00", week_start: "mon" } })
    answer(200, { command_id: 4, result: { message: "Saved time" } })
    await runCommand(client, toast, "settings_set", { key: "time", value: { week_start: "sun" } })
    expect(client.getQueryData(["settings"])).toEqual({ time: { timezone: "America/New_York", day_start: "04:00", week_start: "sun" } })
  })

  it("another AI is shown without the last one's address, as Friday keeps it (23 Dec, the audit)", async () => {
    const { client, toast } = setup()
    client.setQueryData(["settings"], { llm: { provider: "compatible", base_url: "https://openrouter.ai/api/v1", daily_calls: 50 } })
    answer(200, { command_id: 4, result: { message: "Saved llm" } })
    await runCommand(client, toast, "settings_set", { key: "llm", value: { provider: "muse" } })
    expect(client.getQueryData(["settings"])).toEqual({ llm: { provider: "muse", base_url: null, daily_calls: 50 } })
    await runCommand(client, toast, "settings_set", { key: "llm", value: { provider: "compatible", base_url: "http://localhost:11434/v1" } })
    expect(client.getQueryData(["settings"])).toMatchObject({ llm: { base_url: "http://localhost:11434/v1" } })
  })

  it("is read again, with everything else a setting can change, when the live stream is down", async () => {
    const { client, toast } = setup()
    for (const key of ["settings", "paces", "areas", "series_list", "google_calendars", "mac_calendars", "documents", "calendar_repeats"]) client.setQueryData([key], {})
    answer(200, { command_id: 5, result: { message: "Saved calendar_look" } })
    await runCommand(client, toast, "settings_set", { key: "calendar_look", value: {} })
    await vi.waitFor(() => {
      for (const key of ["settings", "paces", "areas", "series_list", "google_calendars", "mac_calendars", "documents", "calendar_repeats"]) expect(client.getQueryState([key])?.isInvalidated, key).toBe(true)
    })
  })
})

describe("changes made quickly, one after another", () => {
  // 16 Nov: an ongoing project's hours set to 5h, then 4h, were sent at once and saved as 5h when the first finished last
  function held() {
    const answers: ((r: Response) => void)[] = []
    const fetch = vi.fn(() => new Promise<Response>((answer) => answers.push(answer)))
    vi.stubGlobal("fetch", fetch)
    const reply = (i: number) => answers[i](new Response(JSON.stringify({ command_id: i + 1, result: {} }), { status: 200 }))
    return { fetch, reply, bodies: () => fetch.mock.calls.map((c) => JSON.parse(String((c as unknown as [string, RequestInit])[1].body))) }
  }

  it("to the same thing go to the server in the order made, each once the one before is answered", async () => {
    const { client, toast } = setup()
    const { fetch, reply, bodies } = held()
    const first = runCommand(client, toast, "edit", { id: 1, duration_min: 300 })
    const second = runCommand(client, toast, "edit", { id: 1, duration_min: 240 })
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
    await new Promise((r) => setTimeout(r, 20))
    expect(fetch).toHaveBeenCalledTimes(1) // the second waits for the first's answer
    reply(0)
    await first
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    expect(bodies().map((b) => b.duration_min)).toEqual([300, 240])
    reply(1)
    await second
  })

  it("to the same thing still go when the one before is refused", async () => {
    const { client, toast } = setup()
    const answers: ((r: Response) => void)[] = []
    const fetch = vi.fn(() => new Promise<Response>((answer) => answers.push(answer)))
    vi.stubGlobal("fetch", fetch)
    const first = runCommand(client, toast, "edit", { id: 1, duration_min: 300 })
    const second = runCommand(client, toast, "edit", { id: 1, duration_min: 240 })
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
    answers[0](new Response(JSON.stringify({ field: "id", message: "No" }), { status: 422 }))
    expect(await first).toBeUndefined()
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    answers[1](new Response(JSON.stringify({ command_id: 2, result: {} }), { status: 200 }))
    expect(await second).toBeTruthy()
  })

  it("to different things go at once", async () => {
    const { client, toast } = setup()
    const { fetch, reply } = held()
    const one = runCommand(client, toast, "edit", { id: 1, duration_min: 300 })
    const two = runCommand(client, toast, "edit", { id: 2, duration_min: 240 })
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    reply(0)
    reply(1)
    await Promise.all([one, two])
  })

  it("wait for an earlier one that never answers only so long", async () => {
    vi.useFakeTimers()
    try {
      void inTurn("id 9", () => new Promise(() => {})) // a server that stopped answering
      const next = inTurn("id 9", async () => "sent")
      await vi.advanceTimersByTimeAsync(10_000)
      expect(await next).toBe("sent")
    } finally {
      vi.useRealTimers()
    }
  })

  it("are lined up by what they change: an id, a setting's key, a block", () => {
    expect(laneOf({ id: 4, hours_per_week: 5 })).toBe("id 4")
    expect(laneOf({ key: "time", value: {} })).toBe("key time")
    expect(laneOf({ block_key: "T1@2026-10-19T10:00" })).toBe("block T1@2026-10-19T10:00")
    expect(laneOf({ title: "New" })).toBeNull()
  })
})
