// The updater on the page. Glass box: what it says (headline, when it last looked,
// a download's progress with its seconds) and what it tells the Mac app once an update is unpacked. Black box: a
// version's notes drawn as the popup and "what's new" show them.
import { renderToStaticMarkup } from "react-dom/server"
import { QueryClient } from "@tanstack/react-query"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Toast } from "@/components/Toasts"
import { Notes } from "./UpdateDialogs"
import { headline, lookedAgo, macMessage, progressLine, runUpdateAct, testCode, testUserLine, type UpdateStatus } from "./updates"

const version = (v: string) => ({ version: v, released: "2026-11-07", summary: `About ${v}.`, new: [`New in ${v}`], changed: [], fixed: [] })
const status = (over: Partial<UpdateStatus>): UpdateStatus => ({ checks: true, have: "0.1.0", state: "idle", progress: 0, versions: [], popup: false, whats_new: [], restart: "now", last_checked: "2026-11-07T11:55", ...over }) as UpdateStatus

describe("what Settings → Updates and the popup say", () => {
  it("says whether a newer Friday is out, or that this build doesn't look", () => {
    expect(headline(status({}))).toBe("Friday is up to date")
    expect(headline(status({ versions: [version("0.3.0"), version("0.2.0")] }))).toBe("Friday 0.3.0 is out")
    expect(headline(status({ state: "checking" }))).toBe("Looking for a new version…")
    expect(headline(status({ state: "downloading", versions: [version("0.3.0")] }))).toBe("Downloading Friday 0.3.0")
    expect(headline(status({ checks: false }))).toBe("This Friday doesn't look for updates")
  })

  // 24 Dec, the audit: with no Wi-Fi it said "Friday is up to date" over "Couldn't reach Friday's site"
  it("never says it's up to date when it couldn't look, or hasn't", () => {
    expect(headline(status({ state: "failed", message: "Couldn't reach Friday's site." }))).toBe("Couldn't look for a new version")
    expect(headline(status({ state: "failed", last_checked: null }))).toBe("Couldn't look for a new version")
    expect(headline(status({ last_checked: null }))).toBe("Friday hasn't looked for a new version yet")
    expect(headline(status({ state: "failed", versions: [version("0.3.0")] }))).toBe("Friday 0.3.0 is out") // still so
    expect(headline(status({ message: "Stopped" }))).toBe("Friday is up to date") // a download stopped isn't a look
  })

  // 25 Dec: a version that needs a later macOS, or didn't start here, is out; "up to date" isn't so
  it("says why the newest isn't for this computer, unless another is out for it", () => {
    const held = "Friday 0.4.0 needs a newer macOS"
    expect(headline(status({ held, message: "Friday 0.4.0 needs macOS 15 or later" }))).toBe(held)
    expect(headline(status({ held, versions: [version("0.3.0")] }))).toBe("Friday 0.3.0 is out")
    expect(headline(status({ held, state: "checking" }))).toBe("Looking for a new version…")
    expect(headline(status({ held: null }))).toBe("Friday is up to date")
  })

  // 19 Nov, a user: "checked just now" every time; the time came without its zone and read as hours ahead
  it("reads a time with its zone as that moment, and never calls a later one just now", () => {
    const now = new Date("2026-11-19T04:45:00Z")
    expect(lookedAgo("2026-11-19T13:40+09:00", now)).toBe("Looked 5 minutes ago") // Tokyo's clock: 4:40 UTC
    expect(lookedAgo("2026-11-19T20:40+09:00", now)).not.toBe("Looked just now") // hours after now: clocks disagree
    expect(lookedAgo("2026-11-19T04:45:30Z", now)).toBe("Looked just now") // seconds apart is just now
  })

  it("says when it last looked as people say it", () => {
    const now = new Date("2026-11-07T12:00:00")
    expect(lookedAgo(null, now)).toBe("Hasn't looked yet")
    expect(lookedAgo("2026-11-07T11:59:40", now)).toBe("Looked just now")
    expect(lookedAgo("2026-11-07T11:55", now)).toBe("Looked 5 minutes ago")
    expect(lookedAgo("2026-11-07T09:00", now)).toBe("Looked 3 hours ago")
    expect(lookedAgo("2026-11-06T12:00", now)).toBe("Looked yesterday")
    expect(lookedAgo("2026-10-03T12:00", now)).toBe("Looked on October 3")
  })

  // 23 Dec, the audit: 11pm on Monday, read at 10am on Wednesday, was "yesterday": 35 hours, rounded to a day
  it("counts days by the calendar", () => {
    const wednesday = new Date("2026-11-11T10:00:00")
    expect(lookedAgo("2026-11-09T23:00", wednesday)).toBe("Looked 2 days ago")
    expect(lookedAgo("2026-11-10T09:00", wednesday)).toBe("Looked yesterday")
    expect(lookedAgo("2026-11-10T23:00", wednesday)).toBe("Looked 11 hours ago") // under a day: the hours
    expect(lookedAgo("2026-11-10T10:20", wednesday)).toBe("Looked yesterday")
    expect(lookedAgo("2026-11-05T01:00", wednesday)).toBe("Looked 6 days ago")
    expect(lookedAgo("2026-11-04T23:00", wednesday)).toBe("Looked on November 4")
  })

  it("shows a download's progress with its seconds counting up", () => {
    expect(progressLine(0.426, 12.7)).toBe("43% · 12 s")
    expect(progressLine(1, 40.2, true)).toBe("Making sure it starts here, on a copy of your data · 40 s")
    expect(headline(status({ state: "downloading", trying: true, versions: [version("0.3.0")] }))).toBe("Trying Friday 0.3.0")
  })
})

describe("what the Mac app is told once an update is unpacked", () => {
  it("swap it in now, or when you quit, as Settings says (H146); nothing before it's ready", () => {
    const ready = status({ state: "ready", staged: "/Users/x/Library/Caches/Friday/updates/0.3.0/Friday.app" })
    expect(macMessage(ready)).toEqual({ update: "install", app: ready.staged })
    expect(macMessage({ ...ready, restart: "quit" })).toEqual({ update: "atQuit", app: ready.staged })
    expect(macMessage(status({ state: "downloading" }))).toBeNull()
  })
})

describe("a version's notes", () => {
  it("a sentence, then only the sections that have lines (H143)", () => {
    const page = renderToStaticMarkup(<Notes version={{ ...version("0.3.0"), fixed: ["A fix"] }} titled />)
    expect(page).toContain("Friday 0.3.0")
    expect(page).toContain("About 0.3.0.")
    expect(page).toContain("New in 0.3.0")
    expect(page).toContain("A fix")
    expect(page).not.toContain("Changed")
  })

  it("no title when it's the only version shown", () => {
    expect(renderToStaticMarkup(<Notes version={version("0.3.0")} titled={false} />)).not.toContain("Friday 0.3.0")
  })
})

describe("the updater's commands", () => {
  afterEach(() => vi.unstubAllGlobals())

  it("says a refusal, rather than doing nothing you can see", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ field: "updates", message: "Friday isn't in Applications, so it can't be replaced" }), { status: 422 })))
    const client = new QueryClient()
    const toasts: Toast[] = []
    expect(await runUpdateAct(client, (t) => toasts.push(t), "update_start")).toBeUndefined()
    expect(toasts).toEqual([expect.objectContaining({ tone: "error", message: expect.stringContaining("can't be replaced") })])
  })

  it("shows the state it answers with at once", async () => {
    const now = status({ state: "downloading", versions: [version("0.3.0")] })
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ command_id: null, result: now }), { status: 200 })))
    const client = new QueryClient()
    expect(await runUpdateAct(client, () => {}, "update_start")).toEqual(now)
    expect(client.getQueryData(["updates"])).toEqual(now)
  })
})

// Test users (H224): the code as typed, what the row says, and joining or leaving shown before the server answers.
describe("test users", () => {
  afterEach(() => vi.unstubAllGlobals())

  it("reads a code however it's typed, and refuses one that isn't eight letters and digits", () => {
    expect(testCode("K7QF-29XM")).toBe("K7QF-29XM")
    expect(testCode(" k7qf 29xm ")).toBe("K7QF-29XM")
    expect(testCode("k7qf29xm")).toBe("K7QF-29XM")
    for (const wrong of ["", "K7QF", "K7QF-29XM-1", "K7QF-29X!"]) expect(testCode(wrong)).toBeNull()
  })

  it("says whose code it is, that it's being checked, or that the site doesn't know it", () => {
    expect(testUserLine({ code: "K7QF-29XM", name: "Ana", known: true }, "idle")).toBe("You're a test user, as Ana")
    expect(testUserLine({ code: "K7QF-29XM", name: null, known: null }, "checking")).toBe("Checking your code…")
    expect(testUserLine({ code: "K7QF-29XM", name: null, known: null }, "failed")).toBe("Your code is checked the next time Friday looks")
    expect(testUserLine({ code: "K7QF-29XM", name: null, known: false }, "idle")).toBe("Friday's site doesn't know this code")
  })

  it("shows joining and leaving at once, and goes back if the server refuses", async () => {
    let release: (r: Response) => void = () => {}
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((r) => (release = r))))
    const client = new QueryClient()
    const tester = status({ test_user: { code: "K7QF-29XM", name: "Ana", known: true }, versions: [{ ...version("0.3.0"), test: true }, version("0.2.0")] })
    client.setQueryData(["updates"], status({}))
    const joining = runUpdateAct(client, () => {}, "update_test_join", { code: "k7qf29xm" })
    expect(client.getQueryData<UpdateStatus>(["updates"])).toMatchObject({ state: "checking", test_user: { code: "K7QF-29XM", name: null, known: null } })
    release(new Response(JSON.stringify({ command_id: null, result: tester }), { status: 200 }))
    await joining
    const leaving = runUpdateAct(client, () => {}, "update_test_leave")
    const left = client.getQueryData<UpdateStatus>(["updates"])
    expect(left?.test_user).toBeNull()
    expect(left?.versions?.map((v) => v.version)).toEqual(["0.2.0"]) // the test users' version isn't offered now
    release(new Response(JSON.stringify({ detail: { field: "updates", message: "no" } }), { status: 422 }))
    await leaving
  })

  // 23 Dec, the audit: joining looks for the test users' version, and a version that's ready is ready all through a look
  it("goes on showing a version that's ready, or downloading, while a code is checked", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})))
    for (const state of ["ready", "downloading"] as const) {
      const client = new QueryClient()
      client.setQueryData(["updates"], status({ state, staged: "/tmp/Friday.app", versions: [version("0.2.0")] }))
      void runUpdateAct(client, () => {}, "update_test_join", { code: "k7qf29xm" })
      expect(client.getQueryData<UpdateStatus>(["updates"])).toMatchObject({ state, test_user: { code: "K7QF-29XM" } })
      void runUpdateAct(client, () => {}, "update_test_invite", { invite: "Inv1te-abcdefghijklmnop" })
      expect(client.getQueryData<UpdateStatus>(["updates"])).toMatchObject({ state, test_user: { device: true } })
    }
  })
})
