// An event's alert, as its Alert row says it and offers it (21 Dec, approved: UI/goals-4-2/notifications.html):
// None, At start, 10 min before, or Other…; an all-day one's counts from its midnight, so it's a day and a time.
import { describe, expect, it } from "vitest"
import { alertQuick, firstAlert, otherAlerts, sayAlert } from "./alerts"

describe("an event's alert, said", () => {
  it("before a timed event: none, at its start, minutes, hours, days, a week", () => {
    expect(sayAlert(null, false)).toBe("None")
    expect(sayAlert(0, false)).toBe("At its start")
    expect(sayAlert(10, false)).toBe("10 minutes before")
    expect(sayAlert(1, false)).toBe("1 minute before")
    expect(sayAlert(60, false)).toBe("1 hour before")
    expect(sayAlert(90, false)).toBe("1 hour 30 minutes before")
    expect(sayAlert(120, false)).toBe("2 hours before")
    expect(sayAlert(1440, false)).toBe("1 day before")
    expect(sayAlert(2880, false)).toBe("2 days before")
    expect(sayAlert(10080, false)).toBe("1 week before")
  })

  it("before an all-day one: the day and the time it goes off", () => {
    expect(sayAlert(900, true)).toBe("The day before at 9am")
    expect(sayAlert(2340, true)).toBe("2 days before at 9am")
    expect(sayAlert(9540, true)).toBe("1 week before at 9am")
    expect(sayAlert(0, true)).toBe("On the day at 12am")
    expect(sayAlert(1440, true)).toBe("The day before at 12am")
    expect(sayAlert(null, true)).toBe("None")
  })

  it("a new event's: 10 minutes before, an all-day one the day before at 9am", () => {
    expect(firstAlert(false)).toBe(10)
    expect(firstAlert(true)).toBe(900)
  })
})

describe("the Alert row's choices", () => {
  it("three quick ones for a timed event, two for an all-day one, then Other…", () => {
    expect(alertQuick(false).map((c) => c.label)).toEqual(["None", "At start", "10 min before", "Other…"])
    expect(alertQuick(true).map((c) => c.label)).toEqual(["None", "Day before, 9am", "Other…"])
  })

  it("Other… lists the rest, with one a calendar gave that isn't among them", () => {
    expect(otherAlerts(15, false).map((c) => c.label)).toEqual([
      "5 minutes before", "15 minutes before", "30 minutes before", "1 hour before", "2 hours before", "1 day before", "2 days before", "1 week before",
    ])
    const odd = otherAlerts(45, false)
    expect(odd.map((c) => c.value)).toContain("45")
    expect(odd.find((c) => c.value === "45")?.label).toBe("45 minutes before")
    expect(otherAlerts(2340, true).map((c) => c.label)).toEqual(["2 days before at 9am", "3 days before at 9am", "1 week before at 9am"])
  })
})
