// Going back to a backup (tests/features.toml: backups; 24 Dec, the user's answer): Restore in Settings → Integrations
// lists the nights', says what goes with the true counts, goes back, and "Come back to today" brings it all again; and
// a file that isn't a backup changes nothing. Every step checked on the page and on the server.

import { mkdirSync, writeFileSync } from "node:fs"
import path from "node:path"

const FILE = "friday-2026-01-05.db" // its name is only its place in the folder: its day is read from what's in it
const titles = async (q) => (await q("items")).map((i) => i.title)
const capital = (words) => words[0].toUpperCase() + words.slice(1)

export default [
  {
    name: "goes back to a night's backup, and comes back to today",
    async run({ open, click, has, gone, q, c, base, folder, expect }) {
      expect(folder, "this test needs the sample's folder (run without --url, or give --folder)")
      const backups = path.join(folder, "backups")
      mkdirSync(backups, { recursive: true })
      writeFileSync(path.join(backups, FILE), Buffer.from(await (await fetch(`${base}/api/backup`)).arrayBuffer()))
      await c("add", { title: "Return the library book" })
      await c("add", { title: "Call grandma" })
      const { name } = (await q("backups")).backups.find((b) => b.file === FILE)

      await open("/settings/integrations")
      await has("Friday keeps one from each night. A file you downloaded works too.")
      await click("Restore") // a name ending in "…" is a menu's button to `click`, and this one opens a box
      await has("Which one?")
      await click(capital(name))
      await has(`Go back to ${name}?`)
      await has("What you did since then goes: 2 to-dos added.")
      expect((await titles(q)).includes("Call grandma"), "looking at a backup changed something")
      await click("Restore it")
      await has(`Friday is as it was ${name}.`, "body", 40_000)
      expect(!(await titles(q)).includes("Call grandma"), "what was added since the backup is still there")

      await click("Come back to today")
      await gone("Come back to today", "body", 40_000)
      await has("A file you downloaded works too.")
      const now = await titles(q)
      expect(now.includes("Call grandma") && now.includes("Return the library book"), "today didn't come back whole")
    },
  },
  {
    name: "a file that isn't a backup is refused in words, and an assistant can't go back at all",
    async run({ request, q, base, expect }) {
      const before = await titles(q)
      const { file } = await (await fetch(`${base}/api/backup`, { method: "POST", body: "My essay" })).json()
      const look = await request("GET", `/api/q/backup_look?file=${file}`)
      expect(look.status === 422 && look.body.message.endsWith("That file isn't a backup of Friday's"), `the look said: ${JSON.stringify(look)}`)
      const refused = await request("POST", "/api/c/backup_restore", { file })
      expect(refused.status === 422, `going back to it answered ${refused.status}`)
      const phone = await request("POST", "/api/c/backup_restore", { file }, { "x-friday-client": "phone" })
      expect(phone.status === 422, `a phone's restore answered ${phone.status}`)
      expect(JSON.stringify(await titles(q)) === JSON.stringify(before), "a refused restore changed the to-dos")
    },
  },
]
