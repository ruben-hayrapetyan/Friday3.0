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

const KINDS = ["google", "icloud", "exchange", "on my mac", "other", "caldav", "local"]
const lower = (text?: string | null) => (text ?? "").toLowerCase()

/** A calendar's own name: "Family (Google)", as Friday names one of two called Family, is "Family", and so is
 * "Family (you@gmail.com)" in that account; "Family (Google) 2" is its second. */
function bare({ name, account }: Listed): string {
  const [, own, its, number] = /^(.*?)\s*\(([^()]*)\)(\s*\d*)$/.exec(name) ?? [name, name, null, ""]
  return lower(its !== null && [lower(account), ...KINDS].includes(lower(its)) ? own + number : name).trim()
}

export function newEventTargets(google: Listed[], mac: Listed[]): Target[] {
  const target = (c: Listed, via: Target["via"]): Target => ({ id: c.id, name: c.name, via, account: c.account ?? null, color: c.color ?? null })
  const listed = google.filter((c) => c.writable).map((c) => ({ from: c, target: target(c, "google"), both: false }))
  const googles = [...listed]
  /** Google's calendar that this one of the Mac's is: the one of its name in its account. Where the Mac doesn't say
   * whose it is, only the one there is by that name; of two, neither is guessed (24 Dec, the audit: with a Work in two
   * accounts, both on the Mac too, there were three). */
  const googlesOf = (c: Listed) => {
    const alike = googles.filter((l) => bare(l.from) === bare(c))
    if (c.account && lower(c.account) !== "google") return alike.find((l) => lower(l.from.account) === lower(c.account))
    return alike.length === 1 ? alike[0] : undefined
  }
  for (const c of mac) {
    if (!c.writable) continue
    const same = googlesOf(c)
    if (!same || same.both) {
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
