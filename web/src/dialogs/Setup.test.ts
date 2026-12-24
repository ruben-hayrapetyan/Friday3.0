import { describe, expect, it } from "vitest"
import { type Answers, badgesOf, byAccount, hoursLabel, hoursWords, numbersOf, readDays, readHours, shift, storyFor, whereOf, withCalendars } from "./Setup"

const ANSWERS: Answers = {
  wake: "07:30",
  bedtime: "23:30",
  weekend_wake: "09:00",
  weekend_bedtime: "00:30",
  normal_hours: 8,
  most_hours: 10,
  focus_hours: 3,
  evening_free: 2,
  evening_from: "18:00",
  weekend_free: 4,
  finish_early_days: 1,
  brief: true,
  calendars: [],
}

describe("setup", () => {
  it("asks along the walk: a Monday from getting up to bed, Saturday, a morning, the AI and your things, then the week", () => {
    expect(storyFor(ANSWERS)).toEqual(["hello", "school", "wake", "work", "heavy", "focus", "deadline", "evening", "bed", "weekend", "brief", "ai", "bring", "reveal", "start"])
  })

  it("says where and when each question is asked on the walk", () => {
    expect(whereOf("hello", ANSWERS)).toBe("Monday · 6:40 AM")
    expect(whereOf("wake", ANSWERS)).toBe("Monday · 7:30 AM · Your room")
    expect(whereOf("bed", { ...ANSWERS, bedtime: "00:30" })).toBe("Monday · 12:30 AM · Bedtime")
    expect(whereOf("evening", ANSWERS)).toBe("Monday · 6:00 PM · Home") // from when the evening starts
    expect(whereOf("evening", { ...ANSWERS, evening_free: 0 })).toBe("Monday · 7:00 PM · Home")
    expect(whereOf("nowhere", ANSWERS)).toBeNull()
  })

  it("asks about calendars only when there are some, after bringing them in", () => {
    const story = storyFor({ ...ANSWERS, calendars: [{ name: "Home", shown: true, busy: true }] })
    expect(story.slice(-5)).toEqual(["ai", "bring", "calendars", "reveal", "start"]) // the AI before what it reads; calendars once connected
    expect(storyFor(ANSWERS)).not.toContain("calendars")
  })

  it("adds the calendars connected while setup is open, keeping what you chose for the others", () => {
    const chosen = { ...ANSWERS, calendars: [{ name: "Home", shown: false, busy: false }] }
    const listed = [{ name: "Home", shown: true, busy: true }, { name: "Classes", shown: true, busy: true }]
    expect(withCalendars(chosen, listed).calendars).toEqual([{ name: "Home", shown: false, busy: false }, { name: "Classes", shown: true, busy: true }])
    expect(withCalendars(chosen, [{ name: "Home", shown: true, busy: true }])).toBe(chosen) // nothing new: the same draft
    expect(withCalendars(ANSWERS, null)).toBe(ANSWERS)
    expect(storyFor(withCalendars(ANSWERS, listed))).toContain("calendars") // connected in Bring things in: asked next
  })

  it("groups the Mac's calendars by account", () => {
    const cal = (name: string, account: string | null, on = true) => ({ id: name, name, account, on }) as never
    const groups = byAccount([cal("Birthdays", "Other", false), cal("Home", "iCloud"), cal("Personal", "me@gmail.com"), cal("Work", "iCloud"), cal("Local", null), cal("Scratch", "")])
    expect(groups.map(([a, list]) => [a, list.map((c: { name: string }) => c.name)])).toEqual([
      ["iCloud", ["Home", "Work"]],
      ["me@gmail.com", ["Personal"]],
      ["On this Mac", ["Local", "Scratch"]],
      ["Other", ["Birthdays"]], // only calendars left off: last
    ])
  })

  it("reads any amount you type: a bare number is hours", () => {
    expect(["6", "6.5", "6h", "6 hours", "1h30", "90 min", "an hour and a half", "10", "45m"].map(readHours)).toEqual([6, 6.5, 6, 6, 1.5, 1.5, 1.5, 10, 0.75])
    expect(readHours("7h20")).toBe(7.25) // to the quarter hour
    expect(readHours("lots")).toBeNull()
    expect(readHours("")).toBeNull()
    expect([hoursLabel(6), hoursLabel(6.5), hoursLabel(0.75)]).toEqual(["6h", "6.5h", "45m"])
  })

  it("reads days typed", () => {
    expect(["5", "5 days", "a day", "1 day"].map(readDays)).toEqual([5, 5, 1, 1])
    expect(readDays("soon")).toBeNull()
    expect(["4 days early", "1 day early", "a day early", "4 early"].map(readDays)).toEqual([4, 1, 1, 4]) // as the box itself writes it (23 Dec, the audit)
  })

  it("moves a time on, round midnight", () => {
    expect(shift("07:30", 90)).toBe("09:00")
    expect(shift("23:30", 60)).toBe("00:30")
    expect(shift("00:30", -60)).toBe("23:30")
  })

  it("ends on your week, each answer a badge that goes back to where it was asked (no fill-in-the-blank)", () => {
    const badges = badgesOf(ANSWERS)
    expect(badges.map((b) => [b.label, b.value])).toEqual([
      ["Up", "7:30am"],
      ["Bed", "11:30pm"],
      ["Work", "8h"], // a badge for each question (24 Dec: a press goes to that one alone and straight back)
      ["Heavy days", "up to 10h"],
      ["Focus", "3h"],
      ["Done", "a day early"],
      ["Evenings free", "2h from 6pm"],
      ["Weekends free", "4h a day"],
      ["Morning brief", "yes"],
      ["In school", "yes"], // C97: asked first, after hello
    ])
    expect(new Set(badges.map((b) => b.step))).toEqual(new Set(["wake", "bed", "work", "heavy", "focus", "deadline", "evening", "weekend", "brief", "school"]))
    const plain = badgesOf({ ...ANSWERS, evening_free: 0, weekend_free: 13, most_hours: 8, finish_early_days: 0, brief: false }).map((b) => b.value)
    expect(plain).toEqual(["7:30am", "11:30pm", "8h", "up to 8h", "3h", "on the day", "none", "10am–11pm", "no", "yes"])
    expect(badgesOf({ ...ANSWERS, school: false }).at(-1)?.value).toBe("no")
    expect([hoursWords(1), hoursWords(1.5), hoursWords(0.75)]).toEqual(["an hour", "1.5 hours", "45 minutes"])
  })

  // 23 Dec, the audit: "all day" and 31 hours a weekend, of which Friday keeps 26 (10am to 11pm)
  it("counts and names all of it as the hours Friday keeps", () => {
    const all = { ...ANSWERS, evening_free: 5, weekend_free: 13, bedtime: "00:30" }
    const said = (a: Answers) => Object.fromEntries(badgesOf(a).map((b) => [b.label, b.value]))
    expect(numbersOf(all).free).toBe(5 * 5 + 13 * 2)
    expect(said(all)).toMatchObject({ "Evenings free": "6pm–11pm", "Weekends free": "10am–11pm" })
    expect(said({ ...all, bedtime: "22:30", weekend_bedtime: "23:00", weekend_wake: "10:00" })).toMatchObject({ "Evenings free": "from 6pm", "Weekends free": "all day" })
  })

  it("shows your week in four numbers: work a week, hours kept yours, sleep a night, days spare", () => {
    const k = numbersOf(ANSWERS) // up 7:30, bed 11:30; 2h of evenings from 6pm, 4h of weekend days
    expect(k.sleep).toBe(8)
    expect(k.free).toBe(2 * 5 + 4 * 2)
    expect(k.early).toBe(1)
    expect(k.work).toBeGreaterThan(20)
  })
})
