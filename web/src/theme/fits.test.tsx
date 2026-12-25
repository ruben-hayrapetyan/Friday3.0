// Nothing painted past its box (14 Nov: in the Google card the Terminal paragraph ran under the Gmail card, whose last
// line sat on its edge; the calendars table's "Edit here" column stood past its panel; its "Per event" menus were too
// big for what they hold). Where a cause can be said without laying the page out, it's held here; the layout itself is
// checked by web/scripts/overflow-check.mjs in a real browser.
import { readFileSync, readdirSync } from "node:fs"
import { join } from "node:path"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"
import { MenuChoice } from "@/components/fr/controls"
import { DueCount } from "@/plan/DueCount"
import { clamped } from "@/plan/lines"

// Read from disk: vitest hands CSS imports over empty.
const root = join(__dirname, "..")
const read = (path: string) => readFileSync(join(root, path), "utf8")
const css = read("theme/friday.css")

/** The declarations of the rule whose selector is exactly `selector` (the first such, outside any @-rule's own). */
function rule(selector: string, text = css): Record<string, string> {
  const at = text.search(new RegExp(`(^|\\n|\\})\\s*${selector.replace(/[.*+?^${}()|[\]\\>]/g, "\\$&")}\\s*\\{`))
  if (at < 0) throw new Error(`no rule for ${selector}`)
  const body = text.slice(text.indexOf("{", at) + 1, text.indexOf("}", at + 1))
  return Object.fromEntries(
    body
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .split(";")
      .map((d) => d.split(":").map((p) => p.trim()))
      .filter(([k, v]) => k && v)
      .map(([k, v]) => [k, v]),
  )
}

/** The text of the @container block that starts with `head`. */
function container(head: string): string {
  const at = css.indexOf(head)
  if (at < 0) throw new Error(`no ${head}`)
  let depth = 0
  for (let i = css.indexOf("{", at); i < css.length; i++) {
    if (css[i] === "{") depth++
    if (css[i] === "}" && --depth === 0) return css.slice(at, i + 1)
  }
  throw new Error(`${head} isn't closed`)
}

describe("a dialog taller than the window (glass box)", () => {
  it("scrolls, and never squeezes its parts shorter than what's in them", () => {
    expect(rule(".fr-dialog")["overflow-y"]).toBe("auto")
    expect(rule(".fr-dialog > *")["flex-shrink"]).toBe("0")
  })
})

/** Every page's source, tests left out. */
const sources = () =>
  readdirSync(root, { recursive: true, encoding: "utf8" }).filter((f) => f.endsWith(".tsx") && !f.includes(".test."))

describe("a column that scrolls (glass box)", () => {
  it("never squeezes its rows, wherever it is", () => {
    // 24 Dec: an event's card on a phone, taller than the screen: its rows were free to shrink, as the Google card's were
    expect(rule(".fr-scroll-column > *")["flex-shrink"]).toBe("0")
    const squeezing: string[] = []
    let seen = 0
    for (const file of sources()) {
      const text = read(file)
      for (const { index } of text.matchAll(/overflow(Y)?: "(auto|scroll)"/g)) {
        const tag = [...text.slice(0, index).matchAll(/<[a-zA-Z]+\s/g)].at(-1)?.index ?? 0
        const end = text.indexOf("\n", index)
        const own = text.slice(tag, text.indexOf("<", index) < 0 ? end : text.indexOf("<", index))
        const style = text.slice(text.lastIndexOf("{", index), end)
        if (!/flexDirection: "column"/.test(style)) continue
        seen++
        if (!/fr-scroll-column|fr-dialog/.test(own)) squeezing.push(`${file}:${text.slice(0, index).split("\n").length}`)
      }
    }
    expect(seen).toBeGreaterThan(10) // it still finds them
    expect(squeezing).toEqual([])
  })
})

describe("a to-do's length, changed in its row (glass box)", () => {
  it("keeps its words clear of Done, which stands at the box's right", () => {
    // 24 Dec, the walk at a phone's width: "How long it takes in all, 2h 45m done so farDone"
    const page = read("todo/TodoPage.tsx")
    expect(page).toMatch(/style=\{\{ position: "absolute", top: 8, right: 10, fontSize: 11 \}\}>\s*Done/)
    const room = page.match(/paddingRight: (\d+)[^>]*>How long it takes in all/)
    expect(Number(room?.[1])).toBeGreaterThanOrEqual(36) // Done's own width and a gap
  })
})

describe("a dropdown's button (glass box)", () => {
  const options = [
    { value: "auto", label: "Per event" },
    { value: "Assignment", label: "Assignment" },
    { value: "Event", label: "Event" },
  ]
  const html = renderToStaticMarkup(<MenuChoice options={options} value="Event" />)

  it("lays every option's words in one cell, so it is as wide as the longest and keeps that width", () => {
    expect(html.match(/<span/g)).toHaveLength(4) // the cell and an option each
    expect(html).toContain('data-label="Per event"')
    expect(html).toContain('data-label="Assignment"')
    expect(rule(".fr-menu-choice > span")["grid-area"]).toBe("1 / 1")
    expect(rule(".fr-menu-choice > span[data-label]::before").content).toBe("attr(data-label)")
  })

  it("shows only the chosen one as words: the page, a search of it and a screen reader have only it", () => {
    expect(html).toMatch(/<span data-chosen="">Event<\/span>/)
    expect(html.match(/aria-hidden="true"/g)).toHaveLength(2)
    expect(html).not.toContain(">Per event<") // the others aren't text (a test's getByText found a kind twice)
    expect(rule(".fr-menu-choice > span:not([data-chosen])").visibility).toBe("hidden")
  })

  it("says a value that isn't among the options as it is", () => {
    expect(renderToStaticMarkup(<MenuChoice options={options} value="Lab" />)).toMatch(/<span data-chosen="">Lab<\/span>/)
  })

  it("has no width of its own, ends in … if its row is narrower, and is a switch's height", () => {
    const button = rule(".fr-menu-button")
    expect(button["min-width"]).toBeUndefined()
    expect(button["max-width"]).toBe("100%")
    expect(rule(".fr-menu-choice > span")["text-overflow"]).toBe("ellipsis")
    const [top, , bottom = top] = button.padding.split(" ").map((p) => Number.parseFloat(p))
    expect(top + bottom + Number.parseFloat(button["line-height"])).toBe(Number.parseFloat(rule(".fr-switch").height))
  })

  it("is the one the pigment menu uses too, with no width of its own", () => {
    const pigments = read("settings/CalendarsSection.tsx")
    expect(pigments).toContain("<MenuChoice")
    expect(pigments).not.toMatch(/fr-menu-button[^>]*minWidth/)
  })
})

describe("the calendars table (glass box)", () => {
  const table = read("settings/Calendars.tsx")

  it("is one grid whose rows are subgrids, its columns as wide as their heads or controls", () => {
    expect(table).not.toMatch(/gridTemplateColumns/) // the fixed 36+150+150+72+72px no panel under 528px could hold
    expect(rule(".fr-cal-grid")["grid-template-columns"]).toBe("36px minmax(0, 1fr) auto auto auto")
    expect(rule(".fr-cal-row")["grid-template-columns"]).toBe("subgrid")
    expect(rule(".fr-cal")["container-type"]).toBe("inline-size")
  })

  it("in a narrow panel puts the name on a line of its own and the controls under the heads", () => {
    const narrow = container("@container (max-width: 460px)")
    expect(rule(".fr-cal-row > .fr-cal-name", narrow)["grid-column"]).toBe("2 / -1")
    for (const part of ["kind", "skip", "edit"]) expect(rule(`.fr-cal-row > .fr-cal-${part}`, narrow)["grid-row"]).toBe("2")
  })

  it("gives every row's parts their column", () => {
    for (const part of ["name", "kind", "skip", "edit"]) expect(table.match(new RegExp(`className="fr-cal-${part}"`, "g"))?.length).toBeGreaterThanOrEqual(2) // the head and the row
  })
})

describe("a settings card's body (glass box)", () => {
  it("is indented past the icon, but not on a phone, where the indent would leave too little room", () => {
    expect(read("settings/Integrations.tsx")).not.toContain("paddingLeft: 50")
    expect(rule(".fr-card-body")["padding-left"]).toBe("50px")
    expect(css).toMatch(/@media \(max-width: 560px\) \{\s*\.fr-card-body \{\s*padding-left: 0;/)
  })
})

describe("the plan's blocks and a month's days (glass box)", () => {
  // 15 Nov (the user: "Title and details"): a tall block's time and place wrap to the lines it has; a short one still
  // ends its one line in … (a line clamp, plan/lines.ts)
  it("end a block's time line in … rather than cutting it, wrapping first when the block has the height", () => {
    const line = read("plan/Pieces.tsx").slice(read("plan/Pieces.tsx").indexOf("function TimeLine"))
    expect(line.slice(0, line.indexOf("\n}\n"))).toContain("...clamped(lines)")
    expect(clamped(1)).toMatchObject({ display: "-webkit-box", WebkitLineClamp: 1, overflow: "hidden", overflowWrap: "anywhere" })
  })

  // 15 Nov, the layout check at 390px: "Now 12:30pm–1pm" lost its last 6px (only seen when the check ran in a block)
  it("end the Now bar's time in … in a phone's width, after its '· then …' has given way", () => {
    const dock = read("now/Dock.tsx")
    expect(dock).toMatch(/const kickerTime = \{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" \}/)
    expect(dock).toMatch(/const dim = \{[^}]*flexShrink: 1000/)
    expect(dock).toContain(`<span className="tnum" style={kickerTime}>Now, until {clock(cur.end)}`)
    // its time a button of its own, inside the same line (8 Dec: a click on it changes when you started)
    expect(dock).toMatch(/<span className="tnum" style=\{kickerTime\}>\s*Timing since\{" "\}/)
    expect(dock).toMatch(/<span className="tnum" style=\{kickerTime\}>\s*Now \{clock\(cur.start\)\}/)
  })

  // 15 Nov: the day view's side column, scrolling once it left room for the Now bar, let its rows shrink
  it("keep the day view's side column rows their height when it scrolls", () => {
    expect(read("plan/DayAside.tsx")).toMatch(/<aside\s+className="fr-scroll-column"/)
  })

  // 16 Nov, the layout check at 390px: the header's notice pill shrank to 6px under the Show button
  it("keep the plan header's notice pill whole in a phone's width", () => {
    const page = read("plan/PlanPage.tsx")
    // and in a window a little wider, where its words were squeezed to nothing (25 Dec)
    expect(page).toContain("const small = layout.tight || layout.main < BREAKS_WORD_MIN")
    expect(page).toMatch(/<span ref=\{box\} style=\{\{[^}]*flex: small \? "none" : "0 1 auto"/)
    // and the room for it: the pill's sides and the date's least width, a few pixels each, in a phone's width
    expect(page).toContain('...(small ? { padding: "4px 6px" } : {})')
    expect(page).toContain("minWidth: layout.tight ? 40 : 48")
  })

  // 16 Nov, the layout check with a busier Inbox: its list scrolled and let every message shrink
  it("keep the Inbox's messages their height when the list scrolls", () => {
    expect(read("inbox/InboxPage.tsx")).toMatch(/role="list" aria-label="Waiting for you"[^>]*className="fr-scroll-column"/)
  })

  it("in a day too narrow for them, drop a thing's time and the word 'due', keeping the title and the count", () => {
    const month = read("plan/MonthView.tsx")
    // a week never shorter than its fullest day: a least height, and none given
    expect(rule(".fr-month-week")).toEqual({ "min-height": "max(132px, calc(100cqh / 6))" })
    expect(month).toContain('<div key={start} className="fr-row fr-month-week" style={COLUMNS}>')
    expect(month).toContain('const COLUMNS = { display: "grid", gridTemplateColumns: "repeat(7, minmax(0,1fr))" } as const')
    expect(month).toContain('className="fr-hover-accent fr-month-day"')
    expect(month).toContain('className="tnum fr-month-time"')
    expect(rule(".fr-month-day")["container-type"]).toBe("inline-size")
    const narrow = container("@container (max-width: 96px)")
    expect(narrow).toMatch(/\.fr-month-time,\s*\.fr-month-day \.fr-due-word \{\s*display: none;/)
    const html = renderToStaticMarkup(<DueCount dues={[{ item_id: 1, title: "CS A4", due: "2026-11-05T23:59" }]} onPick={() => {}} />)
    expect(html).toContain('<span class="tnum">1<span class="fr-due-word"> due</span></span>')
  })
})

// 22 Dec, the layout check: "moved from Thu 7:45pm" ran 33px past its block in a narrow column of the week, cut
// mid-word, while you try a changed plan; its other one-line rows end in "…".
describe("a block's one-line rows", () => {
  it("end in an ellipsis, each of them, never cut mid-word", () => {
    const pieces = readFileSync(join(__dirname, "../plan/Pieces.tsx"), "utf8")
    const rows = pieces.split("\n").filter((l) => /<div style=.*whiteSpace: "nowrap"/.test(l))
    expect(rows.length).toBeGreaterThan(1)
    for (const row of rows) expect(row).toMatch(/overflow: "hidden".*textOverflow: "ellipsis"|textOverflow: "ellipsis".*overflow: "hidden"/)
  })
})

// 24 Dec, the audit: on a phone or in a half-screen window the menus of a row took all of it, and the boxes to type in,
// or the event's name, were left a few pixels or none. By the row's own width: Settings is one column or two.
describe("rows whose menus go under their names when there's no room beside (glass box)", () => {
  it("a category's name and color, then its words, then its buttons; the filter alike", () => {
    const source = read("settings/CalendarsSection.tsx")
    expect(source.match(/className="fr-cat(-row|)"/g)).not.toBeNull()
    expect(source.match(/<div className="fr-cat-row">/g)).toHaveLength(2) // each category's, and the filter's
    expect(rule(".fr-cat")["container-type"]).toBe("inline-size")
    expect(rule(".fr-cat-row")["grid-template-columns"]).toBe("minmax(0, 0.8fr) minmax(0, 1.2fr) auto auto")
    const narrow = container("@container (max-width: 480px)")
    expect(rule(".fr-cat-row", narrow)["grid-template-columns"]).toBe("minmax(0, 1fr) auto")
    expect(rule(".fr-cat-row > :nth-child(2)", narrow)).toEqual({ "grid-column": "1 / -1", "grid-row": "2" })
    expect(rule(".fr-cat-row > :nth-child(3)", narrow)).toEqual({ "grid-column": "2", "grid-row": "1" })
    expect(rule(".fr-cat-row > :nth-child(4)", narrow)).toEqual({ "grid-column": "1 / -1", "grid-row": "3" })
  })

  it("an event found in your calendars: its name and count, then its tag and kind", () => {
    const source = read("settings/RepeatImport.tsx")
    expect(source).not.toMatch(/gridTemplateColumns/)
    expect(rule(".fr-import")["container-type"]).toBe("inline-size")
    expect(rule(".fr-import-row")["grid-template-columns"]).toBe("18px minmax(0, 1fr) auto auto 56px")
    expect(rule(".fr-import-menus").display).toBe("contents")
    const narrow = container("@container (max-width: 520px)")
    expect(rule(".fr-import-row", narrow)["grid-template-columns"]).toBe("18px minmax(0, 1fr) auto")
    expect(rule(".fr-import-menus", narrow)).toMatchObject({ display: "flex", "grid-column": "2 / -1", "grid-row": "2" })
  })

  it("a setting's controls under its name when Settings says there's no room beside", () => {
    expect(css).toMatch(/\[data-tight\] \.fr-stack,\s*\[data-stacked\] \.fr-stack \{\s*grid-template-columns: minmax\(0, 1fr\) !important;/)
  })
})

// 24 Dec, the audit: the toasts stood over the ✕ of a to-do's details and of the drawer, their Undo right on it: a
// click to close the panel took back the change just made in it. They stand beside what's open at the right, or at the
// foot where it fills the page. (Which it is, the page says: todo/TodoPage.narrow.test.tsx, todo/DrawerFrame.test.tsx.)
describe("the toasts beside what's open at the right (glass box)", () => {
  const px = (value: string) => Number(/(\d+)px/.exec(value)?.[1])
  const foot = (selector: string) => {
    const at = css.search(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\.fr-toasts[^{]*\\{[^}]*top: auto`))
    expect(at, `${selector}: at the foot`).toBeGreaterThan(-1)
    return css.slice(at, css.indexOf("}", at))
  }
  it("a to-do's details beside the list: clear of the panel's width and margin", () => {
    const wide = px(/data-open=[^\n]*minmax\(0,1fr\) (\d+px)/.exec(read("todo/TodoPage.tsx"))?.[1] ?? "")
    expect(wide).toBe(400)
    expect(px(rule('body:has(.fr-todo-split[data-open="beside"]) .fr-toasts').right)).toBeGreaterThanOrEqual(wide + 12 + 8)
  })
  it("the drawer beside the calendar: clear of it, however wide you've made it, and of a block's card over it", () => {
    const { right } = rule("body:has(.fr-drawer:not([data-over])) .fr-toasts")
    expect(right).toContain("var(--fr-drawer-room")
    expect(px(right)).toBe(px(rule("body:has(.fr-block-card) .fr-toasts").right))
  })
  it("at the foot, above the Now bar, once the details, the drawer or a card fill the page", () => {
    for (const what of ['body:has(.fr-todo-split[data-open="alone"])', "body:has(.fr-drawer[data-over])", "body:has(.fr-block-card)"]) expect(foot(what)).toContain("var(--fr-dock")
  })
})

// 24 Dec, the audit: the 14 Nov fix for tabs squeezed into each other held only in a window under 620px, and from
// there to about 800px Insights' "This week" and "2 weeks" still broke in two
describe("a page's title row in a window of middle width", () => {
  it("keeps its tabs whole at every width, and scrolls sideways when even they don't fit", () => {
    expect(rule(".fr-page-head .fr-seg")).toMatchObject({ "flex-shrink": "0", "max-width": "none" })
    expect(rule(".fr-page-head")).toMatchObject({ "overflow-x": "auto", "scrollbar-width": "none" })
  })
  it("a note beside Insights' tabs gives way first, ending in an ellipsis", () => {
    const note = read("insights/InsightsPage.tsx").match(/className="fr-kicker fr-head-note" style=\{\{([^}]*)\}\}/)?.[1]
    expect(note).toMatch(/minWidth: 0/)
    expect(note).toMatch(/overflow: "hidden"/)
    expect(note).toMatch(/textOverflow: "ellipsis"/)
  })
})

// 24 Dec, the audit: "What Friday learned" kept up to 190px for each name, so on a phone its sentence had 70 to 100
describe("what Friday learned, on a phone", () => {
  it("has its sentence on a line of its own, as wide as the row", () => {
    expect(rule("[data-tight] .fr-learned-row")).toEqual({ "grid-template-columns": "20px minmax(0, 1fr) auto !important" })
    expect(rule("[data-tight] .fr-learned-row > .fr-learned-said")).toEqual({ "grid-column": "2 / -1", "grid-row": "2" })
    const page = read("insights/Learned.tsx")
    expect(page).toContain('className="fr-row fr-learned-row"')
    expect(page).toContain('className="fr-learned-said"')
  })
})

// 24 Dec, the audit: with a timer going, each row of a break day's list has Switch and Alongside (191px), and beside
// the hours in a 720px window the thing's name was left 15px: a column of letters
describe("a break day's row with both its buttons", () => {
  const row = read("breaks/BreakDay.tsx").split("function Row(")[1]
  it("keeps 120px for the name, the buttons under it when they don't fit beside", () => {
    expect(row).toContain('gridTemplateColumns: "16px 3px minmax(0,1fr)"') // no column of the buttons' own
    expect(row).toMatch(/display: "flex", flexWrap: "wrap"[^}]*\}\}>\s*<span style=\{\{[^}]*flex: "1 1 120px"[^}]*minWidth: 0/)
  })
  it("in the narrowest list, the buttons go one under the other, not past the edge", () => {
    expect(row).toMatch(/\{!thing\.ticked && !thing\.done \? \(\s*<span style=\{\{ display: "flex", flexWrap: "wrap", gap: 4 \}\}>/)
  })
})
