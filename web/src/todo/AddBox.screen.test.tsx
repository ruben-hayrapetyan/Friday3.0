// Adding a to-do on the To-do page: a section's add line read as you type ("essay 3h due fri"), its chips that set
// each field yourself (kind, tag, due, length, repeat), the question when there's no due date, Shift-Enter from any
// field, Escape, the Long term list and the AI fallback for a line the grammar can't read.
import { configure, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { friday, holdCommand, openFriday, sent, slowQuery, waitForSent } from "@/test/friday"
import { DEFAULT_VIEW } from "./todoView"

// A real server, replanning after each change: a moment longer than the default second to answer.
configure({ asyncUtilTimeout: 5000 })

const TIP = ": click for everything about it, double-click the title to rename"
const row = (title: string) => screen.findByTitle(`${title}${TIP}`, {}, { timeout: 10_000 })
/** The page once its list has loaded: an add sent before that is read over by the list's first answer. */
async function todo(route = "/todo") {
  const f = await openFriday(route)
  await screen.findAllByRole("checkbox", { name: "Mark done" }, { timeout: 10_000 }).catch(() => null)
  return f
}
/** A chip under the line, by what it's for. */
const chip = (tip: string) => screen.getByTitle(tip)
/** The open chip's panel, by its tip. */
const panel = (tip: string) => screen.getByText(tip, { selector: "span" }).parentElement as HTMLElement

// the To-do page's view is kept with your settings (todo_view), so one test's Show done or grouping would be the next's
afterEach(async () => {
  await friday.c("settings_set", { key: "todo_view", value: DEFAULT_VIEW })
})

describe("the add line", () => {
  it("reads a line as you type it, fills in its section's kind, and adds it on Enter", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add an assignment…")
    // a day three ahead: a day name that is today's means today, and its chip shows only the time
    const day = new Date(Date.now() + 3 * 86_400_000).toLocaleDateString("en-US", { weekday: "short" })
    await user.type(line, `essay 3h due ${day.toLowerCase()}`)
    expect(screen.getByText("↵ add · ⇧↵ from any field")).toBeTruthy()
    await waitFor(() => expect(chip("How long it takes").textContent).toBe("3h, yours")) // whose it is (24 Dec, change 7)
    expect(chip("What sort of work").textContent).toBe("Assignment")
    await waitFor(() => expect(chip("When it's due").textContent).toMatch(new RegExp(`^Due ${day}`)))
    expect(chip("How often it comes back").textContent).toBe("Once")
    expect(chip("What it belongs to").textContent).toBe("No tag")
    // With a due, whether there's time for it shows by itself.
    expect((await screen.findAllByText(/Checking whether you have time…|fits|late|tight|time/i)).length).toBeGreaterThan(0)
    await user.keyboard("{Enter}")
    const sent = await waitForSent("add")
    expect(sent.body).toEqual({ text: `essay 3h due ${day.toLowerCase()}`, preset: "Assignment" })
    const added = await row("essay")
    expect(within(added).getByText("new")).toBeTruthy()
    expect((line as HTMLInputElement).value).toBe("")
  })

  // 24 Nov, the speed tests: ten lines typed fast, one added. The line stayed in the box until the server answered,
  // so the next one was typed onto it, its Enter ignored, and both wiped when the answer came.
  it("is empty the moment a line is sent: the next is typed and sent meanwhile, and what's typed stays", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add an assignment…") as HTMLInputElement
    const held = holdCommand("add")
    try {
      await user.type(line, "fast one due fri 5pm{Enter}")
      await waitFor(() => expect(line.value).toBe(""))
      await user.type(line, "fast two due fri 5pm{Enter}")
      await waitFor(() => expect(line.value).toBe(""))
      await user.type(line, "fast thr")
      held.release()
      await row("fast one")
      await row("fast two")
      expect(line.value).toBe("fast thr")
      // each once; let go together, either may be there first (27 Dec, on a busy computer)
      expect(sent.filter((s) => s.name === "add").map((s) => (s.body as { text: string }).text).sort()).toEqual(["fast one due fri 5pm", "fast two due fri 5pm"])
    } finally {
      held.restore()
    }
  })

  it("adds lines in the order you typed them, however long one takes to be read (27 Dec)", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add an assignment…") as HTMLInputElement
    const restore = slowQuery("parse", "slow one", 1200)
    try {
      for (const words of ["slow one", "quick two", "quick three"]) await user.type(line, `${words} due fri 5pm{Enter}`)
      for (const title of ["slow one", "quick two", "quick three"]) await row(title)
      expect(sent.filter((s) => s.name === "add").map((s) => (s.body as { text: string }).text)).toEqual(["slow one", "quick two", "quick three"].map((w) => `${w} due fri 5pm`))
      const ids = await waitFor(async () => {
        const items = await friday.q<{ id: number; title: string }[]>("items")
        const found = ["slow one", "quick two", "quick three"].map((title) => items.find((i) => i.title === title)?.id ?? 0)
        expect(Math.min(...found)).toBeGreaterThan(0)
        return found
      })
      expect(ids).toEqual([...ids].sort((a, b) => a - b)) // and Friday has them in that order
    } finally {
      restore()
    }
  })

  it("asks first when there's no due date, and Yes adds it as it is", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add an errand…")
    await user.type(line, "return library books{Enter}")
    const ask = await screen.findByRole("group", { name: "No due date" })
    expect(within(ask).getByText("No due date. Add it anyway?")).toBeTruthy()
    await user.click(within(ask).getByRole("button", { name: /Yes, add/ }))
    const sent = await waitForSent("add")
    expect(sent.body).toEqual({ text: "return library books", preset: "Errand" })
    expect(await row("return library books")).toBeTruthy()
  })

  it("takes the due typed in the question, and Cancel or typing on closes it", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add an errand…")
    await user.type(line, "mail postcard{Enter}")
    let ask = await screen.findByRole("group", { name: "No due date" })
    await user.click(within(ask).getByRole("button", { name: "Cancel" }))
    expect(screen.queryByRole("group", { name: "No due date" })).toBeNull()
    await user.type(line, "{Enter}")
    await screen.findByRole("group", { name: "No due date" })
    await user.type(line, "s")
    expect(screen.queryByRole("group", { name: "No due date" })).toBeNull()
    await user.type(line, "{Enter}")
    ask = await screen.findByRole("group", { name: "No due date" })
    await user.type(within(ask).getByRole("textbox", { name: "Due" }), "tomorrow{Enter}")
    const sent = await waitForSent("add")
    expect(sent.body).toMatchObject({ text: "mail postcards", preset: "Errand", due: expect.stringMatching(/T23:59$/) })
  })

  it("adds without a due when Enter is pressed again in the question", async () => {
    const { user } = await todo()
    await user.type(screen.getByLabelText("Add anything else…"), "tidy desk{Enter}")
    const ask = await screen.findByRole("group", { name: "No due date" })
    await user.type(within(ask).getByRole("textbox", { name: "Due" }), "{Enter}")
    expect((await waitForSent("add")).body).toEqual({ text: "tidy desk" })
  })

  it("sets the kind, the tag and the due from their chips, each pinned, and Shift-Enter adds it", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add anything else…")
    await user.type(line, "rocket fins")
    await user.click(chip("What sort of work"))
    await user.click(within(panel("What sort of work")).getByRole("button", { name: "Errand" }))
    expect(chip("What sort of work").textContent).toBe("Errand")
    await user.click(chip("What it belongs to"))
    await user.click(within(panel("What it belongs to")).getByRole("button", { name: "Rocketry" }))
    expect(chip("What it belongs to").textContent).toBe("Rocketry")
    await user.click(chip("When it's due"))
    await user.click(within(panel("When it's due")).getByRole("button", { name: "In a week" }))
    expect(chip("When it's due").textContent).toMatch(/^Due /)
    // A second click on a chip closes its panel.
    await user.click(chip("How often it comes back"))
    expect(screen.getByText("Once.")).toBeTruthy()
    await user.click(chip("How often it comes back"))
    expect(screen.queryByText("Once.")).toBeNull()
    await user.keyboard("{Shift>}{Enter}{/Shift}")
    const sent = await waitForSent("add")
    expect(sent.body).toMatchObject({ text: "rocket fins", preset: "Errand", area: "Rocketry", due: expect.stringMatching(/T23:59$/) })
  })

  it("sets the length from its chip: a quick pick, one typed, a short one, or Friday's guess", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add anything else…")
    await user.type(line, "stretch due tomorrow")
    await user.click(chip("How long it takes"))
    const lengths = panel("How long it takes")
    expect(within(lengths).getByText("Friday decides", { selector: "span" })).toBeTruthy()
    await user.click(within(lengths).getByRole("button", { name: "5m" }))
    expect(within(lengths).getByText("Planned in a 15-minute slot, the smallest Friday places.")).toBeTruthy()
    await user.click(within(lengths).getByRole("button", { name: "2h" }))
    expect(chip("How long it takes").textContent).toBe("2h, yours")
    const typed = within(lengths).getByRole("textbox", { name: "Length" })
    await user.clear(typed)
    await user.type(typed, "nonsense")
    expect(within(lengths).getByText("Can't read that as a length")).toBeTruthy()
    expect(typed.getAttribute("aria-invalid")).toBe("true")
    await user.clear(typed)
    await user.type(typed, "45{Enter}")
    expect(chip("How long it takes").textContent).toBe("45m, yours")
    await user.click(within(lengths).getByRole("button", { name: "Friday decides" }))
    await waitFor(() => expect(chip("How long it takes").textContent).toMatch(/^~\d+[hm].*: \d+[hm].* to \d/)) // Friday's, and how sure
    await user.click(within(lengths).getByRole("button", { name: "30m" }))
    // Shift-Enter from inside the panel adds it too.
    within(lengths).getByRole("textbox", { name: "Length" }).focus()
    await user.keyboard("{Shift>}{Enter}{/Shift}")
    const sent = await waitForSent("add")
    expect(sent.body).toMatchObject({ text: "stretch due tomorrow", duration_min: 30 })
  })

  it("Friday decides in the add box: added with a length of Friday's, not with none", async () => {
    const { user } = await todo()
    await user.type(screen.getByLabelText("Add anything else…"), "varnish the canoe due tomorrow")
    await user.click(chip("How long it takes"))
    const lengths = panel("How long it takes")
    await user.click(within(lengths).getByRole("button", { name: "2h" }))
    await user.click(within(lengths).getByRole("button", { name: "Friday decides" }))
    within(lengths).getByRole("textbox", { name: "Length" }).focus()
    await user.keyboard("{Shift>}{Enter}{/Shift}")
    await waitForSent("add")
    await waitFor(async () => {
      const made = (await friday.q<{ title: string; duration_min: number | null; length_by: string }[]>("items", { status: "all" })).find((i) => i.title.toLowerCase() === "varnish the canoe")
      expect(made?.duration_min).toBeGreaterThan(0)
      expect(made?.length_by).toBe("friday")
    })
  })

  it("sets how often it comes back: quick picks, chosen days, times a week, and when it ends", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add anything else…")
    await user.type(line, "water plants")
    await user.click(chip("How often it comes back"))
    const repeat = () => panel("How often it comes back")
    await user.click(within(repeat()).getByRole("button", { name: "Every day" }))
    expect(within(repeat()).getByText("Every day.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Weekdays" }))
    expect(within(repeat()).getByText("Every weekday.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Every week" }))
    expect(within(repeat()).getByText("Every week.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Every other week" }))
    expect(within(repeat()).getByText("Every other week.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Every month" }))
    expect(within(repeat()).getByText("Every month.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Once" }))
    expect(within(repeat()).getByText("Once.")).toBeTruthy()
    // Days: Monday, then Wednesday, then Monday off again.
    await user.click(within(repeat()).getByRole("button", { name: "Monday" }))
    await user.click(within(repeat()).getByRole("button", { name: "Wednesday" }))
    expect(within(repeat()).getByText("Every Mon, Wed.")).toBeTruthy()
    // said by name, and which are on (23 Dec, the audit: "T, T" and a color)
    expect(within(repeat()).getAllByRole("button", { name: /day$/, pressed: true }).map((b) => b.getAttribute("aria-label"))).toEqual(["Monday", "Wednesday"])
    expect(chip("How often it comes back").textContent).toBe("Every Mon, Wed")
    await user.click(within(repeat()).getByRole("button", { name: "Monday" }))
    expect(within(repeat()).getByText("Every Wed.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "After 5 times" }))
    expect(within(repeat()).getByText("Every Wed, 5 times.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Never" }))
    expect(within(repeat()).getByText("Every Wed.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Wednesday" }))
    expect(within(repeat()).getByText("Once.")).toBeTruthy()
    // Times a week: Friday picks the days.
    await user.click(within(repeat()).getByRole("button", { name: "3× a week" }))
    expect(within(repeat()).getByText("3 times a week. Friday picks the days.")).toBeTruthy()
    expect(chip("How often it comes back").textContent).toBe("3× a week")
    await user.click(within(repeat()).getByRole("button", { name: "Times a week" }))
    await user.click(within(repeat()).getByRole("button", { name: "More" }))
    expect(within(repeat()).getByText("4 times a week")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Fewer" }))
    await user.click(within(repeat()).getByRole("button", { name: "Fewer" }))
    expect(within(repeat()).getByText("2 times a week")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "After 10 times" }))
    expect(within(repeat()).getByText("2 times a week, 10 times. Friday picks the days.")).toBeTruthy()
    // More or fewer keeps when it ends (audit, 12 Nov: it went back to never, the chip still on "After 10 times")
    await user.click(within(repeat()).getByRole("button", { name: "More" }))
    expect(within(repeat()).getByText("3 times a week, 10 times. Friday picks the days.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "Fewer" }))
    expect(within(repeat()).getByText("2 times a week, 10 times. Friday picks the days.")).toBeTruthy()
    await user.click(within(repeat()).getByRole("button", { name: "On days" }))
    // A repeat needs no due: Enter adds it without asking.
    await user.click(line)
    await user.keyboard("{Enter}")
    const sent = await waitForSent("add")
    expect(sent.body).toMatchObject({ text: "water plants", every: "rrule:FREQ=WEEKLY;COUNT=10", per_window: 2 })
  })

  // 23 Dec, the audit: "gym every blue moon" was added once, and "essay due flurbday 5pm" as an event today at 5pm,
  // neither with a word about it.
  it("says what of the line Friday doesn't know, until it's put right or set by its chip", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add anything else…")
    await user.type(line, "gym every blue moon ~1h")
    expect(await screen.findByText("“every blue” isn't a repeat Friday knows, so it won't repeat")).toBeTruthy()
    await user.click(chip("How often it comes back"))
    await user.click(within(panel("How often it comes back")).getByRole("button", { name: "Every month" }))
    expect(screen.queryByText(/Friday knows/)).toBeNull()
    await user.keyboard("{Escape}")
    await user.clear(line)
    await user.type(line, "essay due flurbday 5pm")
    expect(await screen.findByText("“flurbday” isn't a day Friday knows, so it has no due")).toBeTruthy()
    await user.clear(line)
    // 23 Dec, after the audit: this was an event today at 7pm
    await user.type(line, "party feb 30 7pm")
    expect(await screen.findByText("“feb 30” isn't a day Friday knows, so it's left in the title")).toBeTruthy()
    await user.clear(line)
    await user.type(line, "essay due friday, 2h")
    await waitFor(() => expect(chip("When it's due").textContent).toMatch(/^Due /))
    expect(screen.queryByText(/Friday knows/)).toBeNull()
  })

  it("clears the line with Escape, and a second Escape leaves it", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add a reading…") as HTMLInputElement
    await user.type(line, "ch 4")
    expect(screen.getByTitle("What sort of work")).toBeTruthy()
    await user.keyboard("{Escape}")
    expect(line.value).toBe("")
    expect(screen.queryByTitle("What sort of work")).toBeNull()
    expect(document.activeElement).toBe(line)
    await user.keyboard("{Escape}")
    expect(document.activeElement).not.toBe(line)
  })

  it("puts a tag section's add in its tag, unless the line names another", async () => {
    const { user } = await todo()
    await user.click(screen.getByRole("button", { name: "View options" }))
    await user.click(screen.getByRole("button", { name: "By tag" }))
    await user.click(screen.getByRole("button", { name: "View options" }))
    const line = await screen.findByLabelText("Add to CHEM 2090…")
    await user.type(line, "titration prelab due tomorrow")
    await waitFor(() => expect(chip("What it belongs to").textContent).toBe("CHEM 2090"))
    await user.keyboard("{Enter}")
    expect((await waitForSent("add")).body).toEqual({ text: "titration prelab due tomorrow", area: "CHEM 2090" })
  })

  // 25 Dec: null isn't said, so the tag the line names came back on what was added
  it("sends No tag, picked, as none, whatever the line names", async () => {
    const { user } = await todo()
    await user.type(screen.getByLabelText("Add an assignment…"), "CHEM 2090 prelab due tomorrow")
    await waitFor(() => expect(chip("What it belongs to").textContent).toBe("CHEM 2090"))
    await user.click(chip("What it belongs to"))
    await user.click(within(panel("What it belongs to")).getByRole("button", { name: "No tag" }))
    expect(chip("What it belongs to").textContent).toBe("No tag")
    await user.click(screen.getByLabelText("Add an assignment…"))
    await user.keyboard("{Enter}")
    expect((await waitForSent("add")).body).toEqual({ text: "CHEM 2090 prelab due tomorrow", preset: "Assignment", area: "" })
    expect(await row("CHEM 2090 prelab")).toBeTruthy()
  })

  it("adds on the Long term list without asking for a due, kept there", async () => {
    const { user } = await todo("/todo?list=Long%20term")
    const line = await screen.findByLabelText("Add anything else…")
    await user.type(line, "learn to weld{Enter}")
    const sent = await waitForSent("add")
    expect(sent.body).toEqual({ text: "learn to weld", long_term: true })
    expect(screen.queryByRole("group", { name: "No due date" })).toBeNull()
    expect(await row("learn to weld")).toBeTruthy()
  })

  it("offers the AI for a line the grammar can't read, and adds what it read", async () => {
    const { user } = await todo()
    const line = screen.getByLabelText("Add anything else…")
    await user.type(line, "zxq blorp wibble frob")
    const ask = await screen.findByRole("button", { name: /Ask AI to read this/ }, { timeout: 5000 })
    await user.click(ask)
    await waitForSent("ask_ai")
    // What it read stands in for the grammar's reading until the line changes, and Add keeps it.
    expect(await screen.findByText(/The AI read this line\. Add to keep it\./, {}, { timeout: 10_000 })).toBeTruthy()
    await user.click(line)
    await user.keyboard("{Enter}")
    const yes = await screen.findByRole("group", { name: "No due date" }).then((g) => within(g).getByRole("button", { name: /Yes, add/ })).catch(() => null)
    if (yes) await user.click(yes)
    const sent = await waitForSent("add")
    expect(sent.body).toMatchObject({ title: expect.any(String) })
    expect(sent.body).not.toHaveProperty("text")
  })

  it("reads typed dues: a time today, a day, a few days off, none, and one it can't read", async () => {
    const { user } = await todo()
    await user.type(screen.getByLabelText("Add anything else…"), "dentist")
    await user.click(chip("When it's due"))
    const due = within(panel("When it's due")).getByRole("textbox", { name: "Due" })
    expect(screen.getByText("No due date yet.")).toBeTruthy()
    await user.type(due, "in 3 days")
    // How far off it says is counted from Friday's day, which runs past midnight: "in 3 or 4 days".
    expect(screen.getByText(/→ Due .* \(in [34] days\) · Enter to set/)).toBeTruthy()
    await user.clear(due)
    await user.type(due, "in 2 hours")
    expect(screen.getByText(/→ Due .* · Enter to set/)).toBeTruthy()
    await user.clear(due)
    await user.type(due, "fri")
    expect(screen.getByText(/→ Due Fri/)).toBeTruthy()
    await user.clear(due)
    await user.type(due, "none")
    expect(screen.getByText(/→ No due date\. Friday fits it in where it costs least\. · Enter to set/)).toBeTruthy()
    await user.clear(due)
    await user.type(due, "dec 3 4pm")
    expect(await screen.findByText(/→ Due Thu, Dec 3, 4pm/, {}, { timeout: 5000 })).toBeTruthy()
    await user.clear(due)
    await user.type(due, "qqqq zzzz")
    expect(await screen.findByText("Can’t read that. Try “fri 5pm” or “oct 30”.", {}, { timeout: 5000 })).toBeTruthy()
    // Escape clears what's typed, then closes nothing more than the text.
    await user.keyboard("{Escape}")
    expect((due as HTMLInputElement).value).toBe("")
    await user.type(due, "oct 30 2027{Enter}")
    await waitFor(() => expect(chip("When it's due").textContent).toMatch(/^Due /), { timeout: 5000 })
  })

  it("sends with Shift-Enter from the due picker, with the due typed there", async () => {
    const { user } = await todo()
    await user.type(screen.getByLabelText("Add anything else…"), "pay rent")
    await user.click(chip("When it's due"))
    const due = within(panel("When it's due")).getByRole("textbox", { name: "Due" })
    await user.type(due, "tomorrow")
    await user.keyboard("{Shift>}{Enter}{/Shift}")
    const sent = await waitForSent("add")
    expect(sent.body).toMatchObject({ text: "pay rent", due: expect.stringMatching(/T23:59$/) })
  })

  it("waits for a typed due the server is still reading, then sets it", async () => {
    const { user } = await todo()
    await user.type(screen.getByLabelText("Add anything else…"), "pick up ring")
    await user.click(chip("When it's due"))
    const due = within(panel("When it's due")).getByRole("textbox", { name: "Due" })
    await user.type(due, "dec 4 3pm{Enter}")
    await waitFor(() => expect(chip("When it's due").textContent).toMatch(/^Due /), { timeout: 5000 })
    expect(friday.base).toMatch(/^http/)
  })
})
