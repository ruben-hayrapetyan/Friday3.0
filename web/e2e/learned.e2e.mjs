// The switch for lengths from what you timed (tests/features.toml: learned), on Insights → Trends: on from the start
// (22 Dec), off and on again there; the server keeps it, new lengths follow it, and the page says what's in use, in the
// switch's line and under What Friday learned → So far.

const durations = async (q) => (await q("learning")).durations
const waitFor = async (check, ms = 10_000) => {
  for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 250))) {
    const found = await check()
    if (found) return found
  }
  return null
}
const switchOn = `document.querySelector("[aria-label='Learn lengths from what I timed']")?.getAttribute("aria-checked")`
let was

export default [
  {
    name: "off: new lengths are each kind's usual one, and it stays so on a new load",
    async run({ open, click, has, until, q, expect }) {
      was = await durations(q)
      expect(was?.in_use && was.n > 0, `nothing timed in the sample, or not in use: ${JSON.stringify(was)}`)
      await open("/insights?tab=trends")
      await has(`From the ${was.n} finished things you timed, those most like it first.`)
      await has(`In use from ${was.n} finished things you timed`)
      expect((await until(switchOn, 3000)) === "true", "the switch doesn't show on")
      await click("Learn lengths from what I timed")
      await has("Off: each kind’s usual length.")
      await has(`Off: ${was.n} finished things timed, not used`)
      expect(await waitFor(async () => !(await durations(q)).in_use), "the server still uses what was timed")
      await open("/insights?tab=trends")
      await has("Off: each kind’s usual length.")
      expect(await until(`${switchOn} === "false"`, 3000), "the switch shows on after a new load")
    },
  },
  {
    name: "on again: new lengths come from what was timed",
    async run({ open, click, has, q, expect }) {
      await open("/insights?tab=trends")
      await click("Learn lengths from what I timed")
      await has(`In use from ${was.n} finished things you timed`)
      expect(await waitFor(async () => (await durations(q)).in_use), "the server doesn't use what was timed")
    },
  },
  {
    name: "the hours plans slip in are switched by the server alone; an unknown module is refused",
    async run({ q, c, request, expect }) {
      const on = await c("learn_module", { module: "energy", use: true })
      expect(/good and bad hours/.test(on.result.message), on.result.message)
      const off = await c("learn_module", { module: "energy", use: false })
      expect(/good and bad hours|Off/.test(off.result.message), off.result.message)
      expect((await q("learning")).energy.in_use === false, "energy left in use")
      const bad = await request("POST", "/api/c/learn_module", { module: "naps", use: true })
      expect(bad.status === 422, JSON.stringify(bad))
    },
  },
]
