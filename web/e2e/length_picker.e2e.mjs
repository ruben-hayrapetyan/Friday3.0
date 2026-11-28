// Length pickers (on the projects, exams and settings pages): every place a length is picked opens the same popup, common amounts
// and an "Or type" box; the box sits wholly inside the popup, its hint whole, and a typed length is kept (28 Nov, the
// user's screenshot: a project step's "Or type" box ran past the popup's right edge. The layout check after each click,
// scripts/browser.mjs LAYOUT, says so of anything running out of a popup's sides; it had looked only at words in menus).

const TITLE = "E2E Lengths essay"
const STEP = `${TITLE}: outline`

/** The open length popup's typed box and the popup, measured: inside its sides, and its hint not cut. */
const MEASURE = (label) => `(() => {
  const box = document.querySelector(${JSON.stringify(`input[aria-label="${label}, typed"]`)})
  const pop = box?.closest("[role=dialog]")
  if (!box || !pop) return null
  const b = box.getBoundingClientRect(), p = pop.getBoundingClientRect(), c = getComputedStyle(box)
  const ruler = document.createElement("span")
  ruler.style.cssText = "position:absolute;visibility:hidden;white-space:pre;font:" + c.font
  ruler.textContent = box.placeholder
  document.body.append(ruler)
  const hint = ruler.getBoundingClientRect().width
  ruler.remove()
  const room = b.width - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight) - parseFloat(c.borderLeftWidth) - parseFloat(c.borderRightWidth)
  return JSON.stringify({ inside: b.left >= p.left - 1 && b.right <= p.right + 1, hintWhole: hint <= room + 1, box: [Math.round(b.left), Math.round(b.right)], popup: [Math.round(p.left), Math.round(p.right)], hint: Math.round(hint), room: Math.round(room) })
})()`

async function fits(until, expect, label) {
  const got = JSON.parse(await until(MEASURE(label), 10_000, `the "Or type" box of ${label}`))
  expect(got.inside, `${label}: the typed box runs out of its popup: ${JSON.stringify(got)}`)
  expect(got.hintWhole, `${label}: the typed box's hint is cut: ${JSON.stringify(got)}`)
}

export default [
  {
    name: "a project step's length: the Or type box inside its popup, and 100h typed is kept (the user's screenshot)",
    async run({ open, click, type, until, q, c, day, expect }) {
      const made = (await c("add", { title: TITLE, preset: "Project", due: `${day(40)}T17:00`, firmness: "hard" })).result.item.id
      const step = (await c("add", { title: STEP, duration_min: 60, parent_id: made })).result.item.id
      await open(`/projects?id=${made}`)
      await click(`Length of ${STEP}:`) // the layout check runs after it
      await fits(until, expect, `Length of ${STEP}`)
      await type(`Length of ${STEP}, typed`, "100h", { enter: true })
      for (let end = Date.now() + 15_000; ; await new Promise((r) => setTimeout(r, 250))) {
        const item = (await q("items", { status: "all", text: STEP })).find((i) => i.id === step)
        if (item?.duration_min === 6000) break
        expect(Date.now() < end, `100h typed wasn't kept: ${item?.duration_min} min`)
      }
    },
  },
  {
    name: "a new project's length, in all: the Or type box inside its popup",
    async run({ open, click, until, expect }) {
      await open("/projects")
      await click("New project")
      await click("About how long, in all:")
      await fits(until, expect, "About how long, in all")
    },
  },
  {
    name: "a new exam's prep: the Or type box inside its popup",
    async run({ open, click, until, expect }) {
      await open("/projects")
      await click("New exam")
      await click("Prep it needs:")
      await fits(until, expect, "Prep it needs")
    },
  },
  {
    name: "a light day's work in Settings: the Or type box inside its popup",
    async run({ open, click, until, expect }) {
      await open("/settings/breaks")
      await click("Work on a light day:")
      await fits(until, expect, "Work on a light day")
    },
  },
  {
    name: "a step's length in a wider face (the Mac's mono runs wider than the test Chrome's): the box still fits",
    async run({ open, click, until, evaluate, q, expect }) {
      const step = (await q("items", { status: "all", text: STEP })).find((i) => i.title === STEP)
      expect(step, "the step from the first test is gone")
      await open(`/projects?id=${step.parent_id}`)
      await evaluate(`(() => { const s = document.createElement("style"); s.textContent = ":root { --fr-mono: 'Courier New', monospace } .fr-float, .fr-float * { letter-spacing: 0.08em !important }"; document.head.append(s); return true })()`)
      await click(`Length of ${STEP}:`)
      await fits(until, expect, `Length of ${STEP}`)
    },
  },
]
