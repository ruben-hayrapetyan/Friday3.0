import { describe, expect, it } from "vitest"
import { documentSays, feedName, feedUrl } from "./Integrations"

describe("a calendar link pasted in", () => {
  it("is fetched over https, a webcal:// link too (Canvas's, Outlook's)", () => {
    expect(feedUrl("  webcal://canvas.cornell.edu/feeds/calendars/user_abc.ics ")).toBe("https://canvas.cornell.edu/feeds/calendars/user_abc.ics")
    expect(feedUrl("https://example.edu/cal.ics")).toBe("https://example.edu/cal.ics")
  })

  it("is named for where it's from: Google's and Outlook's by name (29 Oct: Google's private link is the simple way)", () => {
    expect(feedName("https://calendar.google.com/calendar/ical/me%40gmail.com/private-abc/basic.ics")).toBe("Google Calendar")
    expect(feedName("https://outlook.office365.com/owa/calendar/abc/reachcalendar.ics")).toBe("Outlook")
    expect(feedName("webcal://outlook.live.com/owa/calendar/abc/calendar.ics")).toBe("Outlook")
    expect(feedName("https://www.canvas.cornell.edu/feeds/x.ics")).toBe("canvas")
    expect(feedName("not a link")).toBe("Feed")
  })
})

describe("what became of a syllabus you uploaded", () => {
  const doc = { id: 1, name: "CS.pdf", kind: "pdf", received: "2026-12-23T09:00", status: "reading", error: null, found: 0, waiting: 0, accepted: 0, aside: 0, elsewhere: 0 } as const
  it("says what it waits for when nothing can read it (23 Dec, the audit: it was being read… for ever)", () => {
    expect(documentSays(doc)).toBe("being read…")
    expect(documentSays({ ...doc, error: "No AI: choose one in Settings → Integrations → AI." })).toBe("waits to be read. No AI: choose one in Settings → Integrations → AI.")
  })
})
