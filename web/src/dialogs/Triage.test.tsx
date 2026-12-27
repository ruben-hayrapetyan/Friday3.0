// @vitest-environment happy-dom
// What gives, Lighten, the brief and What changed, given what the server says (23 Dec, the audit): they say how late,
// never as hours of work; only what's still offered is applied, and said; and one that couldn't be read says so.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Schemas } from "@/api/client"
import { never, onePage, refused } from "@/test/onePage"
import { useShell } from "@/shell/ShellContext"
import { whatIf } from "@/whatif/store"
import { BriefDialog, ChangesDialog, LightenDialog, TriageDialog } from "./Dialogs"

beforeEach(() => whatIf.stop())
afterEach(() => {
  cleanup()
  whatIf.stop()
  whatIf.here(false)
  vi.restoreAllMocks()
})

type Triage = Schemas["TriageOut"]
const option = (action: string, saved: number, more: Partial<Schemas["TriageOption"]> = {}): Schemas["TriageOption"] =>
  ({ action, steps: [{ command: "edit", input: { id: action.length } }], late_hours_saved: saved, side_effects: [], skip_title: null, ...more }) as Schemas["TriageOption"]
const item = (item_id: number, title: string, hours: number, more: Partial<Schemas["LateItem"]> = {}) => ({ item_id, title, hours, due: "2026-12-24T17:00", planned: true, waiting: [], waits_for: null, ...more }) as Schemas["LateItem"]
const triage = (late: Record<string, number>, options: Schemas["TriageOption"][] = [], more: Partial<Triage> = {}) => ({ late, late_ids: Object.keys(late).map((_, i) => i + 1), late_items: Object.entries(late).map(([title, hours], i) => item(i + 1, title, hours)), slipping: [], options, events: [], ...more }) as Triage

/** What gives, open or closed by its button. */
function Page({ what }: { what: "triage" | "lighten" }) {
  const { dialog, setDialog } = useShell()
  const close = () => setDialog(null)
  return (
    <>
      <button onClick={() => setDialog("triage")}>Open</button>
      <button onClick={() => setDialog("brief")}>Open another window</button>
      {dialog === "brief" && <p>The other window</p>}
      {dialog === "triage" && (what === "triage" ? <TriageDialog onClose={close} /> : <LightenDialog start="2026-12-23" days={7} label="this week" planned={40} usual={30} late={0} onClose={close} />)}
    </>
  )
}
let id = 40
const change = () => ({ command_id: ++id, result: { message: "ok" }, generation: 1 })
async function open(answers: Record<string, unknown>, what: "triage" | "lighten" = "triage") {
  const page = onePage("2026-12-23", <Page what={what} />, { edit: change, skip: change, event_choice: change, event_going: change, undo: { command_id: null, result: {} }, ...answers })
  const user = userEvent.setup()
  await user.click(screen.getByRole("button", { name: "Open" }))
  return { ...page, user, sent: (name: string) => page.asked.filter((a) => a.name === name) }
}
const dialog = () => within(screen.getByRole("dialog"))
const button = (name: string | RegExp) => dialog().getByRole("button", { name })
const off = (name: string | RegExp) => button(name).hasAttribute("disabled")

describe("how late, in the words the rest of Friday uses", () => {
  it("one thing is named, as late as it is, whatever its length", async () => {
    await open({ triage: triage({ "Lab report": 45.5 }, [option("Move Club", 21.4), option("Wait on laundry", 0)]) })
    expect(await screen.findByText("Lab report won’t make it")).toBeTruthy()
    expect(dialog().getByText(/^Late now: Lab report \(2 days\)\. /)).toBeTruthy()
    expect(dialog().getByText("2 days late now")).toBeTruthy()
    expect(dialog().getByText("−21h 30m")).toBeTruthy()
    expect(screen.getByRole("dialog").textContent).not.toMatch(/\d h\b|of work/) // "45.5 h of work" for a 30-minute report
  })

  it("several are counted, and what's picked says what's left", async () => {
    const { user } = await open({ triage: triage({ "Lab report": 45.5, Essay: 3, "Problem set": 0.5 }, [option("Move Club", 21), option("Stay up later", 40)]) })
    expect(await screen.findByText("3 things won’t make it")).toBeTruthy()
    expect(dialog().getByText(/^Late now: Lab report \(2 days\), Essay \(3h\), Problem set \(30m\)\. /)).toBeTruthy()
    expect(dialog().getByText("2 days late in all")).toBeTruthy()
    await user.click(button(/^Move Club/))
    expect(dialog().getByText("1 day late after these")).toBeTruthy()
    await user.click(button(/^Stay up later/))
    expect(dialog().getByText("On time after these")).toBeTruthy()
  })
})

describe("whether any plan could do better", () => {
  const PROVEN = "No plan can make this less late. Something has to give."

  it("says so once it's proven", async () => {
    await open({ triage: triage({ "Lab report": 5 }, [option("Move Club", 3)], { no_less_late: true }) })
    expect(await screen.findByText(PROVEN)).toBeTruthy()
  })

  it("says nothing when it can't be told, or with nothing late", async () => {
    await open({ triage: triage({ "Lab report": 5 }, [option("Move Club", 3)]) })
    await screen.findByText("Lab report won’t make it")
    expect(dialog().queryByText(/No plan can/)).toBeNull()
    cleanup()
    await open({ triage: triage({}, [], { no_less_late: true }) })
    await screen.findByText("Everything fits")
    expect(dialog().queryByText(/No plan can/)).toBeNull()
  })
})

describe("everything late is there, and nothing fits that doesn't", () => {
  it("two of one title are two things", async () => {
    await open({ triage: triage({ Reading: 5 }, [option("Move Club", 3)], { late_ids: [1, 2], late_items: [item(1, "Reading", 2), item(2, "Reading", 3)] }) })
    expect(await screen.findByText("2 things won’t make it")).toBeTruthy()
    expect(dialog().getByText(/^Late now: Reading \(2h\), Reading \(3h\)\. /)).toBeTruthy()
    expect(dialog().getByText("5h late in all")).toBeTruthy()
  })

  it("work past a due that can slip is named, never “Everything fits”", async () => {
    await open({ triage: triage({}, [], { slipping: [item(4, "Laundry", 26)] }) })
    expect(await screen.findByText("Laundry is planned after it's due")).toBeTruthy()
    expect(dialog().getByText("Nothing that has to be on time is late, so nothing has to give.")).toBeTruthy()
    expect(dialog().queryByText(/Everything fits|Nothing is going late/)).toBeNull()
  })

  it("several are counted, with how each stands", async () => {
    await open({ triage: triage({}, [], { slipping: [item(4, "Laundry", 26), item(5, "Call Sam", 0, { planned: false, waits_for: "Laundry" })] }) })
    expect(await screen.findByText("2 to-dos past their due, 1 not planned")).toBeTruthy()
    const rows = dialog().getAllByRole("listitem").map((r) => r.textContent)
    expect(rows).toEqual([expect.stringMatching(/^Laundry.*planned about 1 day late$/), expect.stringMatching(/^Call Sam.*not planned · waits for Laundry$/)])
  })

  it("beside late work, they're said after it", async () => {
    await open({ triage: triage({ Essay: 9 }, [option("Move Club", 3)], { slipping: [item(4, "Laundry", 26)] }) })
    expect(await screen.findByText("Essay won’t make it")).toBeTruthy()
    expect(dialog().getByText("Also, Laundry is planned after it's due.")).toBeTruthy()
  })

  it("with neither, everything fits", async () => {
    await open({ triage: triage({}) })
    expect(await screen.findByText("Everything fits")).toBeTruthy()
    expect(dialog().getByText("Nothing is going late.")).toBeTruthy()
  })
})

describe("two options that read the same are two options", () => {
  const twins = () => [1, 2].map((id) => option("Skip Standup", id, { skip_title: "Standup", steps: [{ command: "skip", input: { id } }] as never }))
  it("one event skipped leaves the other to answer", async () => {
    const { user, sent } = await open({ triage: triage({ Essay: 9 }, twins()) })
    await user.click((await dialog().findAllByRole("button", { name: "Skip" }))[0])
    await waitFor(() => expect(sent("skip").map((s) => s.body)).toEqual([{ id: 1 }]))
    expect(dialog().getAllByRole("button", { name: "Skip" }).map((b) => b.hasAttribute("disabled"))).toEqual([true, false])
  })
  it("in Lighten too", async () => {
    const same = [1, 2].map((id) => ({ action: "Move Club", steps: [{ command: "edit", input: { id } }], hours_moved: 2, side_effects: [] }))
    const { user, sent } = await open({ lighten: { options: same } }, "lighten")
    await user.click((await dialog().findAllByRole("button", { name: /^Move Club/ }))[1])
    await user.click(button(/^Apply/))
    await waitFor(() => expect(sent("edit").map((s) => s.body)).toEqual([{ id: 2 }]))
  })
  it("one ticked is the only one applied", async () => {
    const same = [1, 2].map((id) => option("Move Club", id, { steps: [{ command: "edit", input: { id } }] as never }))
    const { user, sent } = await open({ triage: triage({ Essay: 9 }, same) })
    await user.click((await dialog().findAllByRole("button", { name: /^Move Club/ }))[1])
    await user.click(button(/^Apply/))
    await waitFor(() => expect(sent("edit").map((s) => s.body)).toEqual([{ id: 2 }]))
  })
})

describe("only what's still offered", () => {
  for (const what of ["triage", "lighten"] as const) {
    const answer = (...actions: string[]) => (what === "triage" ? { triage: triage({ Essay: 9 }, actions.map((a) => option(a, 3))) } : { lighten: { options: actions.map((a) => ({ action: a, steps: [{ command: "edit", input: { id: 1 } }], hours_moved: 2, side_effects: [] })) } })
    const key = what === "triage" ? ["triage"] : ["lighten", "2026-12-23", 7]

    it(`${what}: a pick that's gone isn't counted, applied or said`, async () => {
      const { user, client, sent } = await open(answer("Move Club", "Wait on laundry"), what)
      await user.click(await dialog().findByRole("button", { name: /^Move Club/ }))
      await user.click(button(/^Wait on laundry/))
      expect(button("Apply 2 changes")).toBeTruthy()
      act(() => void client.setQueryData(key, Object.values(answer("Wait on laundry", "Stay up later"))[0])) // worked out again
      await waitFor(() => expect(off(/^Apply/)).toBe(false))
      expect(button(/^Apply/).textContent?.trim()).toBe("Apply")
      await user.click(button(/^Apply/))
      expect(await screen.findByText("Wait on laundry")).toBeTruthy() // the toast: only that one
      expect(sent("edit")).toHaveLength(1)
    })

    it(`${what}: with every pick gone, there's nothing to apply`, async () => {
      const { user, client, sent } = await open(answer("Move Club"), what)
      await user.click(await dialog().findByRole("button", { name: /^Move Club/ }))
      act(() => void client.setQueryData(key, Object.values(answer("Stay up later"))[0]))
      await waitFor(() => expect(off(/^Apply/)).toBe(true))
      await user.click(button(/^Apply/))
      expect([screen.queryByText("Move Club"), sent("edit").length]).toEqual([null, 0])
    })

    it(`${what}: opened again, it works the answer out again before there's anything to pick`, async () => {
      let asked = 0
      const { user } = await open({ [what]: () => (asked++ ? never() : Object.values(answer("Move Club"))[0]) }, what)
      await dialog().findByRole("button", { name: /^Move Club/ })
      await user.click(button("Cancel"))
      await user.click(screen.getByRole("button", { name: "Open" }))
      expect(dialog().getByText(/^(Trying options…|Trying what could move…)$/)).toBeTruthy()
      expect(dialog().queryByRole("button", { name: /^Move Club/ })).toBeNull() // the old answer's, ready to tick
      expect(off(/^Apply/)).toBe(true)
    })

    it(`${what}: a pick says it's picked to a screen reader`, async () => {
      const { user } = await open(answer("Move Club"), what)
      const row = await dialog().findByRole("button", { name: /^Move Club/ })
      expect(row.getAttribute("aria-pressed")).toBe("false")
      await user.click(row)
      expect(row.getAttribute("aria-pressed")).toBe("true")
    })
  }
})

describe("in What if", () => {
  it("what's applied is tried, and its Undo takes it out", async () => {
    const { user, sent } = await open({ triage: triage({ Essay: 9 }, [option("Move Club", 3)]) })
    act(() => (whatIf.start(), whatIf.here(true)))
    await user.click(await dialog().findByRole("button", { name: /^Move Club/ }))
    await user.click(button(/^Apply/))
    expect(await screen.findByText("In What if: Move Club")).toBeTruthy()
    expect(whatIf.get().changes).toHaveLength(1)
    await user.click(screen.getByRole("button", { name: "Undo" }))
    await waitFor(() => expect(whatIf.get().changes).toEqual([]))
    expect([...sent("edit"), ...sent("undo")]).toEqual([])
  })

  it("so is an event skipped on its row", async () => {
    const { user } = await open({ triage: triage({ Essay: 9 }, [option("Skip Club", 3, { skip_title: "Club", steps: [{ command: "skip", input: { id: 7 } }] })]) })
    act(() => (whatIf.start(), whatIf.here(true)))
    await user.click(await dialog().findByRole("button", { name: "Skip" }))
    expect(await screen.findByText(/^In What if: Skip Club/)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Undo" }))
    await waitFor(() => expect(whatIf.get().changes).toEqual([]))
  })
})

describe("couldn't be read", () => {
  it("what gives says so, and tries again; never that everything fits", async () => {
    let up = false
    const { user } = await open({ triage: () => (up ? triage({ Essay: 9 }, [option("Move Club", 3)]) : refused("Something went wrong", 500)) })
    expect(await screen.findByText("Couldn’t work out what could give")).toBeTruthy()
    expect(dialog().getByText("Something went wrong")).toBeTruthy()
    expect(dialog().queryByText(/Everything fits|Nothing is going late/)).toBeNull()
    up = true
    await user.click(button("Try again"))
    expect(await screen.findByText("Essay won’t make it")).toBeTruthy()
  })

  it("what changed says there's no plan only when that's what Friday says", async () => {
    const page = onePage("2026-12-23", <ChangesDialog onClose={() => {}} />, { changes: new Response(JSON.stringify({ field: "plan", message: "there's no plan yet; run `replan`" }), { status: 422 }) })
    expect(await screen.findByText(/^Friday hasn’t made a plan yet/)).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull()
    page.unmount()
    let up = false
    onePage("2026-12-23", <ChangesDialog onClose={() => {}} />, { changes: () => (up ? { inputs: [], moved: [], late: [], notices: [] } : refused("Something went wrong", 500)) })
    expect(await screen.findByText("Something went wrong")).toBeTruthy()
    expect(screen.queryByText(/hasn’t made a plan yet/)).toBeNull()
    up = true
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }))
    await waitFor(() => expect(screen.queryByText("Something went wrong")).toBeNull())
  })

  it("the brief says it's being worked out, and when it couldn't be, with no empty headings", async () => {
    const page = onePage("2026-12-23", <BriefDialog onClose={() => {}} />, { brief: never })
    expect(await screen.findByText("Working out your day…")).toBeTruthy()
    expect(screen.queryByText("What matters today")).toBeNull()
    page.unmount()
    let up = false
    const brief = { summary: "2 h of work planned", rocks: [], fixed: [], alerts: [], pace: null, sleep: null, vacation: null, text: "" }
    onePage("2026-12-23", <BriefDialog onClose={() => {}} />, { brief: () => (up ? brief : refused("Something went wrong", 500)) })
    expect(await screen.findByText("Something went wrong")).toBeTruthy()
    expect(screen.queryByText("Fixed today")).toBeNull()
    up = true
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }))
    expect(await screen.findByText("2 h of work planned")).toBeTruthy()
    expect(screen.getByText("What matters today")).toBeTruthy()
  })
})

describe("picking an event to work through", () => {
  const EVENTS = [{ id: 7, title: "Club", start: "2026-12-24T18:00", end: "2026-12-24T19:00" }]

  it("refused, it goes back to what it was, to press again", async () => {
    const { user } = await open({ triage: triage({ Essay: 9 }, [], { events: EVENTS }), event_choice: refused("That event has gone by") })
    await user.click(await dialog().findByRole("button", { name: "Pick an event to work through…" }))
    await user.click(button("Work through"))
    expect(await screen.findByText("That event has gone by")).toBeTruthy()
    await waitFor(() => expect(off("Work through")).toBe(false))
  })

  it("answered, the options are worked out again after it, not before", async () => {
    const order: string[] = []
    const { user } = await open({
      triage: () => (order.push("triage"), triage({ Essay: 9 }, [], { events: EVENTS })),
      event_choice: async () => (await new Promise((r) => setTimeout(r, 50)), order.push("event_choice"), change()),
    })
    await user.click(await dialog().findByRole("button", { name: "Pick an event to work through…" }))
    await user.click(button("Work through"))
    await waitFor(() => expect(order.at(-1)).toBe("triage"))
    await waitFor(() => expect(order.slice(0, 3)).toEqual(["triage", "event_choice", "triage"]))
  })
})

// 24 Dec, the audit
describe("Going, on an event you could skip", () => {
  const CLUB = triage({ Essay: 9 }, [option("Skip Club", 3, { skip_title: "Club", steps: [{ command: "skip", input: { id: 7 } }] as never })])

  it("is taken back by its Undo, as Skip is", async () => {
    const { user, sent } = await open({ triage: CLUB })
    await user.click(await dialog().findByRole("button", { name: "Going" }))
    await waitFor(() => expect(sent("event_going").map((s) => s.body)).toEqual([{ title: "Club" }]))
    await user.click(await screen.findByRole("button", { name: "Undo" }))
    await waitFor(() => expect(sent("undo")).toHaveLength(1))
    await waitFor(() => expect(off("Going")).toBe(false))
    expect(button("Going").getAttribute("aria-pressed")).toBe("false")
  })

  it("says when it's offered again, which it is for work that can't be done late", async () => {
    const { user } = await open({ triage: CLUB })
    await user.click(await dialog().findByRole("button", { name: "Going" }))
    expect(dialog().getByText("You’re going: only suggested again for work that can’t be done late")).toBeTruthy()
    expect(button("Going").getAttribute("title")).toMatch(/only suggested again for work that can’t be done late/)
    expect(await screen.findByText(/^You’re going to Club: only suggested again for work that can’t be done late/)).toBeTruthy()
    expect(document.body.innerHTML).not.toMatch(/[Ww]on’t suggest skipping|stops suggesting/)
  })

  it("refused, it's yours to press again", async () => {
    const { user } = await open({ triage: CLUB, event_going: refused("No event called that") })
    await user.click(await dialog().findByRole("button", { name: "Going" }))
    expect(await screen.findByText("No event called that")).toBeTruthy()
    await waitFor(() => expect(off("Going")).toBe(false))
  })

  it("in What if it's tried, and Undo takes it out", async () => {
    const { user, sent } = await open({ triage: CLUB })
    act(() => (whatIf.start(), whatIf.here(true)))
    await user.click(await dialog().findByRole("button", { name: "Going" }))
    await user.click(await screen.findByRole("button", { name: "Undo" }))
    await waitFor(() => expect(off("Going")).toBe(false))
    expect([whatIf.get().changes.length, sent("event_going").length - sent("undo").length]).toEqual([0, 0])
  })
})

describe("an event picked to work through, undone", () => {
  const EVENTS = [7, 8].map((id) => ({ id, title: `Club ${id}`, start: "2026-12-24T18:00", end: "2026-12-24T19:00" }))

  it("is there to press again", async () => {
    const { user, sent } = await open({ triage: triage({ Essay: 9 }, [], { events: EVENTS }) })
    await user.click(await dialog().findByRole("button", { name: "Pick an event to work through…" }))
    await user.click(dialog().getAllByRole("button", { name: "Work through" })[0])
    expect(await dialog().findByRole("button", { name: "Working through it" })).toBeTruthy()
    await user.click(await screen.findByRole("button", { name: "Undo" }))
    await waitFor(() => expect(dialog().getAllByRole("button", { name: "Work through" })).toHaveLength(2))
    expect(sent("event_choice").map((s) => s.body)).toEqual([{ id: 7, choice: "through" }])
  })
})

describe("opened again when it can't be worked out", () => {
  for (const what of ["triage", "lighten"] as const) {
    it(`${what}: shows that, not the last time's options to tick`, async () => {
      let asked = 0
      const first = what === "triage" ? triage({ Essay: 9 }, [option("Move Club", 3)]) : { options: [{ action: "Move Club", steps: [{ command: "edit", input: { id: 1 } }], hours_moved: 2, side_effects: [] }] }
      const { user } = await open({ [what]: () => (asked++ ? refused("Friday is restarting", 500) : first) }, what)
      await dialog().findByRole("button", { name: /^Move Club/ })
      await user.click(button("Cancel"))
      await user.click(screen.getByRole("button", { name: "Open" }))
      expect(await dialog().findByText("Friday is restarting")).toBeTruthy()
      expect(dialog().queryByRole("button", { name: /^Move Club/ })).toBeNull()
      expect(off(/^Apply/)).toBe(true)
    })

    it(`${what}: the answer in front of you stays when it can't be worked out again`, async () => {
      let asked = 0
      const first = what === "triage" ? triage({ Essay: 9 }, [option("Move Club", 3)]) : { options: [{ action: "Move Club", steps: [{ command: "edit", input: { id: 1 } }], hours_moved: 2, side_effects: [] }] }
      const { client } = await open({ [what]: () => (asked++ ? refused("Friday is restarting", 500) : first) }, what)
      await dialog().findByRole("button", { name: /^Move Club/ })
      await act(async () => void (await client.invalidateQueries({ queryKey: [what] })))
      expect(await dialog().findByText("Friday is restarting")).toBeTruthy()
      expect(dialog().getByRole("button", { name: /^Move Club/ })).toBeTruthy()
    })
  }
})

describe("two options that set the same thing", () => {
  const due = (days: number, saved: number, id = 1) => option(`Move Report ${id}'s due ${days} later`, saved, { steps: [{ command: "edit", input: { id, due: `2026-12-2${days}T17:00` } }] as never })

  it("are one or the other: ticking one unticks the one it would undo", async () => {
    const { user, sent } = await open({ triage: triage({ "Report 1": 27 }, [due(3, 27), due(1, 24), due(2, 1, 5), option("Stay up later", 2, { steps: [{ command: "sleep_night", input: { date: "2026-12-24" } }] as never })]) })
    await user.click(await dialog().findByRole("button", { name: /^Move Report 1's due 3/ }))
    await user.click(button(/^Move Report 5's due 2/)) // another thing's
    await user.click(button(/^Stay up later/))
    await user.click(button(/^Move Report 1's due 1/))
    const on = (name: RegExp) => button(name).getAttribute("aria-pressed")
    expect([on(/^Move Report 1's due 3/), on(/^Move Report 1's due 1/), on(/^Move Report 5's due 2/), on(/^Stay up later/)]).toEqual(["false", "true", "true", "true"])
    await user.click(button(/^Move Report 1's due 3/))
    await user.click(button(/^Stay up later/))
    await user.click(button(/^Apply/))
    await waitFor(() => expect(sent("edit").map((s) => s.body)).toEqual([{ id: 1, due: "2026-12-23T17:00" }, { id: 5, due: "2026-12-22T17:00" }]))
  })

  it("don't clash when they change different things about one to-do", async () => {
    const longer = option("Make Report 1 shorter", 3, { steps: [{ command: "edit", input: { id: 1, duration_min: 30 } }] as never })
    const { user } = await open({ triage: triage({ "Report 1": 27 }, [due(3, 20), longer]) })
    await user.click(await dialog().findByRole("button", { name: /^Move Report 1's due 3/ }))
    await user.click(button(/^Make Report 1 shorter/))
    expect(button("Apply 2 changes")).toBeTruthy()
  })
})

describe("applied after it was closed", () => {
  for (const what of ["triage", "lighten"] as const) {
    it(`${what}: leaves the window you opened since, and still says what it did`, async () => {
      let go!: (x: unknown) => void
      const first = what === "triage" ? triage({ Essay: 9 }, [option("Move Club", 3)]) : { options: [{ action: "Move Club", steps: [{ command: "edit", input: { id: 1 } }], hours_moved: 2, side_effects: [] }] }
      const { user } = await open({ [what]: first, edit: () => new Promise((r) => (go = r)) }, what)
      await user.click(await dialog().findByRole("button", { name: /^Move Club/ }))
      await user.click(button(/^Apply/))
      await user.keyboard("{Escape}")
      await user.click(screen.getByRole("button", { name: "Open another window" }))
      await act(async () => go(change()))
      expect(await screen.findByText("Move Club")).toBeTruthy() // the toast
      expect(screen.getByText("The other window")).toBeTruthy()
    })
  }
})
