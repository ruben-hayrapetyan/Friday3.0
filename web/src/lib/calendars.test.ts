import { describe, expect, it } from "vitest"
import { categoryPaint, newEventTargets } from "./calendars"

// Your calendars on 27 Oct, in part: Gmail read through the Mac, Cornell through Google.
const google = [
  { id: "you@gmail.com", name: "you@gmail.com", writable: true, on: false, account: "you@gmail.com" },
  { id: "student@school.edu", name: "student@school.edu", writable: true, on: true, account: "student@school.edu" },
  { id: "family@group", name: "Family", writable: true, on: false, account: "you@gmail.com" },
  { id: "holidays@group", name: "Holidays in United States", writable: false, on: false },
]
const mac = [
  { id: "MAC-GMAIL", name: "you@gmail.com", writable: true, on: true, account: "Google" },
  { id: "MAC-FAMILY-G", name: "Family (Google)", writable: true, on: false, account: "Google" },
  { id: "MAC-HOME", name: "Home", writable: true, on: false, account: "iCloud" },
  { id: "MAC-BDAY", name: "Birthdays", writable: false, on: false },
]

describe("the calendars a new event can go to", () => {
  const targets = newEventTargets(google, mac)
  const byName = (name: string) => targets.filter((t) => t.name.startsWith(name))

  it("your Gmail calendar, read through the Mac, is offered once, through the Mac (27 Oct)", () => {
    expect(byName("you@gmail.com")).toEqual([expect.objectContaining({ id: "MAC-GMAIL", via: "mac" })])
  })

  it("one read through Google goes through Google", () => {
    expect(byName("student@school.edu")).toEqual([expect.objectContaining({ id: "student@school.edu", via: "google" })])
  })

  it("one on both and read through neither goes through Google, which needs no Mac app", () => {
    expect(byName("Family")).toEqual([expect.objectContaining({ id: "family@group", via: "google" })])
  })

  it("a Mac-only calendar is offered, and none that can't be changed", () => {
    expect(byName("Home")).toEqual([expect.objectContaining({ id: "MAC-HOME", via: "mac" })])
    expect(targets.some((t) => t.name.startsWith("Holidays") || t.name === "Birthdays")).toBe(false)
  })
})

// 23 Dec, the audit: of "Calendar" in iCloud and "Calendar" in Exchange only the first was listed, so nothing could be
// put on the other, and an event already there couldn't be moved
describe("two different calendars with one name are both listed", () => {
  const cal = (id: string, name: string, account: string | null, on = true) => ({ id, name, account, on, writable: true })
  const ids = (g: ReturnType<typeof cal>[], m: ReturnType<typeof cal>[]) => newEventTargets(g, m).map((t) => t.id)
  it("two of the Mac's, in two accounts or in one", () => {
    expect(ids([], [cal("A", "Calendar (iCloud)", "iCloud"), cal("B", "Calendar (Exchange)", "Exchange")])).toEqual(["A", "B"])
    expect(ids([], [cal("A", "Home (iCloud)", "iCloud"), cal("B", "Home (On My Mac)", "On My Mac", false)])).toEqual(["A", "B"])
    expect(ids([], [cal("A", "Work (iCloud)", "iCloud"), cal("B", "Work (iCloud) 2", "iCloud")])).toEqual(["A", "B"])
  })
  it("Google's Work and an iCloud Work are two calendars, whichever Friday reads", () => {
    for (const [g, m] of [[true, true], [true, false], [false, true], [false, false]])
      expect(ids([cal("G", "Work", "you@gmail.com", g)], [cal("M", "Work", "iCloud", m)])).toEqual(["G", "M"])
  })
  it("each says its account, so they can be told apart", () => {
    const listed = newEventTargets([cal("G", "Work", "you@gmail.com")], [cal("M", "Work", "iCloud")])
    expect(listed.map((t) => t.account)).toEqual(["you@gmail.com", "iCloud"])
  })
  it("one seen both ways is one, by the name Google's account has on the Mac", () => {
    expect(ids([cal("G", "Work", "you@gmail.com")], [cal("M", "Work", "Google")])).toEqual(["G"])
    expect(ids([cal("G", "Work", "you@gmail.com", false)], [cal("M", "Work", "You@gmail.com")])).toEqual(["M"])
  })
  it("one of Google's stands for one of the Mac's, not for two", () => {
    const mac = [cal("M1", "Family (Google)", "Google"), cal("M2", "Family (Google) 2", "Google")]
    expect(ids([cal("G", "Family", "you@gmail.com")], mac)).toEqual(["G", "M2"])
  })
})

// 24 Dec, the audit: with a "Work" in two Google accounts, both on the Mac too, the menu had three entries for the two:
// Friday names the second account's by its address, which was read as another name
describe("two Google accounts that each have a Work, both on the Mac too", () => {
  const cal = (id: string, name: string, account: string, on: boolean) => ({ id, name, account, on, writable: true })
  // the names Friday gives them (commands/fetching.py named, commands/mac.py source_names)
  const ga = (on: boolean) => cal("Ga", "Work", "a@x.com", on)
  const gb = (on: boolean) => cal("Gb", "Work (b@x.com)", "b@x.com", on)
  const ma = (on: boolean) => cal("Ma", "Work (a@x.com)", "a@x.com", on)
  const mb = (on: boolean) => cal("Mb", "Work (b@x.com)", "b@x.com", on)
  const ways: [string, boolean, boolean][] = [["the Mac", false, true], ["Google", true, false], ["neither", false, false]]
  for (const [wayA, aGoogle, aMac] of ways)
    for (const [wayB, bGoogle, bMac] of ways)
      it(`a's read through ${wayA}, b's through ${wayB}: each listed once, the way it's read`, () => {
        const want = [aMac ? "Ma" : "Ga", bMac ? "Mb" : "Gb"]
        for (const mac of [[ma(aMac), mb(bMac)], [mb(bMac), ma(aMac)]])
          expect(newEventTargets([ga(aGoogle), gb(bGoogle)], mac).map((t) => t.id)).toEqual(want)
      })
  it("a Mac that says only “Google” can't say whose each is: all are listed, none guessed away", () => {
    const mac = [cal("M1", "Work (Google)", "Google", true), cal("M2", "Work (Google) 2", "Google", false)]
    expect(newEventTargets([ga(false), gb(true)], mac).map((t) => t.id)).toEqual(["Ga", "Gb", "M1", "M2"])
  })
  it("one account's Work isn't the other's, when only one is on the Mac", () => {
    expect(newEventTargets([ga(true), gb(true)], [cal("Mb", "Work", "b@x.com", false)]).map((t) => t.id)).toEqual(["Ga", "Gb"])
    expect(newEventTargets([ga(false), gb(false)], [cal("Mb", "Work", "b@x.com", true)]).map((t) => t.id)).toEqual(["Ga", "Mb"])
  })
})

describe("the category a new event wears before the server answers", () => {
  // The categories of 28 Oct, in order: the first whose pattern finds the title wins, without regard to case.
  const categories = [
    { color: "red", pattern: "prelim|quiz|exam\\b|\\bdue\\b" },
    { color: "blue", pattern: "\\b(lec|disc|lab)\\b|psych 1130" },
    { color: "green", pattern: "office hours|advising" },
    { color: "pink", pattern: "salsa|poker" },
  ]
  it("takes the first category whose pattern finds the title", () => {
    expect(categoryPaint("Math 1920 Quiz 4", categories)).toBe("red")
    expect(categoryPaint("PSYCH 1130 review", categories)).toBe("blue")
    expect(categoryPaint("Exam office hours", categories)).toBe("red") // listed first
    expect(categoryPaint("Salsa", categories)).toBe("pink")
  })
  it("has none when no pattern finds it, or a pattern can't be read here", () => {
    expect(categoryPaint("Bike Inspection", categories)).toBeNull()
    expect(categoryPaint("anything", [{ color: "red", pattern: "(?<" }, { color: "", pattern: "" }])).toBeNull()
  })
})
