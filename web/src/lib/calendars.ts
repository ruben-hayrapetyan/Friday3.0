// The calendars a new event can be saved to (27 Oct: "i want new events to go to you@gmail.com"):
// Google's, through your accounts, and the Mac's, through the Mac app. A calendar on both is offered once, the way
// Friday reads it: your Gmail calendar comes in through the Mac, so a new event goes there through the Mac, and the
// Mac's own sync doesn't bring it back as a second one. Two calendars that only share a name are both offered, each
// with its account (23 Dec, the audit: of "Calendar" in iCloud and in Exchange only the first was). The server lists
// them the same way (commands/moving.py targets_of).

export interface Listed {
  id: string
  name: string
  writable?: boolean
  on: boolean // Friday reads it
  account?: string | null
  color?: string | null
}

export interface Target {
  id: string
  name: string
  via: "google" | "mac"
  account: string | null
  color: string | null
}

/** "Family (Google)", as Friday names one of two Mac calendars called Family, is the calendar "Family". */
const bare = (name: string) => name.replace(/\s*\((?:Google|iCloud|Exchange|On My Mac|Other|CalDAV|Local)\)\s*\d*$/i, "").trim().toLowerCase()

export function newEventTargets(google: Listed[], mac: Listed[]): Target[] {
  const addresses = new Set(google.map((c) => c.account?.toLowerCase()).filter(Boolean))
  /** Whether a calendar of the Mac's is in a Google account; one with no account said may be. */
  const googles = (c: Listed) => !c.account || c.account.toLowerCase() === "google" || addresses.has(c.account.toLowerCase())
  const target = (c: Listed, via: Target["via"]): Target => ({ id: c.id, name: c.name, via, account: c.account ?? null, color: c.color ?? null })
  const listed = google.filter((c) => c.writable).map((c) => ({ from: c, target: target(c, "google"), both: false }))
  for (const c of mac) {
    if (!c.writable) continue
    const same = googles(c) ? listed.find((l) => l.target.via === "google" && !l.both && bare(l.from.name) === bare(c.name)) : undefined
    if (!same) {
      listed.push({ from: c, target: target(c, "mac"), both: false })
      continue
    }
    same.both = true // one of Google's is one of the Mac's, not two
    // The one Friday reads wins; with neither read, Google's, which needs no Mac app.
    if (c.on && !same.from.on) same.target = target(c, "mac")
  }
  return listed.map((l) => l.target)
}

/** The paint of the first category whose pattern finds an event's title, as the server reads it (core/calendars.py
 * `category_of`: in order, without regard to case), so an event just made wears it before the server answers. */
export function categoryPaint(title: string, categories: { color: string; pattern: string }[]): string | null {
  for (const c of categories) {
    try {
      if (c.pattern.trim() && new RegExp(c.pattern, "i").test(title)) return c.color
    } catch {
      // A pattern JavaScript reads differently from Python: the server's answer says.
    }
  }
  return null
}
