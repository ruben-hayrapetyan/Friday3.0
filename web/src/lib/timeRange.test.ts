import { describe, expect, it } from "vitest"
import { rangeText, readTimeRange } from "./timeRange"

const class930 = { start: "2026-10-20T09:30", end: "2026-10-20T10:30" }
const at2pm = { start: "2026-10-20T14:00", end: "2026-10-20T15:30" }
const read = (text: string, was = class930) => {
  const span = readTimeRange(text, was)
  return span && `${span.start.slice(11)}–${span.end.slice(11)}${span.end.slice(0, 10) === was.start.slice(0, 10) ? "" : " +1"}`
}

describe("rangeText", () => {
  it("writes the span on a 12-hour clock", () => {
    expect(rangeText(class930)).toBe("9:30am–10:30am")
    expect(rangeText(at2pm)).toBe("2pm–3:30pm")
  })
})

describe("readTimeRange", () => {
  it("reads back what it wrote", () => {
    expect(read("9:30am–10:30am")).toBe("09:30–10:30")
    expect(read(rangeText(at2pm), at2pm)).toBe("14:00–15:30")
  })

  it("reads ranges with am and pm, dashes and words", () => {
    expect(read("2pm-3pm")).toBe("14:00–15:00")
    expect(read("9:15am to 10am")).toBe("09:15–10:00")
    expect(read("2 pm - 3 pm")).toBe("14:00–15:00")
    expect(read("1:30p — 2:45p")).toBe("13:30–14:45")
    expect(read("9 a.m. until 11 a.m.")).toBe("09:00–11:00")
    expect(read("noon-1")).toBe("12:00–13:00")
  })

  it("gives a bare time the half nearest the time it had", () => {
    expect(read("10–11:30")).toBe("10:00–11:30")
    expect(read("3-4", at2pm)).toBe("15:00–16:00")
    expect(read("12-1")).toBe("12:00–13:00")
    expect(read("9-5")).toBe("09:00–17:00")
  })

  it("lets one half carry to the other time", () => {
    expect(read("11-1pm")).toBe("11:00–13:00")
    expect(read("2-3pm")).toBe("14:00–15:00")
    expect(read("11am-1")).toBe("11:00–13:00")
    expect(read("11-1am")).toBe("23:00–01:00 +1")
  })

  it("runs past midnight into the next day", () => {
    expect(read("10pm-1am")).toBe("22:00–01:00 +1")
    // with no am or pm too, as the add box reads them (24 Dec, the user's answer; core/dates.py)
    expect(read("10pm-1")).toBe("22:00–01:00 +1")
    expect(read("8pm-12")).toBe("20:00–00:00 +1")
    expect(read("9pm-11")).toBe("21:00–23:00")
  })

  it("reads the 24-hour clock and squeezed times", () => {
    expect(read("14:00-15:30")).toBe("14:00–15:30")
    expect(read("930-1045")).toBe("09:30–10:45")
    expect(read("0:30-1:00")).toBe("00:30–01:00")
  })

  it("keeps the length for a lone start", () => {
    expect(read("3pm")).toBe("15:00–16:00")
    expect(read("11", at2pm)).toBe("11:00–12:30")
    expect(read("1:45", at2pm)).toBe("13:45–15:15")
  })

  // 23 Dec, the audit: a conference Fri 9am to Sun 5pm, its time opened and Return pressed, was saved as Fri 9am to 5pm
  describe("an event of a day or longer keeps the days it runs over", () => {
    const conference = { start: "2026-12-25T09:00", end: "2026-12-27T17:00" }
    const long = (text: string, was = conference) => {
      const span = readTimeRange(text, was)
      return span && `${span.start} ${span.end}`
    }
    it("reads back what it wrote", () => {
      for (const was of [conference, { start: "2026-12-25T18:00", end: "2026-12-26T18:00" }, { start: "2026-12-25T18:00", end: "2026-12-27T10:00" }, { start: "2026-12-25T09:00", end: "2026-12-27T00:00" }])
        expect(readTimeRange(rangeText(was), was)).toEqual(was)
    })
    it("a new start or end is on the day the old one was", () => {
      expect(long("10am–5pm")).toBe("2026-12-25T10:00 2026-12-27T17:00")
      expect(long("9am–6pm")).toBe("2026-12-25T09:00 2026-12-27T18:00")
      expect(long("9–11am")).toBe("2026-12-25T09:00 2026-12-27T11:00")
      expect(long("9–4")).toBe("2026-12-25T09:00 2026-12-27T16:00") // the half nearest the old end's
      expect(long("9am–midnight")).toBe("2026-12-25T09:00 2026-12-28T00:00") // the end of its last day
      expect(long("10am")).toBe("2026-12-25T10:00 2026-12-27T18:00") // a start alone keeps the length
    })
    // 24 Dec, the audit: one through Saturday, kept as ending Sunday at 12am, given "9am-11pm" ended Sunday at 11pm
    it("one that ends at midnight is on the day before that: a new end is on its last day", () => {
      const through = { start: "2026-12-25T09:00", end: "2026-12-27T00:00" }
      expect(long("9am-11pm", through)).toBe("2026-12-25T09:00 2026-12-26T23:00")
      expect(long("9am-5pm", through)).toBe("2026-12-25T09:00 2026-12-26T17:00")
      expect(long("9–11", through)).toBe("2026-12-25T09:00 2026-12-26T23:00") // the half nearest the old end, the day's end
      expect(long("9am-midnight", through)).toBe("2026-12-25T09:00 2026-12-27T00:00")
      expect(long("10am-12am", through)).toBe("2026-12-25T10:00 2026-12-27T00:00")
      expect(long("10am", through)).toBe("2026-12-25T10:00 2026-12-27T01:00") // a start alone keeps the length
      const night = { start: "2026-12-24T00:00", end: "2026-12-25T00:00" } // a day from midnight to midnight
      expect(long("12am-11pm", night)).toBe("2026-12-24T00:00 2026-12-24T23:00")
    })
    it("one just over a day can end the same time or earlier the next day, never before it starts", () => {
      const day = { start: "2026-12-25T18:00", end: "2026-12-26T18:00" }
      expect(long("6pm–5pm", day)).toBe("2026-12-25T18:00 2026-12-26T17:00")
      expect(long("6pm–7pm", day)).toBe("2026-12-25T18:00 2026-12-26T19:00")
    })
    it("one under a day still takes the first such time after its start", () => {
      expect(long("8pm–11pm", { start: "2026-12-25T20:00", end: "2026-12-26T02:00" })).toBe("2026-12-25T20:00 2026-12-25T23:00")
    })
  })

  it("refuses what it can't read", () => {
    for (const text of ["", "soon", "25:00", "13pm", "9:75", "9-", "-9", "1-2-3", "3pm-3pm"]) expect(read(text)).toBeNull()
  })
})
