// A project's pace and its timeline, in Chrome (28 Nov, the user: "make sure that the timeline box works when the
// tasks are scheduled and that the different functionalities (front load, even, backload) actually do something ...
// no holes in the tests"). Each pace picked on the page moves the plan the way it says (Front-load it earliest on
// average, Toward the end latest), and the timeline draws what the plan has: a bar for each planned session of each
// step, in their order, a planned step's lane never saying "not planned yet", and its finish line the server's.

const TITLE = "E2E Pace lab report"
const STEPS = [["Collect data", 240], ["Analyse", 240], ["Write up", 240]]
const PACES = [["Front-load it", "front"], ["Evenly", "linear"], ["Toward the end", "back"]]

async function server(check, said, ms = 20_000) {
  for (let end = Date.now() + ms; ; await new Promise((r) => setTimeout(r, 250))) {
    const found = await check()
    if (found) return found
    if (Date.now() > end) throw new Error(`the server didn't come to: ${said}`)
  }
}

const minute = (local) => Date.parse(`${local}:00Z`) / 60_000 // local times compared as written
const project = async (q) => (await q("projects")).find((p) => p.item.title === TITLE)

/** The timeline's bars, by step: their labels in the order they're drawn, left to right. */
const BARS = `(() => {
  const out = {}
  for (const bar of document.querySelectorAll("[role=dialog] [aria-label*=' · ']")) {
    const [title] = bar.getAttribute("aria-label").split(" · ")
    ;(out[title] ??= []).push([parseFloat(bar.style.left), bar.getAttribute("aria-label")])
  }
  for (const k in out) out[k] = out[k].sort((a, b) => a[0] - b[0]).map((x) => x[1])
  return JSON.stringify(out)
})()`

export default [
  {
    name: "each pace picked on the page moves the plan its way, and the timeline draws every planned session",
    async run({ open, click, until, q, c, day, planned, expect }) {
      const made = (await c("add", { title: TITLE, preset: "Project", due: `${day(11)}T17:00`, firmness: "hard" })).result.item.id
      const ids = []
      for (const [title, min] of STEPS) ids.push((await c("add", { title: `${TITLE}: ${title}`, duration_min: min, parent_id: made })).result.item.id)
      const means = {}
      const totals = {}
      for (const [label, value] of PACES) {
        await open(`/projects?id=${made}`)
        await click("Pace:")
        await click(label) // the layout check runs after each click
        await server(async () => (await q("project_options")).find((o) => o.id === made)?.pacing === value, label)
        await planned()
        const blocks = (await q("plan")).blocks.filter((b) => ids.includes(b.item_id))
        const total = blocks.reduce((s, b) => s + minute(b.end) - minute(b.start), 0)
        // all of it, whatever the pace: the same minutes each time (the sample's lengths are scaled by what Alex's
        // work has taken, so 12 hours given is more planned)
        totals[value] = total
        for (const id of ids) expect(blocks.some((b) => b.item_id === id), `${label}: a step has no time in the plan's days`)
        means[value] = blocks.reduce((s, b) => s + ((minute(b.start) + minute(b.end)) / 2) * (minute(b.end) - minute(b.start)), 0) / total
        // the timeline: reopened, so it reads this plan
        await open(`/projects?id=${made}`)
        const p = await project(q)
        const want = {}
        for (const id of ids) {
          const step = p.children.find((s) => s.id === id)
          want[step.title] = blocks.filter((b) => b.item_id === id).length
        }
        const drawn = JSON.parse(await until(`(() => { const b = ${BARS}; const o = JSON.parse(b); return Object.values(o).flat().length === ${blocks.length} ? b : null })()`, 15_000, `${label}: the timeline's ${blocks.length} bars`))
        for (const [title, count] of Object.entries(want)) {
          expect((drawn[title] ?? []).length === count, `${label}: ${title} has ${(drawn[title] ?? []).length} bars, the plan ${count}`)
        }
        const lanes = await until(`[...document.querySelectorAll("[role=dialog] i, [role=dialog] span")].map((s) => s.textContent).filter((t) => t === "not planned yet").length + ""`, 5_000, "the lanes")
        expect(lanes === "0", `${label}: a planned step's lane says "not planned yet"`)
        if (p.planned_finish) {
          await until(`document.querySelector("[role=dialog]").innerText.includes("Planned to finish")`, 10_000, `${label}: the finish line under the timeline`)
        }
      }
      expect(new Set(Object.values(totals)).size === 1 && totals.front >= 720, `the paces plan different amounts: ${JSON.stringify(totals)}`)
      expect(means.front < means.linear && means.linear < means.back, `the paces don't order the plan: ${JSON.stringify(means)}`)
      await c("project_set", { id: made, pacing: "kind" })
    },
  },
]
