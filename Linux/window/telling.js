// What Friday tells you on Linux, from the server's `notifications`: the Mac's and iPhone's rules
// (Mac/Shared/Telling.swift): Friday's own events at their alerts, and the Inbox's new things, each once.

/** The Inbox's new things to tell now, and what's seen after. A first look (`seen` null) tells nothing; switched off,
 * they're seen, not told; one answered is forgotten, so it's new if it comes back. */
export function inbox(said, seen) {
  const now = new Set(said.waiting.map((w) => w.key))
  const tell = seen && said.inbox ? said.waiting.filter((w) => !seen.has(w.key)) : []
  return { tell, seen: now }
}

export function inboxBanner(tell) {
  if (tell.length === 0) return null
  return { title: "New in your Inbox", body: tell.length === 1 ? tell[0].title : `${tell.length} new things` }
}

/** "1pm", "1:30pm", or "13:00" on a 24-hour clock (Friday's Clock setting). */
export function time(local, clock) {
  const found = /(\d\d):(\d\d)$/.exec(local)
  if (!found) return ""
  if (clock === "24h") return found[0]
  const hour = Number(found[1])
  return `${((hour + 11) % 12) + 1}${found[2] === "00" ? "" : `:${found[2]}`}${hour < 12 ? "am" : "pm"}`
}

/** "Thu", for a local date or time. */
export function weekday(local) {
  const day = new Date(`${local.slice(0, 10)}T12:00:00Z`)
  return Number.isNaN(day.getTime()) ? "" : ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][day.getUTCDay()]
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

/** "Oct 23", for a local date or time. */
const date = (local) => `${MONTHS[Number(local.slice(5, 7)) - 1]} ${Number(local.slice(8, 10))}`

/** How many days the second's date is after the first's, each a local date or time. */
const days = (from, to) => Math.round((Date.parse(to.slice(0, 10)) - Date.parse(from.slice(0, 10))) / 86400_000)

/** "Fri", or "Oct 23" from a week after `from`, when a weekday would read as a nearer one. */
const dayFrom = (from, local) => (days(from, local) >= 7 ? date(local) : weekday(local))

/** "1pm" on the day `from`; on another, "Fri 1pm" or "Oct 23, 1pm". */
export function timeFrom(from, local, clock) {
  const off = days(from, local)
  return `${off === 0 ? "" : `${dayFrom(from, local)}${off >= 7 ? "," : ""} `}${time(local, clock)}`
}

/** "1pm · Baker 200"; an all-day one, "Thu, all day". One told on another day names the event's (24 Dec, the audit: a day
 * before, it said "1pm", as if today; as Mac/Shared/Telling.swift). */
export function eventBanner(e, clock) {
  const when = e.all_day ? `${dayFrom(e.at, e.start)}, all day` : timeFrom(e.at, e.start, clock)
  const place = (e.location ?? "").trim()
  return { title: e.title, body: place ? `${when} · ${place}` : when }
}

/** What an alert goes by: the event and its moment, so one moved is a new one. */
export const eventId = (e) => `friday.event.${e.id}.${e.at}`

const GRACE = 10 * 60_000

/** The alerts whose moment came since `last`. After a sleep, one is still told while its event is ahead (an all-day
 * one, through its day), or within ten minutes of its moment; later, it would only be old news. */
export function dueNow(events, { now, last, told }) {
  return events.filter((e) => {
    const at = Date.parse(e.at)
    if (!(at <= now && at > last) || told.has(eventId(e))) return false
    const start = Date.parse(`${e.start}:00${/(Z|[+-]\d\d:\d\d)$/.exec(e.at)?.[0] ?? ""}`)
    return now - at <= GRACE || now < start + (e.all_day ? 24 * 3600_000 : 0)
  })
}

/** Told from the server's `notifications`, looked at with the icon every few seconds (23 Dec, the audit: each minute, so
 * an alert set moments before it was due was never told, and a deleted event's was); each alert at its own moment
 * between looks, as Linux has nowhere to leave one waiting. `ways`: ask, show(banner, page), load and keep (the Inbox's
 * seen, across starts). */
export class Teller {
  #ways
  #said = null
  #last = null
  #told = new Set()
  #asked = 0
  #heard = 0

  constructor(ways) {
    this.#ways = ways
  }

  /** What the server said, for the icon's count; null when it didn't answer. */
  async look(now = Date.now()) {
    const mine = ++this.#asked
    const said = await this.#ways.ask()
    this.tick(now) // first: the server no longer lists one whose moment just came
    if (!said || mine < this.#heard) return said // a look before the last one, answered late: old news
    this.#heard = mine
    this.#said = said
    const kept = this.#ways.load()
    const { tell, seen } = inbox(said, kept && new Set(kept))
    const banner = inboxBanner(tell)
    if (banner) this.#ways.show(banner, "/inbox")
    this.#ways.keep([...seen])
    return said
  }

  tick(now = Date.now()) {
    const last = this.#last ?? now
    this.#last = now
    for (const e of dueNow(this.#said?.events ?? [], { now, last, told: this.#told })) {
      this.#told.add(eventId(e))
      this.#ways.show(eventBanner(e, this.#said.clock ?? "12h"), "/")
    }
  }
}
