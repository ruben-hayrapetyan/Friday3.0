// Shortcuts (tests/features.toml: shortcuts), Settings → Shortcuts: a key changed there works at once and the old one no
// longer does; one Friday uses already is swapped; one that stays as it is is refused; Friday's all come back with one
// click. In Friday's Mac app (its page handler stood in for) the three from any app show too, and one the Mac app
// couldn't take says why. Every step checked on the page and on the server.

const OWN = { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA", keys: {} }
const rowText = (action) => `document.querySelector('[data-shortcut="${action}"]')?.innerText`
const leaveFields = (until) => until(`(document.activeElement?.blur(), true)`, 2_000)
const kept = async (q) => (await q("settings")).shortcuts

async function eventually(check, ms, said, wait) {
  for (let end = Date.now() + ms; ; await wait(200)) {
    if (await check()) return
    if (Date.now() > end) throw new Error(`waited ${ms / 1000}s for ${said}`)
  }
}

export default [
  {
    name: "a key changed in Settings works at once, and the old one no longer does",
    async run({ open, click, has, until, press, q, c, expect, wait }) {
      await open("/settings/shortcuts")
      await has("Click a shortcut to change it")
      await click("Change Shove: take time back")
      await has("Press the new keys")
      await press("x")
      await eventually(async () => (await kept(q)).keys.shove === "x", 10_000, "the new key on the server", wait)
      await until(`${rowText("shove")}.includes("X")`, 5_000, "the new key on its row")
      await until(`(location.hash = "#/", true)`)
      await until(`!!document.querySelector('[data-tour="drawer"]')`, 10_000, "the plan")
      await leaveFields(until)
      await press("s")
      await wait(400)
      expect(!(await until(`document.body.innerText.includes("Rest of today") ? "open" : "closed"`)).includes("open"), "S still shoves")
      await press("x")
      await has("Rest of today")
      await c("settings_set", { key: "shortcuts", value: OWN })
    },
  },
  {
    name: "one Friday uses already is swapped, one that stays is refused, and all come back with one click",
    async run({ open, click, has, until, press, q, expect, wait }) {
      await open("/settings/shortcuts")
      await click("Change 3 days")
      await press("w")
      await has("W is Week already: swap them, or pick another.")
      expect(Object.keys((await kept(q)).keys).length === 0, "saved before you chose")
      await click("Swap 3 days and Week")
      await eventually(async () => JSON.stringify((await kept(q)).keys) === JSON.stringify({ three: "w", week: "3" }), 10_000, "the swap on the server", wait)
      await click("Change Day")
      await press("Enter")
      await has("which stays: press another.")
      await press("Escape")
      await until(`!document.body.innerText.includes("Press the new keys")`, 5_000, "Esc to let it be")
      await click("Put back Friday’s shortcuts")
      await eventually(async () => JSON.stringify(await kept(q)) === JSON.stringify(OWN) || Object.keys((await kept(q)).keys).length === 0, 10_000, "Friday's own back", wait)
      await until(`${rowText("three")}.includes("3") && ${rowText("week")}.includes("W")`, 5_000, "Friday's own on their rows")
    },
  },
  {
    name: "in the Mac app the keys from any app show, and one it couldn't take says why until it's changed",
    async run({ page, open, click, has, gone, until, q, c, expect }) {
      await open("/settings/shortcuts")
      expect(!(await until(`document.body.innerText`)).includes("From any app"), "a browser offers keys it can't take")
      // the Mac app's handler, there before the page's script runs, as WKWebView has it
      const { identifier } = await page("Page.addScriptToEvaluateOnNewDocument", { source: "window.__told = []; window.webkit = { messageHandlers: { friday: { postMessage: (m) => window.__told.push(m) } } }" })
      try {
        await c("settings_set", { key: "shortcuts", value: { ...OWN, ask_claude: "ctrl+Space" } })
        await c("shortcuts_report", { taken: { ask_claude: { key: "ctrl+Space", why: "your Mac's “Select the previous input source”" } } })
        await open("/settings/shortcuts")
        await has("From any app")
        await has("⌃Space: your Mac's “Select the previous input source”. Not taken: pick another.")
        await click("Put back Friday’s shortcuts")
        await gone("Not taken: pick another.")
        await until(`window.__told.some((m) => m.shortcuts === true)`, 5_000, "the Mac app told")
        expect(JSON.stringify(await q("shortcuts_taken")) === "{}", "the server still says the old key isn't taken")
      } finally {
        await page("Page.removeScriptToEvaluateOnNewDocument", { identifier })
        await c("settings_set", { key: "shortcuts", value: OWN })
      }
    },
  },
]
