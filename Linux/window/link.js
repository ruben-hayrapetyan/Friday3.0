// Friday's own links on Linux, as the Mac app reads them (Mac/Sources/FridayLink.swift):
//   friday://add?text=essay 3h due fri   a to-do, without opening Friday; everything after text= is the to-do
//   friday://open?page=inbox             a page
//   friday://new?what=event              the new-event (or to-do) box
//   friday://join?invite=…               a test user's invite, joined with on Settings → Updates

const PAGES = new Map([
  ["plan", "/"], ["todo", "/todo"], ["projects", "/projects"], ["inbox", "/inbox"], ["insights", "/insights"],
  ["rules", "/rules"], ["settings", "/settings"],
])

const decoded = (raw) => {
  try {
    return decodeURIComponent(raw) // a URL's query, not a form's: a + stays a +
  } catch {
    return raw // a stray % ("100% done") is read as it is
  }
}

/** One of a link's settings, by name; "" when it hasn't it. */
function asked(query, name) {
  for (const part of query.split("#")[0].split("&")) {
    const [key, ...rest] = part.split("=")
    if (key === name) return decoded(rest.join("="))
  }
  return ""
}

/** The page of that name as an address in the app; null for one Friday hasn't got. */
export const pageOf = (name) => PAGES.get(name.toLowerCase()) ?? null

/** What opens a window on the page at this address again; nothing for one Friday hasn't got. */
export function pageArg(url) {
  // its pages are after the # (web/src/App.tsx: HashRouter): …/#/settings/updates is Settings
  const { protocol, hash } = URL.canParse(url) ? new URL(url) : {}
  if (protocol !== "http:") return [] // the page that says Friday is starting (starting.html)
  const at = `/${hash.split(/[/?]/)[1] ?? ""}`
  const name = [...PAGES].find(([, address]) => address === at)?.[0]
  return name ? [`--page=${name}`] : []
}

/** What a link asks: `{add: text}`, `{open: {action, argument?}}`; null for one Friday doesn't know (ignored). */
export function linkOf(link) {
  const found = /^friday:\/\/([a-z]+)\/?(?:\?([\s\S]*))?$/i.exec(link)
  if (!found) return null
  const query = found[2] ?? ""
  switch (found[1].toLowerCase()) {
    case "add": {
      const text = decoded(/(?:^|&)text=([\s\S]*)$/.exec(query.replace(/^(?!text=)[\s\S]*?&(?=text=)/, ""))?.[1] ?? "").trim()
      return text === "" || text.length > 500 ? null : { add: text }
    }
    case "open": {
      const page = pageOf(asked(query, "page") || "plan")
      return page ? { open: { action: "go", argument: page } } : null
    }
    case "new":
      return { open: { action: asked(query, "what").toLowerCase() === "event" ? "newEvent" : "newTodo" } }
    case "join": {
      const invite = asked(query, "invite")
      return /^[A-Za-z0-9_-]{16,}$/.test(invite) ? { open: { action: "join", argument: invite } } : null
    }
    default:
      return null
  }
}

/** What's after the # in its page's address: which page it is; `before` where the window shows none of Friday's. */
export const hashOf = (url, before = "") => (url.startsWith("http:") && URL.canParse(url) ? new URL(url).hash : before)

/** What Friday was started with, for another start of it: its own, without what Chrome adds. */
export const openedWith = (argv) => argv.slice(1).filter((a) => /^(--page=|--hidden$|friday:\/\/)/i.test(a))

/** The link among what the desktop started Friday with, if any. */
export const linkIn = (argv) => argv.slice(1).find((a) => /^friday:\/\//i.test(a)) ?? null
