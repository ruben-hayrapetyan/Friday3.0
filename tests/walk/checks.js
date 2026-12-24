// In the page, for the walk (tests/walk/): what a click opened, and whether you can see it and use it. Sent with
// every step by walk.py as `window.__walk = (…this file…)`, then called as __walk.<check>(…).
//
// The rules, each from a bug a person saw first (3 Dec, the user: "the popup when i click an event or a task now show
// up at the bottom"; the bar of things picked was under the Now bar):
//   - what opens is inside the window, not cut off past an edge;
//   - what opens is on top where it is: the point where you'd press it isn't under the Now bar, a toast or anything else;
//   - a block's card opens near the top of the window (where it always has), not at its foot.
({
  /** Remembers what shows on the page now, so `opened()` can tell what a click brought. */
  mark() {
    window.__before = new WeakSet([...document.querySelectorAll("body *")].filter((el) => this.seen(el)))
    return true
  },

  /** The biggest thing that didn't show before the click and shows now: a card, a panel, a popup, a menu, a bar. A
   * panel kept in the page while hidden counts when it shows (on a phone a to-do's details are shown again, not
   * made anew, and their progress bar was taken for what opened). */
  opened() {
    const fresh = [...document.querySelectorAll("body *")].filter((el) => !window.__before?.has(el) && this.shown(el))
    // the outermost new things only: a card, not each of its rows
    const tops = fresh.filter((el) => !fresh.includes(el.parentElement))
    tops.sort((a, b) => this.area(b) - this.area(a))
    const el = tops.find((t) => this.area(t) > 400)
    return el ? this.describe(el) : null
  },

  /** Showing, quickly (the browser's own answer where it has one), for marking every element. */
  seen(el) {
    const r = el.getBoundingClientRect()
    if (r.width < 2 || r.height < 2) return false
    return el.checkVisibility ? el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) : this.shown(el)
  },

  shown(el) {
    const r = el.getBoundingClientRect()
    if (r.width < 2 || r.height < 2) return false
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      const s = getComputedStyle(e)
      if (s.display === "none" || s.visibility === "hidden" || Number(s.opacity) === 0) return false
    }
    return true
  },

  area(el) {
    const r = el.getBoundingClientRect()
    return Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) * Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0))
  },

  /** Where it is and what it says, with how much of it is past the window's edges and how much is under something. */
  describe(el) {
    const r = el.getBoundingClientRect()
    const past = Math.max(0, -r.left, -r.top, r.right - innerWidth, r.bottom - innerHeight)
    // what's on top at points spread over it (inset 4px): the share that's its own
    const points = []
    for (const fx of [0.1, 0.5, 0.9]) for (const fy of [0.1, 0.5, 0.9]) points.push([r.left + 4 + (r.width - 8) * fx, r.top + 4 + (r.height - 8) * fy])
    const inside = points.filter(([x, y]) => x >= 0 && y >= 0 && x < innerWidth && y < innerHeight)
    const covers = new Set()
    let own = 0
    let dockOnly = true
    for (const [x, y] of inside) {
      const hit = document.elementFromPoint(x, y)
      if (hit && (hit === el || el.contains(hit))) own++
      else if (hit) {
        covers.add(this.name(hit))
        if (!hit.closest("[data-tour=now]")) dockOnly = false
      }
    }
    return {
      name: this.name(el),
      text: (el.innerText || "").replace(/\s+/g, " ").trim().slice(0, 160),
      rect: [r.left, r.top, r.width, r.height].map(Math.round),
      window: [innerWidth, innerHeight],
      past: Math.round(past),
      onTop: inside.length ? own / inside.length : 0,
      coveredBy: [...covers].slice(0, 3),
      // a panel down to the window's foot with only the Now bar over its foot: the bar floats over every page by
      // design, and the panel's column leaves it room (now/dockRoom.ts); its controls are checked on their own
      underDockAtFoot: covers.size > 0 && dockOnly && r.bottom >= innerHeight - 2,
    }
  },

  /** A short name for an element: its label, else its tag and first class. */
  name(el) {
    const near = el.closest("[aria-label], [data-tour], [role=dialog]")
    const label = near?.getAttribute("aria-label") || near?.getAttribute("data-tour")
    const own = el.tagName.toLowerCase() + (typeof el.className === "string" && el.className ? "." + el.className.split(" ")[0] : "")
    return label ? `${own} in [${label}]` : own
  },

  /** Every control in something floating (the bar of things picked, a card, a popup): which aren't on top. */
  buried(selector) {
    const box = document.querySelector(selector)
    if (!box) return null
    const b = box.getBoundingClientRect()
    return [...box.querySelectorAll("button, a[href], input, [role=button], [role=switch]")]
      .filter((el) => this.shown(el))
      .map((el) => {
        const r = el.getBoundingClientRect()
        const x = r.left + r.width / 2, y = r.top + r.height / 2
        // scrolled out of its own box (a long card's foot): not under anything, just further down
        if (x < b.left || x > b.right || y < b.top || y > b.bottom) return null
        for (let e = el.parentElement; e && e !== box; e = e.parentElement) {
          const c = e.getBoundingClientRect(), s = getComputedStyle(e)
          if (/auto|scroll|hidden/.test(s.overflowY + s.overflowX) && (y < c.top || y > c.bottom || x < c.left || x > c.right)) return null
        }
        const hit = x >= 0 && y >= 0 && x < innerWidth && y < innerHeight ? document.elementFromPoint(x, y) : null
        return hit && (hit === el || el.contains(hit)) ? null : `${(el.getAttribute("aria-label") || el.innerText || el.tagName).trim().slice(0, 30)} under ${hit ? this.name(hit) : "the window's edge"}`
      })
      .filter(Boolean)
  },

  /** The calendar's blocks and events that can be pressed: key, title, and where to press (a point that's its own). */
  blocks(prefix, most) {
    const out = []
    for (const el of document.querySelectorAll(`[data-block-key^="${prefix}"]`)) {
      if (!this.shown(el)) continue
      el.scrollIntoView({ block: "center", inline: "nearest" })
      const r = el.getBoundingClientRect()
      let at = null
      for (const fy of [0.3, 0.5, 0.15, 0.8]) for (const fx of [0.5, 0.25, 0.75]) {
        const x = r.left + r.width * fx, y = r.top + r.height * fy
        const hit = at ? null : document.elementFromPoint(x, y)
        if (hit && hit.closest("[data-block-key]") === el) at = [x, y]
      }
      if (!at) continue // under other work by design: an event you're not going to, drawn behind (plan/layers.ts)
      const title = (el.innerText || "").split("\n")[0].trim()
      out.push({ key: el.getAttribute("data-block-key"), title })
      if (out.length >= most) break
    }
    return out
  },

  /** Scrolls the block into view and says where to press it (the middle of the part that's its own), or null. */
  aim(key) {
    const el = document.querySelector(`[data-block-key="${CSS.escape(key)}"]`)
    if (!el) return null
    el.scrollIntoView({ block: "center", inline: "nearest" })
    const r = el.getBoundingClientRect()
    for (const fy of [0.3, 0.5, 0.15, 0.8]) for (const fx of [0.5, 0.25, 0.75]) {
      const x = r.left + r.width * fx, y = r.top + r.height * fy
      const hit = document.elementFromPoint(x, y)
      if (hit && hit.closest("[data-block-key]") === el) return { x: Math.round(x), y: Math.round(y), title: (el.innerText || "").split("\n")[0].trim() }
    }
    return null
  },

  /** How many things match. */
  count(selector) {
    return document.querySelectorAll(selector).length
  },

  /** The i-th match, scrolled into view: its first line of words and a point to press (`fx` across it). */
  row(selector, i, fx = 0.45) {
    const el = document.querySelectorAll(selector)[i]
    if (!el) return null
    el.scrollIntoView({ block: "center", inline: "nearest" })
    const r = el.getBoundingClientRect()
    // a to-do's row says its title in its tooltip ("<title>: click for everything about it, …", todo/TodoPage.tsx);
    // its words run together on a phone, where the row's parts sit on one line
    const told = el.getAttribute("title")?.replace(/: click for everything[\s\S]*$/, "")
    const title = told || ((el.innerText || "").split("\n").find((l) => l.trim().length > 1)?.trim() ?? "")
    // pressed on its title's words, as a person would: on a phone the row wraps, and its middle is the length, which
    // opens the length's own box (3 Dec)
    // (a step's words go on with its project's: "Research: Brightline all-hands talk", 24 Dec)
    const says = (e) => e.textContent.trim() === told || e.textContent.trim().startsWith(`${told}: `)
    const words = told ? [...el.querySelectorAll("span")].find((e) => e.children.length === 0 && says(e)) : null
    if (words) {
      const w = words.getBoundingClientRect()
      return { title, x: Math.round(w.left + Math.min(w.width / 2, 30)), y: Math.round(w.top + w.height / 2) }
    }
    return { title, x: Math.round(r.left + Math.min(r.width * fx, 40 + r.width * 0.1)), y: Math.round(r.top + r.height / 2) }
  },

  /** The first match described (where it is, whether it's whole and on top), or null. */
  describeOf(selector) {
    const el = document.querySelector(selector)
    return el ? this.describe(el) : null
  },

  /** Presses the i-th match by script (a list's row that opens its own pane). */
  press(selector, i) {
    const el = document.querySelectorAll(selector)[i]
    if (!el) return false
    el.scrollIntoView({ block: "center" })
    el.click()
    return true
  },

  /** Presses the ✕ of what's open (a panel's "Close"), as a person would; Esc doesn't close a to-do's details. */
  close() {
    const all = [...document.querySelectorAll('button[aria-label="Close"]')].filter((b) => this.shown(b))
    all.forEach((b) => b.click())
    return all.length
  },

  /** The Now bar as tall as it gets (see test_walk.TALL_DOCK). */
  tallDock() {
    const dock = document.querySelector("[data-tour=now]")
    if (dock && !dock.querySelector("[data-tall-dock]")) {
      const rows = document.createElement("div")
      rows.setAttribute("data-tall-dock", "")
      rows.style.height = "110px"
      dock.prepend(rows)
    }
    return !!dock
  },

  /** The button, link, tab or menu item named (its words or aria-label), the first showing; a name ending in "…" is
   * the button opening a menu of that name (it has aria-expanded), not a page called that. */
  named(said) {
    const menu = said.some((n) => n.endsWith("…"))
    const names = said.map((n) => n.replace(/…$/, ""))
    const name = (el) => (el.getAttribute("aria-label") || el.textContent || "").replace(/\s+/g, " ").trim()
    const all = [...document.querySelectorAll("button, a, [role=button], [role=menuitem], [role=tab]")].filter(
      (el) => el.getBoundingClientRect().width > 0 && (!menu || el.hasAttribute("aria-expanded")),
    )
    return all.find((el) => names.includes(name(el))) || all.find((el) => names.some((n) => name(el).startsWith(n))) || null
  },

  /** Errors the page met since the walk began listening (uncaught, and promises nobody caught). */
  listen() {
    if (!window.__errors) {
      window.__errors = []
      addEventListener("error", (e) => window.__errors.push(String(e.message || e.error)))
      addEventListener("unhandledrejection", (e) => window.__errors.push(String(e.reason?.message || e.reason)))
    }
    return true
  },
  errors() {
    const said = window.__errors ?? []
    // the page's error boundary (components/ErrorBoundary.tsx): "Something on this page broke" and the error
    const broke = [...document.querySelectorAll("[role=alert]")].find((el) => /Something on this page broke/.test(el.textContent || ""))
    return broke ? [...said, `the page broke: ${broke.querySelector("code")?.textContent ?? ""}`] : said
  },
})
