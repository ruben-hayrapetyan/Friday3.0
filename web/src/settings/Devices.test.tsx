// @vitest-environment happy-dom
// Settings → Devices, and joining there and in the first minute, over a Friday that answers as told. The whole of it, two
// real pages with a postbox between them: web/e2e/in-step.mjs.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { setWire } from "@/api/wire"
import { deviceOf, iconOf } from "@/devices/thisDevice"
import { followServer } from "@/hooks/useClock"
import { Devices } from "./Devices"

const NINE = "river lamp orange stone paper sail maple quiet drum"
let asked: [string, unknown][] = []
let answers: Record<string, () => { status?: number; json: unknown }> = {}
type Other = { id: string; name: string; ago_s: number | null; in_step: boolean }
const named = (name: string, said: Partial<Other> = {}): Other => ({ id: name, name, ago_s: 5, in_step: true, ...said })
let others: Other[] = []
let here: string | null = null
let reached: boolean | null = true

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  ;[asked, others, reached, here] = [[], [], true, null]
  answers = {
    "": () => ({ json: now() }),
    "/invite": () => ({ json: { words: NINE.split(" "), svg: '<svg viewBox="0 0 1 1"></svg>', minutes: 15 } }),
    "/look": () => ({ json: { name: "Windows computer", todos: 4, events: 0 } }),
    "/join": () => ((others = [named("Windows computer")]), { json: now() }),
    "/rename": () => ({ json: now() }),
    "/remove": () => ((others = others.filter((o) => o.id !== (asked.at(-1)?.[1] as { device: string }).device)), { json: now() }),
    "/leave": () => ((others = []), { json: now() }),
  }
  setWire({
    ask: async (url, init) => {
      const does = url.replace("/api/devices", "")
      if (init?.body) asked.push([does, JSON.parse(String(init.body))])
      const { status = 200, json } = answers[does]()
      return new Response(JSON.stringify(json), { status, headers: { "content-type": "application/json" } })
    },
    events: () => ({ onopen: null, onerror: null, addEventListener: () => undefined, close: () => undefined }),
  })
})
afterEach(() => (cleanup(), vi.useRealTimers()))
const now = () => ({ joined: others.length > 0, here, others, reached })

const open = async (state?: object) => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[{ pathname: "/settings/devices", state }]}>
        <Devices />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await screen.findByRole("button", { name: "Add a device" })
}
const later = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const box = () => screen.getByLabelText<HTMLInputElement>("Already use Friday on another device?")
const type = async (words: string) => (fireEvent.change(box(), { target: { value: words } }), later(1_000))
const press = async (name: string) => (fireEvent.click(screen.getByRole("button", { name })), later(50))
const says = (words: string) => expect(document.body.textContent).toContain(words)

describe("adding a device", () => {
  it("shows nine words and a code, and says who joined", async () => {
    await open()
    await press("Add a device")
    expect(screen.getAllByRole("listitem").map((li) => li.textContent).join(" ")).toBe(NINE)
    screen.getByRole("img", { name: "A code to scan" })
    says("Scan it, or type the words on the other device. Good once, for 15 minutes.")
    others = [named("iPhone")]
    await later(2_500)
    says("iPhone joined.")
    expect(screen.queryByRole("list", { name: "Nine words" })).toBeNull() // they're used up
    says("In step")
    expect(screen.queryByLabelText("Already use Friday on another device?")).toBeNull() // it's one of several now
  })

  it("takes the words away once their time is over", async () => {
    await open()
    await press("Add a device")
    await later(15 * 60_000 + 100)
    says("Those words are over. Add a device to get new ones.")
    screen.getByRole("button", { name: "Add a device" })
  })

  it("says so when the others can't be reached", async () => {
    answers["/invite"] = () => ({ status: 422, json: { field: "words", message: "words: Friday can't reach your other devices just now" } })
    await open()
    await press("Add a device")
    says("Friday can't reach your other devices just now")
    ;[others, reached] = [[named("iPhone")], false]
    await later(11_000)
    says("Waiting for the internet")
  })
})

describe("joining", () => {
  it("counts the words down, then says whose they are and what's here, and brings it or not", async () => {
    await open()
    says("They're good once, for 15 minutes.")
    await type("river lamp")
    says("7 more words")
    await type(NINE.split(" ").slice(0, 8).join(" "))
    says("1 more word")
    await type(NINE)
    says("This joins Windows computer. There are 4 to-dos on this computer already.")
    await press("Join without them")
    expect(asked).toEqual([
      ["/look", { words: NINE }],
      ["/join", { name: expect.any(String), bring: false }],
    ])
    says("You're in step")
    says("This computer has the whole week now, and keeps planning offline.")
    says("Windows computer")
  })

  it("asks about words once, and not while the last is being typed", async () => {
    await open()
    for (const last of ["d", "dr", "dru", "drum"]) {
      fireEvent.change(box(), { target: { value: `${NINE.slice(0, -4)}${last}` } })
      await later(200)
    }
    await later(5_000)
    expect(asked.filter(([does]) => does === "/look")).toEqual([["/look", { words: NINE }]])
  })

  it("brings one to-do as one", async () => {
    answers["/look"] = () => ({ json: { name: "Mac", todos: 1, events: 0 } })
    await open()
    await type(NINE)
    says("There is 1 to-do on this computer already.")
    screen.getByRole("button", { name: "Join without it" })
    await press("Join and bring it")
    expect(asked.at(-1)).toEqual(["/join", { name: expect.any(String), bring: true }])
  })

  it("has nothing to bring on a new device, and asks nothing about it", async () => {
    answers["/look"] = () => ({ json: { name: "Windows computer", todos: 0, events: 0 } })
    await open()
    await type(NINE)
    says("This joins Windows computer.")
    expect(document.body.textContent).not.toContain("already.")
    expect(screen.queryByRole("button", { name: "Join without them" })).toBeNull()
    await press("Join")
    expect(asked.at(-1)).toEqual(["/join", { name: expect.any(String), bring: true }])
  })

  it.each([
    [{ todos: 1, events: 0 }, "There is 1 to-do on this"],
    [{ todos: 0, events: 2 }, "There are 2 events on this"],
    [{ todos: 1, events: 1 }, "There are 1 to-do and 1 event on this"],
  ])("%o: %s", async (here, words) => {
    answers["/look"] = () => ({ json: { name: "Windows computer", ...here } })
    await open()
    await type(NINE)
    says(words)
  })

  it("says what's wrong with the words, and takes them typed again", async () => {
    answers["/look"] = () => ({ status: 422, json: { field: "words", message: "words: “frend” isn't one of the words" } })
    await open()
    await type(NINE.replace("lamp", "frend"))
    says("“frend” isn't one of the words")
    answers["/look"] = () => ({ json: { name: "Windows computer", todos: 0, events: 0 } })
    await type(NINE)
    says("This joins Windows computer.")
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("has the words typed already when a code was scanned", async () => {
    await open({ words: NINE })
    expect(box().value).toBe(NINE)
    await later(1_000)
    says("This joins Windows computer.")
  })
})

describe("your devices, by name", () => {
  const row = (name: string) => screen.getByRole("button", { name: new RegExp(`^${name}`) }).textContent
  it("says when each was last heard from, so you can tell the lost phone from the one in your hand", async () => {
    vi.setSystemTime(new Date("2026-12-24T17:10:00Z"))
    followServer("2026-12-24T12:10")
    const day = 86_400
    others = [
      named("Mac"),
      named("Tablet", { ago_s: 130 }),
      named("iPhone", { ago_s: 40, in_step: false }), // it hasn't read something said a while ago
      named("Old iPhone", { ago_s: 2 * day - 3 * 3600, in_step: false }),
      named("Work computer", { ago_s: 21 * day }),
      named("New phone", { ago_s: null, in_step: false }),
    ]
    await open()
    expect(["Mac", "Tablet", "iPhone", "Old iPhone", "Work computer", "New phone"].map(row)).toEqual([
      "MacIn step, just now",
      "TabletIn step, 2 minutes ago",
      "iPhoneLast heard from just now",
      "Old iPhoneLast heard from Tuesday, 3:10pm",
      "Work computerLast heard from December 3",
      "New phoneNot heard from yet",
    ])
  })

  it("says when they were last heard from as soon as Friday knows it, and asks no oftener once it does, or with no others", async () => {
    // 27 Dec: opened just after Friday started, it said nothing for up to ten seconds more
    let asks = 0
    answers[""] = () => (asks++, { json: now() })
    ;[others, reached] = [[named("iPhone", { ago_s: null, in_step: false })], null]
    await open()
    ;[others, reached] = [[named("iPhone")], true]
    await later(2_100)
    says("In step, just now")
    asks = 0
    await later(9_000)
    expect(asks).toBeLessThanOrEqual(1)
    cleanup()
    ;[others, reached] = [[], null]
    await open()
    asks = 0
    await later(9_000)
    expect(asks).toBe(0) // on its own there's nobody to hear from
  })

  it("says nothing of them until Friday has asked, just after it opens", async () => {
    ;[others, reached] = [[named("iPhone", { ago_s: null, in_step: false })], null]
    await open()
    expect(row("iPhone")).toBe("iPhone")
    await press("iPhone")
    expect(screen.queryByText("Last heard")).toBeNull()
  })

  it("renames one", async () => {
    others = [named("iPhone")]
    await open()
    await press("iPhone In step, just now")
    const box = screen.getByLabelText<HTMLInputElement>("Name")
    expect(box.value).toBe("iPhone")
    fireEvent.change(box, { target: { value: "Old iPhone" } })
    others = [named("Old iPhone", { id: "iPhone" })]
    await press("Done")
    expect(asked.at(-1)).toEqual(["/rename", { device: "iPhone", name: "Old iPhone" }])
    expect(screen.queryByRole("dialog")).toBeNull()
    screen.getByRole("button", { name: /^Old iPhone/ })
  })

  it("asks nothing when the name is as it was, or empty", async () => {
    others = [named("iPhone")]
    await open()
    for (const name of ["iPhone", "  "]) {
      await press("iPhone In step, just now")
      fireEvent.change(screen.getByLabelText("Name"), { target: { value: name } })
      await press("Done")
    }
    expect(asked).toEqual([])
  })

  it("says plainly that removing one erases all Friday has on it, and does it only once you've read that", async () => {
    others = [named("iPhone"), named("Old iPhone", { ago_s: 90_000, in_step: false })]
    await open()
    await press(row("Old iPhone")!.replace("iPhoneLast", "iPhone Last"))
    await press("Remove this device…")
    expect(asked).toEqual([])
    const dialog = screen.getByRole("dialog", { name: "Remove Old iPhone?" })
    expect(dialog.textContent).toContain("Everything Friday has on it is erased: your week, its backups and the accounts it's signed in to.")
    expect(dialog.textContent).toContain("If it's off now, that happens as soon as it's online again.")
    expect(dialog.textContent).toContain("Your other devices keep everything.")
    expect([...dialog.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Cancel", "Remove and erase it"])
    await press("Remove and erase it")
    expect(asked).toEqual([["/remove", { device: "Old iPhone" }]])
    expect(screen.queryByRole("dialog")).toBeNull()
    says("Old iPhone was removed. What Friday has on it is erased as soon as it's online.")
    expect(screen.queryByRole("button", { name: /^Old iPhone/ })).toBeNull()
    screen.getByRole("button", { name: /^iPhone/ })
  })

  it("goes back from there with nothing done", async () => {
    others = [named("iPhone")]
    await open()
    await press("iPhone In step, just now")
    await press("Remove this device…")
    await press("Cancel")
    screen.getByLabelText("Name")
    expect(asked).toEqual([])
  })

  it("says so when the others can't be told, and removes nothing", async () => {
    answers["/remove"] = () => ({ status: 422, json: { field: "device", message: "device: Friday can't reach your other devices just now" } })
    others = [named("iPhone")]
    await open()
    await press("iPhone In step, just now")
    await press("Remove this device…")
    await press("Remove and erase it")
    expect(screen.getByRole("dialog").textContent).toContain("Friday can't reach your other devices just now")
    screen.getByRole("button", { name: /^iPhone/, hidden: true })
  })

  it("leaves from the device itself, and says what that keeps", async () => {
    ;[others, here] = [[named("iPhone")], "Computer"]
    await open()
    await press("This computer")
    expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("Computer")
    says("Leaving keeps this week here. What you change after that stays on this computer, and what your other devices change doesn't reach it.")
    await press("Leave the others")
    expect(asked).toEqual([["/leave", {}]])
    says("This computer is on its own now, with the week it had.")
    expect(screen.queryByRole("button", { name: /^iPhone/ })).toBeNull()
    screen.getByLabelText("Already use Friday on another device?") // it can join again any time
  })

  it("renames this one too, by its own number", async () => {
    ;[others, here] = [[named("iPhone")], "Computer"]
    answers[""] = () => ({ json: { ...now(), id: "7" } })
    await open()
    await press("This computer")
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Study laptop" } })
    fireEvent.submit(screen.getByLabelText<HTMLInputElement>("Name").form!) // Enter
    await later(50)
    expect(asked).toEqual([["/rename", { device: "7", name: "Study laptop" }]])
  })

  it("has nothing to leave with no others", async () => {
    await open()
    says("This computer")
    expect(screen.queryByRole("button", { name: "This computer" })).toBeNull()
  })
})

describe("what a device is called", () => {
  it.each([
    ["Mozilla/5.0 (iPhone; CPU iPhone OS 20_0 like Mac OS X)", 5, "iPhone", "device-mobile"],
    ["Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5, "iPad", "device-tablet"],
    ["Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0, "Mac", "laptop"],
    ["Mozilla/5.0 (Linux; Android 16; Pixel 10) Mobile Safari", 5, "Android phone", "device-mobile"],
    ["Mozilla/5.0 (Linux; Android 16; SM-X200) Safari", 5, "Android tablet", "device-tablet"],
    ["Mozilla/5.0 (X11; CrOS x86_64 16000)", 0, "Chromebook", "laptop"],
    ["Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 10, "Windows computer", "laptop"],
    ["Mozilla/5.0 (X11; Linux x86_64)", 0, "Linux computer", "laptop"],
    ["something else", 0, "Computer", "laptop"],
  ])("%s → %s", (agent, touch, name, icon) => {
    expect(deviceOf(agent, touch).name).toBe(name)
    expect(iconOf(`${name} 2`)).toBe(icon)
  })
})
