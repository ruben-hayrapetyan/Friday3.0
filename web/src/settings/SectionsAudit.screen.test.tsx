// Settings' sections as the audit of 23 Dec found them, other than the integration boxes (IntegrationBoxes.screen.test):
// what a section said that wasn't so, a change that couldn't be undone as the one it was, and what couldn't be reached
// or brought back. Alex's sample; the server's live updates are stood in for by asking again, as in Sections.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"
import { answer, answered, done, openIntegration, refused } from "./screen.test.helpers"

type Settings = Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any
type Area = { id: number; name: string; color: string | null; archived: boolean }
const settings = () => friday.q<Settings>("settings")
const areas = () => friday.q<Area[]>("areas")
const look = () => JSON.parse(window.localStorage.getItem("friday-look-v8") ?? "{}")
const field = (name: string) => screen.getByText(name, { selector: "span" }).closest(".fr-stack") as HTMLElement
const sentAs = (name: string) => sent.filter((s) => s.name === name).map((s) => s.body)

const undo: (() => void)[] = []
afterEach(() => {
  while (undo.length) undo.pop()!()
})

describe("Appearance", () => {
  afterEach(async () => {
    await friday.c("settings_set", { key: "look", value: null })
  })

  it("says it's how Friday looks everywhere, and which three are this window's own", async () => {
    // "How Friday looks on this device.", though the look is kept with your settings since 17 Dec
    await openFriday("/settings/appearance")
    expect(await screen.findByText("How Friday looks, wherever you open it.")).toBeTruthy()
    expect(screen.queryByText(/on this device/)).toBeNull()
    for (const own of ["Glow", "Floating panels", "Now bar"]) expect(within(field(own)).getByText(/On this window only\.$/)).toBeTruthy()
    for (const kept of ["Theme", "Ink", "Hours shown", "Deadlines", "Calendar blocks", "Headings"]) expect(within(field(kept)).queryByText(/On this window only/)).toBeNull()
  })

  it("resets only what the page shows, and Undo puts all of it back", async () => {
    // it also hid the calendars switched on over the plan and folded the to-do list's rows, with nothing to undo it
    const mine = { theme: "Dark", accentHue: 90, glow: "More", chrome: "Flat", dockStyle: "Minimal", todoRows: "Detailed", showing: ["Clubs"], showFiltered: true }
    window.localStorage.setItem("friday-look-v8", JSON.stringify(mine))
    const { user } = await openFriday("/settings/appearance")
    await user.click(screen.getByRole("button", { name: "Reset to default" }))
    expect(look()).toMatchObject({ theme: "Match system", accentHue: 255, glow: "Off", chrome: "Outline", dockStyle: "Bar" })
    expect(look()).toMatchObject({ todoRows: "Detailed", showing: ["Clubs"], showFiltered: true })
    const toast = (await screen.findByText("Appearance reset")).parentElement as HTMLElement
    await user.click(within(toast).getByRole("button", { name: "Undo" }))
    expect(look()).toMatchObject(mine)
    await waitFor(async () => expect((await settings()).look).toMatchObject({ theme: "Dark", accent_hue: 90, todo_rows: "Detailed" }))
  })

  it("rings the one swatch nearest your ink, at every hue", async () => {
    // two were ringed at 34 or 259, and none from 350 on
    await openFriday("/settings/appearance")
    const slider = screen.getByRole("slider", { name: "Accent hue" })
    const chosen = () => screen.getAllByRole("button", { name: /^Hue \d+$/ }).filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.title)
    for (const [hue, nearest] of [["34", "Hue 23"], ["259", "Hue 248"], ["304", "Hue 293"], ["355", "Hue 0"], ["90", "Hue 90"]]) {
      fireEvent.change(slider, { target: { value: hue } })
      await waitFor(() => expect(chosen(), `at ${hue}`).toEqual([nearest]))
      expect(screen.getAllByRole("button", { name: /^Hue \d+$/ }).filter((b) => b.style.boxShadow !== "none"), `at ${hue}`).toHaveLength(1)
    }
  })
})

describe("Tags/Kinds", () => {
  const names = () => (screen.queryAllByRole("textbox", { name: "Tag name" }) as HTMLInputElement[]).map((t) => t.value)
  const tagRow = (name: string) => (screen.getAllByRole("textbox", { name: "Tag name" }) as HTMLInputElement[]).find((t) => t.value === name)!.closest(".fr-row") as HTMLElement

  it("an archived tag is said, listed folded under the tags, and brought back from there or by its name", async () => {
    // the row went with "Saved", nothing listed it any more, and making it again was refused because it exists
    const { user, client } = await openFriday("/settings/tags")
    await waitFor(() => expect(names()).toContain("ENGL 1170"))
    expect(screen.queryByRole("button", { name: /^Archived/ })).toBeNull() // none: nothing to unfold
    await user.click(within(tagRow("ENGL 1170")).getByRole("button", { name: "Archive" }))
    expect(await screen.findByText("ENGL 1170 archived")).toBeTruthy()
    await answered(client)
    const fold = await screen.findByRole("button", { name: "Archived (1)" })
    expect(fold.getAttribute("aria-expanded")).toBe("false")
    expect(names()).not.toContain("ENGL 1170")
    expect(screen.queryByRole("button", { name: "Bring back ENGL 1170" })).toBeNull()
    await user.click(fold)
    sent.length = 0
    await user.click(screen.getByRole("button", { name: "Bring back ENGL 1170" }))
    expect((await waitForSent("area_edit")).body).toEqual({ id: 3, archived: false })
    await waitFor(async () => expect((await areas()).find((a) => a.id === 3)?.archived).toBe(false))
    await waitFor(() => expect(names()).toContain("ENGL 1170"))

    await friday.c("area_edit", { id: 3, archived: true })
    await client.invalidateQueries()
    await screen.findByRole("button", { name: "Archived (1)" })
    const rocketry = within(tagRow("Rocketry")).getByRole("textbox", { name: "Tag name" })
    sent.length = 0
    await user.clear(rocketry)
    await user.type(rocketry, "engl 1170{Enter}")
    expect(await screen.findByText("“ENGL 1170” is archived.")).toBeTruthy()
    expect(names()).toContain("Rocketry") // its own name back
    expect(sentAs("area_edit")).toEqual([])
    await user.click(screen.getByRole("button", { name: "Bring it back" }))
    expect((await waitForSent("area_edit")).body).toEqual({ id: 3, archived: false })
    await waitFor(() => expect(screen.queryByText("“ENGL 1170” is archived.")).toBeNull())
    await waitFor(async () => expect((await areas()).find((a) => a.id === 3)?.archived).toBe(false))
  })

  it("deals the tags their paints as one change: one toast, one Undo, and the ones already right left alone", async () => {
    // a toast for each of them, each undoing one, and only the last three stayed
    const before = await areas()
    const tags = before.filter((a) => !a.archived)
    await friday.c("area_edit", { id: tags[0].id, color: "blue" }) // the first paint dealt
    for (const t of tags.slice(1)) await friday.c("area_edit", { id: t.id, color: "pink" })
    const colors = async () => (await areas()).filter((a) => !a.archived).map((a) => a.color)
    const yours = await colors()
    const { user, client } = await openFriday("/settings/tags")
    await waitFor(() => expect(names()).toHaveLength(tags.length))
    sent.length = 0
    await user.click(screen.getByRole("button", { name: "Auto-assign colors" }))
    const toast = await screen.findByText("Colors assigned")
    expect(screen.queryByText("Saved")).toBeNull()
    expect(sentAs("area_edit").map((b) => (b as { id: number }).id)).not.toContain(tags[0].id)
    await waitFor(async () => expect(await colors()).toEqual(["blue", "orange", "green", "violet", "yellow"].slice(0, tags.length)))
    await user.click(within(toast.parentElement as HTMLElement).getByRole("button", { name: "Undo" }))
    await waitFor(async () => expect(await colors()).toEqual(yours))
    // ⌘Z takes all of them back too
    await answered(client)
    await user.click(screen.getByRole("button", { name: "Auto-assign colors" }))
    await waitFor(async () => expect((await colors())[1]).toBe("orange"))
    await screen.findAllByText("Colors assigned")
    await user.keyboard("{Meta>}z{/Meta}")
    await waitFor(async () => expect(await colors()).toEqual(yours))
    for (const a of before) await friday.c("area_edit", { id: a.id, color: a.color ?? "n" })
  })

  it("a new kind starts like one you have, out of school too", async () => {
    // "works like Assignment", which its own list doesn't have then
    await friday.c("settings_set", { key: "school", value: false })
    undo.push(answer("kind_add", () => done({ message: "Added Shift" })))
    try {
      const { user } = await openFriday("/settings/tags")
      const like = await screen.findByRole("button", { name: "Starts as a copy of" })
      await waitFor(() => expect(like.textContent).toBe("Task"))
      await user.type(screen.getByPlaceholderText("New kind, e.g. Lab report"), "Shift")
      await user.click(screen.getByRole("button", { name: "Add kind" }))
      expect((await waitForSent("kind_add")).body).toEqual({ name: "Shift", like: "Task" })
    } finally {
      await friday.c("settings_set", { key: "school", value: true })
    }
  })
})

describe("Schedule", () => {
  it("the daily limit's number follows its slider, and a pace's its dial", async () => {
    const { unmount } = await openFriday("/settings/schedule")
    const limit = await screen.findByRole("slider", { name: "Daily limit" })
    fireEvent.change(limit, { target: { value: "5.5" } })
    expect(within(field("Daily limit")).getByText("5.5 h")).toBeTruthy()
    unmount()
    await openFriday("/settings/advanced")
    const dial = (await screen.findAllByRole("slider", { name: / capacity$/ }))[0]
    fireEvent.change(dial, { target: { value: "0.7" } })
    expect(dial.closest("label")!.textContent).toBe("capacity 0.7")
  })

  it("says some days differ before the limit or the margin sets them all", async () => {
    const { sleep, daily_cap } = await settings()
    const note = /Some days differ; this sets them all\.$/
    const { client } = await openFriday("/settings/schedule")
    await waitFor(() => field("Daily limit"))
    expect(within(field("Daily limit")).queryByText(note)).toBeNull()
    expect(within(field("Past bedtime, if a deadline needs it")).queryByText(note)).toBeNull()
    await friday.c("settings_set", { key: "daily_cap", value: { ...daily_cap, sat: 3 } })
    await friday.c("settings_set", { key: "sleep", value: { ...sleep, fri: { ...sleep.fri, margin_min: sleep.mon.margin_min + 15 } } })
    await client.invalidateQueries()
    expect(await within(field("Daily limit")).findByText(note)).toBeTruthy()
    expect(within(field("Past bedtime, if a deadline needs it")).getByText(note)).toBeTruthy()
    await friday.c("settings_set", { key: "daily_cap", value: daily_cap })
    await friday.c("settings_set", { key: "sleep", value: sleep })
  })

  it("a wake or bedtime box emptied goes back to the time it had", async () => {
    // sent as "", and answered "value: mon: bedtime: Value error, …"
    const { user } = await openFriday("/settings/schedule")
    await user.click(await screen.findByRole("button", { name: "Set each day" }))
    sent.length = 0
    for (const name of ["mon wake", "mon bedtime"]) {
      const box = screen.getByRole("textbox", { name }) as HTMLInputElement
      const was = box.value
      await user.clear(box)
      await user.tab()
      expect(box.value).toBe(was)
    }
    expect(sentAs("settings_set")).toEqual([])
  })

  it("a buffer picked while its rule is off turns it on; off, it reads None; one saved in between reads as the quarter hours the plan keeps", async () => {
    // "Buffer saved", and the plan had none: the rule stayed off
    const { rules } = await settings()
    const others = (rules as Settings[]).filter((r) => r.type !== "buffer")
    const buffer = (change: Settings) => [...others, { type: "buffer", name: "buffer", weight: 3, enabled: true, params: { minutes: "30m", by_area: { "CHEM 2090": "45m" }, by_preset: {} }, ...change }]
    await friday.c("settings_set", { key: "rules", value: buffer({ enabled: false }) })
    const pressed = () => within(field("Buffer between blocks")).getAllByRole("button").filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent)
    const { user, client } = await openFriday("/settings/schedule")
    await waitFor(() => field("Buffer between blocks"))
    expect(pressed()).toEqual(["None"])
    expect(screen.getByRole("button", { name: "Set one per tag or kind →" })).toBeTruthy() // no tag has one while it's off
    sent.length = 0
    await user.click(within(field("Buffer between blocks")).getByRole("button", { name: "15 min" }))
    const saved = ((await waitForSent("settings_set")).body as { value: Settings[] }).value.find((r) => r.type === "buffer")!
    expect(saved).toMatchObject({ enabled: true, params: { minutes: "15m", by_area: {}, by_preset: {} } })
    await answered(client)
    await friday.c("settings_set", { key: "rules", value: buffer({ params: { minutes: "10m", by_area: { "CHEM 2090": "20m" }, by_preset: {} } }) })
    await client.invalidateQueries()
    // 24 Dec, the user's answer: quarter hours only (this pinned "10 min", and "20 min" for the tag)
    await waitFor(() => expect(pressed()).toEqual(["15 min"]))
    expect(within(field("Buffer between blocks")).getAllByRole("button").slice(0, 4).map((b) => b.textContent)).toEqual(["None", "15 min", "30 min", "45 min"])
    await user.click(screen.getByRole("link", { name: "Tags/Kinds" }))
    const chem = await waitFor(() => (screen.getAllByRole("textbox", { name: "Tag name" }) as HTMLInputElement[]).find((t) => t.value === "CHEM 2090")!.closest(".fr-row") as HTMLElement)
    expect(within(chem).getByRole("button", { name: "30 min" }).getAttribute("aria-pressed")).toBe("true")
    await friday.c("settings_set", { key: "rules", value: rules })
  })
})

describe("Repeating", () => {
  const found = [
    { batch: "b1", title: "Bio study group", pattern: "Every Tuesday, 6pm", calendar: "Personal", count: 8, kind: "Event", tag: "BIO 1010" },
    { batch: "b2", title: "Run club", pattern: "Every Saturday, 9am", calendar: "Clubs", count: 5, kind: "Event", tag: null },
  ]

  it("offers what your calendars repeat, whichever they're from, and brings it in once", async () => {
    // "in your Google calendars", with its logo, for a Mac's; and Import pressed twice ended in an error
    undo.push(answer("calendar_repeats", () => ({ json: found })))
    undo.push(answer("repeats_import", () => done({ message: "Imported 2 repeats" })))
    const held = holdCommand("repeats_import")
    undo.push(held.restore)
    const { user } = await openFriday("/settings/repeating")
    const card = (await screen.findByText("2 repeating events in your calendars")).closest(".fr-well") as HTMLElement
    expect(card.innerHTML).not.toMatch(/google/i)
    sent.length = 0
    await user.click(screen.getByRole("button", { name: "Import all 2" }))
    const busy = (await screen.findByRole("button", { name: "Importing…" })) as HTMLButtonElement
    expect(busy.disabled).toBe(true)
    await user.click(busy)
    held.release()
    await screen.findByRole("button", { name: "Import all 2" })
    expect(sentAs("repeats_import")).toHaveLength(1)
    // a tag left as it's shown is sent all the same: a course's may not be there yet, and is made by being named
    expect(sentAs("repeats_import")[0]).toEqual({ repeats: [{ batch: "b1", area: "BIO 1010", kind: null }, { batch: "b2", area: null, kind: null }] })
  })

  it("No tag picked is said; one that had none leaves it to Friday", async () => {
    undo.push(answer("calendar_repeats", () => ({ json: found })))
    undo.push(answer("repeats_import", () => done({ message: "Imported 2 repeats" })))
    const { user } = await openFriday("/settings/repeating")
    await user.click(await screen.findByRole("button", { name: "Tag for Bio study group" }))
    await user.click(screen.getByRole("option", { name: "No tag" }))
    await user.click(screen.getByRole("button", { name: "Import all 2" }))
    expect((await waitForSent("repeats_import")).body).toEqual({ repeats: [{ batch: "b1", area: "", kind: null }, { batch: "b2", area: null, kind: null }] })
  })

  it("No tag picked in the Inbox is said too", async () => {
    undo.push(answer("calendar_repeats", () => ({ json: found })))
    undo.push(answer("repeats_import", () => done({ message: "Imported 1 repeat" })))
    const { user } = await openFriday("/inbox")
    await user.click((await screen.findAllByText("Bio study group"))[0])
    await user.click(await screen.findByRole("button", { name: "Tag for Bio study group" }))
    await user.click(screen.getByRole("option", { name: "No tag" }))
    await user.click(screen.getByRole("button", { name: "I go: plan around it" }))
    expect((await waitForSent("repeats_import")).body).toEqual({ repeats: [{ batch: "b1", area: "", kind: null }] })
  })

  it("Never picked for one that has no end sends nothing", async () => {
    // it was sent, and on a calendar Friday writes to it took off the end the calendar had
    const { user } = await openFriday("/settings/repeating")
    const ends = await screen.findByRole("button", { name: "Ends, CHEM 2090 Lab" })
    expect(ends.textContent).toContain("Never")
    sent.length = 0
    await user.click(ends)
    await user.click(screen.getByRole("option", { name: "Never" }))
    expect(screen.queryByRole("option", { name: "Never" })).toBeNull()
    expect(sentAs("series_end")).toEqual([])
  })
})

describe("a note about you", () => {
  it("forgotten is said so", async () => {
    // answered with "Friday will remember that"
    await friday.c("settings_set", { key: "notes", value: ["Quizzes are in class"] })
    const { user } = await openFriday("/rules")
    await user.click(await screen.findByRole("button", { name: "Forget: Quizzes are in class" }))
    expect(await screen.findByText("Note forgotten")).toBeTruthy()
    expect(screen.queryByText("Friday will remember that")).toBeNull()
  })
})

describe("Diagnose", () => {
  const problem = (n: number) => ({ at: `2026-11-0${n}T09:00`, where: "Reminders", what: `Trouble ${n}`, detail: `detail of ${n}` })

  it("a problem opened stays the one open when a newer one comes", async () => {
    let problems = [problem(2), problem(1), problem(1)] // two alike: each its own
    undo.push(answer("problems", () => ({ json: problems })))
    const { user, client } = await openFriday("/settings/advanced")
    const list = await screen.findByRole("list", { name: "What went wrong" })
    await user.click(await within(list).findByRole("button", { name: /Trouble 2/ }))
    expect(within(list).getByText("detail of 2")).toBeTruthy()
    problems = [problem(3), ...problems]
    await client.invalidateQueries({ queryKey: ["problems"] })
    await within(list).findByRole("button", { name: /Trouble 3/ })
    expect(within(list).getByText("detail of 2")).toBeTruthy()
    expect(within(list).queryByText("detail of 3")).toBeNull()
    await user.click(within(list).getAllByRole("button", { name: /Trouble 1/ })[1])
    expect(within(list).getAllByText("detail of 1")).toHaveLength(1)
  })

  it("says why the report couldn't be copied, and shows it to copy by hand", async () => {
    // the button did nothing and said nothing
    undo.push(answer("problems", () => ({ json: [problem(1)] })))
    undo.push(answer("diagnose", () => ({ status: 500, json: { message: "Friday's log can't be read" } })))
    const { user } = await openFriday("/settings/advanced")
    const copy = (await screen.findByRole("button", { name: "Copy for a bug report" })) as HTMLButtonElement
    await user.click(copy)
    expect(await screen.findByText("Friday's log can't be read")).toBeTruthy()
    expect(screen.queryByText("Copied: paste it into your report")).toBeNull()
    await waitFor(() => expect(copy.disabled).toBe(false))
    undo.pop()!()
    const write = vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new DOMException("no", "NotAllowedError"))
    undo.push(() => write.mockRestore())
    await user.click(copy)
    const box = (await screen.findByRole("textbox", { name: "The report" })) as HTMLTextAreaElement
    expect(box.value).toContain("Reminders: Trouble 1")
    expect(box.readOnly).toBe(true)
    expect(screen.getByText("Friday couldn't copy it here: copy it from this box.")).toBeTruthy()
  })
})

describe("Updates", () => {
  it("says nothing about this copy until Friday has answered, and says when it couldn't", async () => {
    // "This copy doesn't check for updates", "a build from here" for a moment, or for good when the question failed
    let status = 0
    const real = await friday.q("update_status")
    let release!: () => void
    const gate = new Promise<void>((go) => (release = go))
    const inner = window.fetch
    const slow = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input instanceof Request ? input.url : input)
      if (!url.includes("/api/q/update_status")) return inner(input, init)
      await gate
      return status ? new Response("{}", { status }) : new Response(JSON.stringify(real), { headers: { "content-type": "application/json" } })
    }) as typeof fetch
    window.fetch = slow
    globalThis.fetch = slow
    undo.push(() => {
      window.fetch = inner
      globalThis.fetch = inner
    })
    status = 500
    const { client } = await openFriday("/settings/updates")
    await screen.findByText("After updating")
    expect(screen.queryByText(/This copy doesn't check/)).toBeNull()
    expect(screen.queryByText(/^You have/)).toBeNull()
    release()
    expect(await screen.findByText("Friday couldn't be asked about updates. Reload the page to try again.")).toBeTruthy()
    expect(screen.queryByText(/This copy doesn't check/)).toBeNull()
    status = 0
    await client.invalidateQueries()
    expect(await screen.findByText(/This copy doesn't check for updates/)).toBeTruthy()
    expect(screen.getByText("You have a build from here")).toBeTruthy()
    expect(screen.queryByText(/couldn't be asked/)).toBeNull()
  })
})

describe("Phone and tokens", () => {
  const phone = (id: number) => ({ id, name: `Phone ${id}`, paired: "2026-11-09T09:00", last_used: null })
  const on = { on: true, address: "100.64.0.1", name: "mac.tail0000.ts.net", phones: [phone(1)] }
  const code = (minutes: number) => done({ svg: "<svg></svg>", minutes, url: "https://mac.tail0000.ts.net/pair?c=1" })

  it("a pairing code goes once a phone used it, or its minutes are over, and says which", async () => {
    let state: Settings = on
    let minutes = 10
    undo.push(answer("phone_status", () => ({ json: state })))
    undo.push(answer("phone_pair", () => code(minutes)))
    const { user, client } = await openFriday("/settings/phone")
    await user.click(await screen.findByRole("button", { name: "Pair a phone" }))
    await screen.findByRole("img", { name: "Pairing code to scan" })
    state = { ...on, phones: [] } // one removed isn't one paired
    await client.invalidateQueries({ queryKey: ["phone_status"] })
    await screen.findByText("No phone yet.")
    expect(screen.getByRole("img", { name: "Pairing code to scan" })).toBeTruthy()
    state = { ...on, phones: [phone(2)] }
    await client.invalidateQueries({ queryKey: ["phone_status"] })
    expect(await screen.findByText("That code paired Phone 2. Each code works once.")).toBeTruthy()
    expect(screen.queryByRole("img", { name: "Pairing code to scan" })).toBeNull()
    minutes = 0.02 // a second or so
    await user.click(screen.getByRole("button", { name: "Pair a phone" }))
    await screen.findByRole("img", { name: "Pairing code to scan" })
    expect(screen.queryByText(/That code/)).toBeNull()
    expect(await screen.findByText("That code has expired.")).toBeTruthy()
    expect(screen.queryByRole("img", { name: "Pairing code to scan" })).toBeNull()
    expect(screen.getByRole("button", { name: "Pair a phone" })).toBeTruthy()
  })

  it("no tokens is only that, and said once they've been asked for", async () => {
    // "Nothing outside this app can get in", with a phone paired, and while the list loaded
    let release!: () => void
    const gate = new Promise<void>((go) => (release = go))
    const inner = window.fetch
    const slow = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input instanceof Request ? input.url : input).includes("/api/q/tokens")) await gate
      return inner(input, init)
    }) as typeof fetch
    window.fetch = slow
    globalThis.fetch = slow
    undo.push(() => {
      window.fetch = inner
      globalThis.fetch = inner
    })
    await openFriday("/settings/tokens")
    await screen.findByText("Your tokens")
    expect(screen.queryByText(/^No tokens/)).toBeNull()
    release()
    expect(await screen.findByText("No tokens yet.")).toBeTruthy()
    expect(screen.queryByText(/Nothing outside this app/)).toBeNull()
  })
})

describe("Shortcuts", () => {
  it("Friday's put back take an open question with them, whose words can be read", async () => {
    const { user } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("button", { name: "Change 3 days" }))
    await user.keyboard("w")
    const question = screen.getByText("W is Week already: swap them, or pick another.")
    expect(question.style.color).toBe("var(--fr-warn)") // --fr-mark is for fills: too faint as words in the light
    await user.click(screen.getByRole("button", { name: "Put back Friday’s shortcuts" }))
    await waitForSent("settings_set")
    expect(screen.queryByText(/is Week already/)).toBeNull()
    const row = document.querySelector('[data-shortcut="three"]') as HTMLElement
    expect([...row.querySelectorAll("kbd")].map((k) => k.textContent)).toEqual(["3"])
    // and one waiting for its keys stops waiting
    await user.click(screen.getByRole("button", { name: "Change 3 days" }))
    await user.click(screen.getByRole("button", { name: "Put back Friday’s shortcuts" }))
    expect(screen.queryByText(/Press the new keys/)).toBeNull()
  })
})

describe("the settings page", () => {
  it("in a narrow window, brings the open section's name into the row", async () => {
    const scrolled: { text: string | null; how: unknown }[] = []
    const real = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = function (this: Element, how?: unknown) {
      scrolled.push({ text: this.textContent, how })
    }
    const page = (window as unknown as { happyDOM: { setViewport(v: { width: number; height: number }): void } }).happyDOM
    const size = { width: window.innerWidth, height: window.innerHeight }
    const resize = (to: typeof size) => act(() => (page.setViewport(to), void window.dispatchEvent(new Event("resize"))))
    undo.push(() => {
      Element.prototype.scrollIntoView = real
      resize(size)
    })
    const { user } = await openFriday("/settings/updates")
    scrolled.length = 0
    resize({ width: 390, height: 900 }) // once it's open: the sidebar and its Settings aren't there when it's this narrow
    const into = { inline: "center", block: "nearest" }
    await waitFor(() => expect(scrolled).toContainEqual({ text: "Updates", how: into }))
    scrolled.length = 0
    await user.click(screen.getByRole("link", { name: "Appearance" }))
    await waitFor(() => expect(scrolled).toContainEqual({ text: "Appearance", how: into }))
  })

  it("in a short window, its list of sections scrolls, and the Setup menu does and closes on Escape", async () => {
    // the grid's one row grew with the list, and cut off Updates and Advanced
    const { user } = await openFriday("/settings/shortcuts")
    const nav = document.querySelector('[data-tour="settings-nav"]') as HTMLElement
    expect(nav.style.overflowY).toBe("auto")
    expect(parseInt(nav.style.minHeight)).toBe(0)
    expect((nav.parentElement as HTMLElement).style.gridTemplateRows).toBe("minmax(0,1fr)")
    const button = screen.getByRole("button", { name: "Change a Setup answer" })
    await user.click(button)
    const menu = screen.getByRole("menu")
    expect(menu.style.overflowY).toBe("auto")
    expect(menu.style.maxHeight).not.toBe("")
    act(() => button.focus())
    await user.keyboard("{Escape}")
    expect(screen.queryByRole("menu")).toBeNull()
    expect(window.location.hash).toBe("#/settings/shortcuts")
  })
})

describe("Calendars", () => {
  const group = (name: string) => screen.findByRole("group", { name: `${name} on your calendar` })

  it("Hide is one change, with one Undo", async () => {
    // two saves, two toasts: Undo left it hidden and still kept clear, which nobody chose
    const before = await settings()
    const { user, client } = await openFriday("/settings/calendars")
    sent.length = 0
    await user.click(within(await group("Clubs")).getByRole("button", { name: "Hide" }))
    expect(await screen.findByText("Hidden until you switch it on under Show")).toBeTruthy()
    const toast = await screen.findByText("Clubs hidden")
    expect(screen.queryByText("Saved")).toBeNull()
    await waitFor(async () => expect((await settings()).busy.calendars.Clubs).toBe(false))
    await user.click(within(toast.parentElement as HTMLElement).getByRole("button", { name: "Undo" }))
    await waitFor(async () => {
      const now = await settings()
      expect([now.busy, now.calendar_look]).toEqual([before.busy, before.calendar_look])
    })
    await answered(client)
    // ⌘Z the same
    await user.click(within(await group("Clubs")).getByRole("button", { name: "Hide" }))
    await waitFor(async () => expect((await settings()).busy.calendars.Clubs).toBe(false))
    await screen.findAllByText("Clubs hidden")
    await user.keyboard("{Meta>}z{/Meta}")
    await waitFor(async () => {
      const now = await settings()
      expect([now.busy, now.calendar_look]).toEqual([before.busy, before.calendar_look])
    })
  })

  const RealRegExp = globalThis.RegExp
  /** A browser that can't read (?-i:…) (macOS 14's and 15's WebKit), as ours can. */
  function olderBrowser() {
    class Older extends RealRegExp {
      constructor(pattern: string | RegExp, flags?: string) {
        if (typeof pattern === "string" && pattern.includes("(?-i:")) throw new SyntaxError("Invalid regular expression: unrecognized character after (?")
        super(pattern, flags)
      }
      static [Symbol.hasInstance](x: unknown) {
        return x instanceof RealRegExp // a pattern written between slashes is one too
      }
    }
    globalThis.RegExp = Older as unknown as RegExpConstructor
    undo.push(() => (globalThis.RegExp = RealRegExp))
  }

  it("a pattern Friday came with, which this browser can't read, isn't broken and doesn't stop a change being saved", async () => {
    const { categories } = await settings()
    const { user, client } = await openFriday("/settings/calendars")
    await waitFor(() => expect(screen.getAllByRole("textbox", { name: "Category name" }).length).toBeGreaterThan(3))
    olderBrowser()
    const exam = screen.getByRole("textbox", { name: "Exam: always when its title has" }) as HTMLInputElement
    expect(exam.value).toContain("(?-i:")
    const travel = screen.getAllByRole("textbox", { name: "Category name" })[1]
    await user.type(travel, "s")
    expect(exam.style.boxShadow).toBe("")
    await user.type(exam, "|viva") // nor with your own words added to it
    expect(exam.style.boxShadow).toBe("")
    await user.click(screen.getByRole("button", { name: "Save categories" }))
    expect(((await waitForSent("settings_set")).body as { value: Settings }).value.categories[1].name).toBe("Travels")
    await answered(client)
    await friday.c("settings_set", { key: "categories", value: categories })
  })

  it("says beside Save what keeps it from saving, and marks where", async () => {
    // grayed out, with nothing marked for an empty name or the filter's pattern
    const { user } = await openFriday("/settings/calendars")
    await waitFor(() => expect(screen.getAllByRole("textbox", { name: "Category name" }).length).toBeGreaterThan(3))
    const save = () => screen.getByRole("button", { name: "Save categories" }) as HTMLButtonElement
    const name = screen.getAllByRole("textbox", { name: "Category name" })[1] as HTMLInputElement
    await user.clear(name)
    expect(save().disabled).toBe(true)
    expect(screen.getByText("A category needs a name.")).toBeTruthy()
    expect(name.style.boxShadow).toContain("--fr-due")
    await user.type(name, "Trips")
    expect(save().disabled).toBe(false)
    expect(name.style.boxShadow).toBe("")
    const add = screen.queryByRole("button", { name: "Add a filter" })
    if (add) await user.click(add)
    const filter = screen.getByRole("textbox", { name: "Filter pattern" }) as HTMLInputElement
    await user.type(filter, "(")
    expect(save().disabled).toBe(true)
    expect(screen.getByText("The filter’s pattern can’t be read.")).toBeTruthy()
    expect(filter.style.boxShadow).toContain("--fr-due")
    await user.type(filter, "x)")
    expect(save().disabled).toBe(false)
    await user.type(screen.getByRole("textbox", { name: "Trips: always when its title has" }), "(")
    expect(screen.getByText("The pattern of Trips can’t be read.")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Undo changes" }))
  })

  it("a pattern Friday can't read is refused in words, naming whose it is", async () => {
    // what this browser reads and Python doesn't: the server has the last word
    const { user } = await openFriday("/settings/calendars")
    await waitFor(() => expect(screen.getAllByRole("textbox", { name: "Category name" }).length).toBeGreaterThan(3))
    undo.push(answer("settings_set", () => refused("value", "value: categories: the pattern of Travel can't be read")))
    await user.type(screen.getAllByRole("textbox", { name: "Category name" })[2], "s")
    await user.click(screen.getByRole("button", { name: "Save categories" }))
    expect(await screen.findByText("The pattern of Travel can't be read")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Save categories" })).toBeTruthy() // what you typed is still there to correct
  })

})

describe("Google's own connection", () => {
  const ACCOUNT = { email: "aj452@cornell.edu", gmail: true, events: true, mail_error: null, tasks: false }
  const access: Settings = { state: "idle", message: null, url: null, account: null, client_file: true, calendar: true, gmail: true, events: true, accounts: [ACCOUNT] }
  /** Friday as your own, not the demo: Google's connection is offered. */
  const yourOwn = async () => {
    const status = await friday.q<Settings>("status")
    undo.push(answer("status", () => ({ json: { ...status, demo: false } })))
  }

  it("says where its calendars come from by its box's name", async () => {
    // "Settings → Integrations → More", which is nowhere
    await yourOwn()
    undo.push(answer("google_calendars", () => ({ json: [] })))
    undo.push(answer("google_connect_status", () => ({ json: access })))
    const { dialog } = await openIntegration(/^Google Calendar/, "Google Calendar")
    const words = await within(dialog).findByText(/^Google's calendars appear after the first sync/)
    expect(words.textContent).toContain("(Settings → Integrations → Google Calendar)")
  })

  it("signed in again, the account stops asking for it as its card does, until its calendars are read again", async () => {
    // the card said Connected and the account's row still "Google stopped letting Friday into this account"
    await yourOwn()
    const calendars = await friday.q<Settings[]>("google_calendars")
    undo.push(answer("google_calendars", () => ({ json: calendars.map((c) => (c.name === "Canvas" ? { ...c, error: "RefreshError: invalid_grant" } : c)) })))
    let state = "idle"
    undo.push(answer("google_connect_status", () => ({ json: { ...access, state } })))
    const { client, dialog } = await openIntegration(/^Google Calendar/, "Google Calendar")
    const stopped = /^Google stopped letting Friday into this account/
    expect(await within(dialog).findByText(stopped)).toBeTruthy()
    state = "waiting"
    await client.invalidateQueries()
    expect(within(dialog).getByText(stopped)).toBeTruthy() // not before it's done
    state = "connected"
    await client.invalidateQueries()
    await waitFor(() => expect(within(dialog).queryByText(stopped)).toBeNull())
  })
})

describe("Back up", () => {
  it("says how to restore one, step by step", async () => {
    // "copy it into Friday's data folder", where Friday never looks at a file of that name
    await openFriday("/settings/integrations")
    const well = (await screen.findByText("Back up")).closest(".fr-well")!
    await waitFor(() => expect(well.textContent).toMatch(/open its data folder \((~\/|\/)[^)]+\), move/)) // this server's own (24 Dec, the audit), not the Mac app's
    const words = well.textContent!
    for (const said of ["quit Friday", "move friday.db, friday.db-wal and friday.db-shm out", "put the backup there, named friday.db", "open Friday"]) expect(words).toContain(said)
    expect(words).not.toMatch(/copy it into/)
  })
})
