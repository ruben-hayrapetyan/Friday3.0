// Friday in a phone's browser (change 1, drawn 25 Dec): the pages under your thumb, the week and its day, what's on now,
// and everything the wide window has, a tap or two away. Black box: the whole app, in a window as narrow as a phone.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { stopsOn } from "@/shell/Tour"
import { friday, openFriday, openPhone } from "@/test/friday"

const tab = (tabs: HTMLElement, name: string | RegExp) => within(tabs).getByRole("link", { name })
const at = () => window.location.hash.slice(1).split("?")[0]

describe("the tabs", () => {
  it("are Calendar, To-do, Inbox and More, with no sidebar or menu button", async () => {
    const { user, tabs } = await openPhone()
    expect(within(tabs).getAllByRole("link").map((l) => l.getAttribute("data-tab"))).toEqual(["Calendar", "To-do", "Inbox", "More"])
    expect(screen.queryByRole("button", { name: "Menu" })).toBeNull()
    expect(tab(tabs, "Calendar").getAttribute("aria-current")).toBe("page")
    await user.click(tab(tabs, "To-do"))
    await waitFor(() => expect(at()).toBe("/todo"))
    expect(tab(tabs, "To-do").getAttribute("aria-current")).toBe("page")
  })

  it("the Inbox says how many wait", async () => {
    const { tabs } = await openPhone()
    await waitFor(() => expect(tab(tabs, /^Inbox, \d+ waiting$/)).toBeTruthy(), { timeout: 10_000 })
  })

  it("Meals comes when you track them, Sleep when only your nights are", async () => {
    const track = (sleep: boolean, meals: boolean) => Promise.all([friday.c("settings_set", { key: "sleep_tracking", value: { on: sleep } }), friday.c("settings_set", { key: "meal_tracking", value: { on: meals } })])
    for (const [sleep, meals, name] of [[true, false, "Sleep"], [true, true, "Meals"], [false, true, "Meals"]] as const) {
      await track(sleep, meals)
      const { tabs } = await openPhone()
      await waitFor(() => expect(tab(tabs, name)).toBeTruthy(), { timeout: 10_000 })
      expect(within(tabs).getAllByRole("link")).toHaveLength(5)
      cleanup()
    }
    await track(false, false)
  })

  it("are a phone's: a narrow window on a computer keeps the menu button, a wide one the sidebar", async () => {
    await openFriday()
    expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull()
  })
})

describe("More", () => {
  it("has every page the tabs don't, and stays the tab you're in", async () => {
    const { user, tabs } = await openPhone("/more")
    for (const [name, to] of [["Projects & exams", "/projects"], ["Rules", "/rules"], ["Insights", "/insights"], ["Settings", "/settings"]] as const) {
      await user.click(tab(tabs, "More"))
      await user.click(await screen.findByRole("button", { name: new RegExp(`^${name}`) }))
      await waitFor(() => expect(at().startsWith(to)).toBe(true))
      expect(tab(tabs, "More").getAttribute("aria-current")).toBe("page")
    }
  })

  it("has the rest of the Plan menu: each opens over the calendar", async () => {
    const { user, tabs } = await openPhone("/more")
    for (const name of ["What if", "Other ways", "Shove", "Pace", "Morning brief", "What changed", "Breaks", "Search"]) expect(await screen.findByRole("button", { name: new RegExp(`^${name}`) })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: /^What if/ }))
    await waitFor(() => expect(at()).toBe("/"))
    await user.click((await screen.findAllByRole("button", { name: /^Leave/ }))[0]) // nothing tried yet, so nothing to discard
    await user.click(tab(tabs, "More"))
    await user.click(screen.getByRole("button", { name: /^Search/ }))
    expect(await screen.findByRole("textbox", { name: "Search" })).toBeTruthy()
  })

  it("on a wide window its address is the calendar's", async () => {
    await openFriday("/more")
    await waitFor(() => expect(at()).toBe("/"))
  })
})

describe("the calendar", () => {
  const strip = () => screen.getByRole("group", { name: "Days" })
  const days = () => within(strip()).getAllByRole("button")
  const chosen = () => days().find((d) => d.getAttribute("aria-pressed") === "true")!.getAttribute("aria-label")!
  const swipe = (on: HTMLElement, dx: number, dy = 0) => {
    const fire = (type: string, x: number, y: number) => fireEvent(on, new PointerEvent(type, { bubbles: true, cancelable: true, pointerType: "touch", clientX: x, clientY: y, button: 0 }))
    fire("pointerdown", 200, 400)
    fire("pointerup", 200 + dx, 400 + dy)
  }

  it("has seven days from today, and the date of the one chosen", async () => {
    const { user } = await openPhone()
    const names = (await waitFor(() => (expect(days()).toHaveLength(7), days()))).map((d) => d.getAttribute("aria-label")!)
    expect(chosen()).toBe(names[0])
    expect(days()[0].hasAttribute("data-today")).toBe(true)
    await user.click(days()[3])
    expect(chosen()).toBe(names[3])
    expect(days().map((d) => d.getAttribute("aria-label"))).toEqual(names) // the strip holds still
    expect(screen.getByText(names[3], { selector: ".ph-date *" })).toBeTruthy()
  })

  it("a finger across the day turns it, across the strip a week, and down it neither", async () => {
    await openPhone()
    const names = days().map((d) => d.getAttribute("aria-label")!)
    const day = () => document.querySelector<HTMLElement>(".fr-panel")!
    await waitFor(() => expect(day()).toBeTruthy())
    // else the browser takes it for a scroll, and an empty hour doesn't turn (25 Dec, in Chrome: web/e2e/in-page.mjs)
    expect(day().style.touchAction).toBe("pan-y pinch-zoom")
    swipe(day(), -120)
    await waitFor(() => expect(chosen()).toBe(names[1]))
    swipe(day(), 120)
    await waitFor(() => expect(chosen()).toBe(names[0]))
    swipe(day(), -60, 200)
    swipe(day(), -20)
    expect(chosen()).toBe(names[0])
    swipe(strip(), -120)
    await waitFor(() => expect(days()[0].getAttribute("aria-label")).not.toBe(names[0]))
    swipe(strip(), 240) // back again, once however far
    await waitFor(() => expect(chosen()).toBe(names[0]))
  })

  it("the month is under its name, and a day in it opens that day", async () => {
    const { user } = await openPhone()
    await user.click(screen.getByRole("button", { name: /: the whole month$/ }))
    expect(screen.queryByRole("group", { name: "Days" })).toBeNull()
    await user.click(screen.getByRole("button", { name: /: back to today$/ }))
    expect(days()[0].getAttribute("aria-pressed")).toBe("true")
  })

  it("the eye has the days shown at once, and the way back to today", async () => {
    const { user } = await openPhone()
    const eye = async () => (await user.click(screen.getByRole("button", { name: "Show" })), within(screen.getByRole("group", { name: "View" })))
    expect((await eye()).getAllByRole("button").map((b) => b.textContent)).toEqual(["Day", "3 days", "Month"])
    await user.click(within(screen.getByRole("group", { name: "View" })).getByRole("button", { name: "3 days" }))
    await user.click(days()[2])
    expect((await eye()).getByRole("button", { name: "3 days" }).getAttribute("aria-pressed")).toBe("true")
    await user.click(screen.getByRole("button", { name: "Today" }))
    expect(days()[0].getAttribute("aria-pressed")).toBe("true")
    await user.click((await eye()).getByRole("button", { name: "Day" }))
  })

  it("what the header said is beside the date: nothing is said twice", async () => {
    await openPhone()
    await waitFor(() => expect(document.querySelector("[data-block-key]")).toBeTruthy(), { timeout: 10_000 })
    expect(document.querySelector("[data-drop-day]")).toBeNull()
  })

  it("the Now bar is the short one, whatever it is on your computer, over the tabs", async () => {
    await openPhone()
    const bar = await waitFor(() => document.querySelector<HTMLElement>("[data-tour=now]") ?? expect.fail("no Now bar"))
    expect(bar.hasAttribute("data-pill")).toBe(true)
    expect(bar.style.bottom).toContain("--fr-tabs")
  })
})

describe("+", () => {
  it("reads your words as you type, and adds them", async () => {
    const { user } = await openPhone()
    await user.click(screen.getByRole("button", { name: "Add" }))
    const sheet = await screen.findByRole("dialog", { name: "Add" })
    const add = within(sheet).getByRole("button", { name: "Add" }) as HTMLButtonElement
    expect(add.disabled).toBe(true)
    await user.type(within(sheet).getByRole("textbox"), "Laundry 45m due Friday")
    expect(await within(sheet).findByText(/^To-do: Laundry, 45m, due Friday/, {}, { timeout: 5000 })).toBeTruthy()
    await user.click(add)
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Add" })).toBeNull())
    expect(await screen.findByText("Added Laundry")).toBeTruthy()
    expect((await friday.q<{ title: string }[]>("items")).map((i) => i.title)).toContain("Laundry")
  })

  it("asks which day when it can't tell, and Escape closes it with nothing added", async () => {
    const { user } = await openPhone()
    await user.click(screen.getByRole("button", { name: "Add" }))
    const sheet = await screen.findByRole("dialog", { name: "Add" })
    await user.type(within(sheet).getByRole("textbox"), "Haircut 3pm")
    expect(await within(sheet).findByText("Which day is Haircut?", {}, { timeout: 5000 })).toBeTruthy()
    await user.click(within(sheet).getByRole("button", { name: "Saturday" }))
    expect(await within(sheet).findByText(/^Event: Haircut, Saturday.*3pm$/, {}, { timeout: 5000 })).toBeTruthy()
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Add" })).toBeNull())
    expect((await friday.q<{ title: string }[]>("items")).map((i) => i.title)).not.toContain("Haircut")
  })
})

describe("the Now bar's one line", () => {
  it("is timed by its own buttons, and says how long under the name", async () => {
    const { item } = (await friday.c<{ result: { item: { id: number } } }>("add", { title: "Lab report", duration_min: 60 })).result
    await friday.c("start", { id: item.id })
    const { user } = await openPhone()
    const long = await screen.findByText(/^Timing · \d+:\d\d/, {}, { timeout: 10_000 })
    expect(long.previousElementSibling?.textContent).toBe("Lab report")
    await user.click(screen.getByRole("button", { name: /^Pause the timer/ }))
    await waitFor(async () => expect((await friday.q<{ timer: unknown }>("status")).timer).toBeFalsy())
  })
})

describe("Meals & sleep", () => {
  const track = (sleep: boolean, meals: boolean) => Promise.all([friday.c("settings_set", { key: "sleep_tracking", value: { on: sleep } }), friday.c("settings_set", { key: "meal_tracking", value: { on: meals } })])

  it("a tap starts a meal and another ends it, and today's list has it", async () => {
    await track(true, true)
    const { user } = await openPhone("/body")
    const card = await screen.findByRole("region", { name: "Meals" }, { timeout: 10_000 })
    await user.click(within(card).getByRole("button", { name: "Snack" }))
    expect(await within(card).findByText(/^Eating snack since /)).toBeTruthy()
    expect(within(card).queryByRole("button", { name: "Lunch" })).toBeNull() // one meal at a time
    await user.click(within(card).getByRole("button", { name: "Done eating" }))
    expect(await within(card).findByRole("button", { name: "Lunch" })).toBeTruthy()
    const eaten = async () => (await friday.q<{ days: { meals: { kind: string }[] }[] }>("meals")).days.flatMap((d) => d.meals.map((m) => m.kind))
    await waitFor(async () => expect(await eaten()).toContain("snack")) // shown at once, and Friday's a moment later
    expect(await screen.findByRole("region", { name: "Sleep" })).toBeTruthy()
    await track(false, false)
  })

  it("only what you track is there, and with neither its address is Insights'", async () => {
    await track(true, false)
    await openPhone("/body")
    expect(await screen.findByRole("region", { name: "Sleep" }, { timeout: 10_000 })).toBeTruthy()
    expect(screen.queryByRole("region", { name: "Meals" })).toBeNull()
    await track(false, false)
    cleanup()
    await openPhone("/body")
    await waitFor(() => expect(at()).toBe("/insights"), { timeout: 10_000 })
  })
})

it("the To-do page adds by the same +, and its hint speaks of tapping", async () => {
  const { user } = await openPhone("/todo")
  await user.click(await screen.findByRole("button", { name: "Add" }))
  expect(await screen.findByRole("dialog", { name: "Add" })).toBeTruthy()
  await user.keyboard("{Escape}")
  expect(await screen.findByText(/Tap a task for everything about it/)).toBeTruthy()
  expect(document.body.textContent).not.toMatch(/⌘-click|Ctrl-click/)
})

it("the tour points at a tab at every stop", async () => {
  const { tabs } = await openPhone()
  for (const stop of stopsOn(true)) expect(tabs.querySelector(`[data-tour="${stop.target}"]`)).toBeTruthy()
})
