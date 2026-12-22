// The calendars on this Mac: Friday's Mac app sends every calendar the Mac's Calendar app has, Google's
// too once its account is added in System Settings. Setup's "Bring in" step and Settings → Integrations show them. On
// Linux the desktop's own calendars come in the same way (Linux/calendars.py; 22 Dec), in its own words.

import type { Schemas } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { useStatus } from "@/hooks/queries"
import { computerWords, thisComputer, useOnLinux } from "@/host"

/** Whether this is the Mac app's window (it names itself in its user agent), where the Mac's calendars come in. */
export const inMacApp = () => typeof navigator !== "undefined" && navigator.userAgent.includes("FridayMac")

// System Settings, from the Mac app's window: Internet Accounts, where Google is added; Calendars' privacy pane.
export const ACCOUNTS = "x-apple.systempreferences:com.apple.Internet-Accounts-Settings.extension"
export const PRIVACY = "x-apple.systempreferences:com.apple.preference.security?Privacy_Calendars"

/** A Linux desktop that has calendars of its own and lacks what Friday reads them with: what to install. */
export function LibraryNeeded({ className }: { className: string }) {
  const stands = useStatus().data?.desktop_calendars
  if (stands === "failed") return <span className={className}>Friday couldn't read this computer's own calendars. It tries again every ten minutes.</span>
  if (stands !== "package") return null
  return (
    <span className={className} style={{ textWrap: "pretty" }}>
      Or add your Google account to this computer (Settings → Online Accounts), and Friday reads it from there, once it can read your desktop's calendars: on Ubuntu or Debian, <code style={{ userSelect: "all" }}>sudo apt install python3-gi gir1.2-ecal-2.0</code>; on Fedora, <code style={{ userSelect: "all" }}>sudo dnf install python3-gobject evolution-data-server</code>. They appear here within ten minutes.
    </span>
  )
}

type MacCalendar = Schemas["GoogleCalendarOut"]

/** The Mac's calendars by account ("iCloud", an address), each account's names in order. */
export function byAccount(calendars: MacCalendar[], here = "On this Mac"): [string, MacCalendar[]][] {
  const out = new Map<string, MacCalendar[]>()
  for (const c of calendars) out.set(c.account || here, [...(out.get(c.account || here) ?? []), c])
  return [...out].sort(([, x], [, y]) => Number(!x.some((c) => c.on)) - Number(!y.some((c) => c.on))) // all left off: last
}

/** The Mac's calendars Friday reads, by account; the ones it leaves off (birthdays, subscriptions) said as a count. */
export function Accounts({ calendars }: { calendars: MacCalendar[] }) {
  const linux = useOnLinux()
  return (
    <div className="st-accounts">
      {byAccount(calendars, computerWords(`On ${thisComputer(false)}`, linux)).map(([account, list]) => {
        const on = list.filter((c) => c.on)
        const off = list.filter((c) => !c.on)
        return (
          <div key={account} className="st-account">
            <Icon name={/@gmail\.com$|google/i.test(account) ? "google-logo" : /icloud/i.test(account) ? "cloud" : "calendar-blank"} size={15} />
            <span>
              <b>{account}</b> {on.map((c) => c.name).join(", ")}
              {off.length > 0 && (
                <span className="st-source-note">
                  {on.length ? " · " : ""}
                  {off.map((c) => c.name).join(", ")} left off
                </span>
              )}
            </span>
          </div>
        )
      })}
    </div>
  )
}

