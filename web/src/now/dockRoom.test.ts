import { describe, expect, it } from "vitest"
import { aboveDock, covered, dockRoom } from "./dockRoom"

describe("the room a page leaves for the Now bar", () => {
  it("is the page's own room, or the bar's height and a little more while it's taller", () => {
    expect(dockRoom(80)).toBe("max(80px, calc(var(--fr-dock, 0px) + 24px))")
  })
  it("counts from the bar's top to the window's foot, and nothing once the bar is gone", () => {
    expect(covered(700, 900)).toBe(200)
    expect(covered(null, 900)).toBe(0)
    expect(covered(950, 900)).toBe(0)
  })
})

describe("every page's scrolling column under the Now bar", () => {
  // 15 Nov: each had a fixed foot (40–150px) the bar outgrew with its sleep and meal rows up
  const pages = ["inbox/InboxPage.tsx", "inbox/Pane.tsx", "todo/TodoPage.tsx", "todo/TodoDetail.tsx", "projects-v2/ProjectsV2Page.tsx", "insights/InsightsPage.tsx", "insights/WeeklyReview.tsx", "body/BodyPage.tsx", "rules/RulesPage.tsx", "plan/Grid.tsx", "plan/DayAside.tsx", "plan/MonthView.tsx"]
  const sources = import.meta.glob("../**/*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>
  it.each(pages)("%s leaves the bar's room at its foot", (page) => {
    const source = sources[`../${page}`]
    expect(source).toBeDefined()
    expect(source).toContain("dockRoom(")
    expect(source).not.toMatch(/padding: "\d+px \d+px (1\d\d|[4-9]0)px"|paddingBottom: (1\d\d|[4-9]0)\b/)
  })
  // 17 Nov: a project opens in the Projects page's popup, not a page of its own; the popup stands above the bar
  // (projects-v2/popup.test.ts), so the project leaves it no room
  it("leaves out what shows only in a popup over the bar", () => {
    expect(sources["../projects-v2/ProjectsV2Page.tsx"]).toMatch(/<Popup[^>]*size="project">\s*<ProjectDetail/)
  })
})

// 3 Dec, the user's screenshot: the calendar's bar of picked blocks stood at a fixed 96px and the Now bar, 147px tall
// with "Morning routine done?" and "Breakfast?" up, covered it; what was picked and its ✕ were out of sight
describe("what floats at the window's foot, over the Now bar", () => {
  it("stands its own height up, or above the bar with a gap while the bar is taller", () => {
    expect(aboveDock(96)).toBe("max(96px, calc(var(--fr-dock, 0px) + 12px))")
  })
  const sources = import.meta.glob("../**/*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>
  it("the bars of things picked, in the list and on the calendar, stand above the bar", () => {
    const bulk = sources["../todo/Bulk.tsx"]
    expect(bulk).toMatch(/list: \{[^}]*bottom: aboveDock\(/)
    expect(bulk).toMatch(/calendar: \{[^}]*bottom: aboveDock\(/)
  })
  it("nothing fixed or floating at the foot sits at a set height the bar can outgrow", () => {
    const fixedFoot = /position: "(fixed|absolute)",[^}]*\bbottom: (9\d|1\d\d)\b/
    const offenders = Object.entries(sources)
      .filter(([file]) => !file.includes(".test.") && !file.includes("/dialogs/"))
      .filter(([, source]) => fixedFoot.test(source))
      .map(([file]) => file)
    expect(offenders).toEqual([])
  })
})
