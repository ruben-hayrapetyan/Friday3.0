// Going back to a backup from Settings → Integrations, for real (24 Dec, the user's answer): the sample's Friday with a
// night's backup beside it. What you did since goes, everywhere on the page, and comes back with "Come back to today".

import { mkdirSync, writeFileSync } from "node:fs"
import path from "node:path"
import { screen, waitFor, within } from "@testing-library/react"
import { expect, it } from "vitest"
import { friday, openFriday, waitForSent } from "@/test/friday"
import { answered } from "./screen.test.helpers"

const FILE = "friday-2026-11-12.db"
const download = async () => (await window.fetch(`${friday.base}/api/backup`)).arrayBuffer()
// it waits for what Friday has under way (a plan, the jobs' round) up to 20 seconds before it says it's busy
// (server/gate.py): on a busy machine that took over the five this waited (24 Dec)
const GOES = { timeout: 40_000 }
const titles = async () => (await friday.q<{ title: string }[]>("items")).map((i) => i.title)

it("goes back to a night's backup and comes back to today, with the true counts", async () => {
  const backups = path.join(friday.folder, "backups")
  mkdirSync(backups, { recursive: true })
  writeFileSync(path.join(backups, FILE), Buffer.from(await download()))
  for (const title of ["Return the library book", "Call grandma"]) await friday.c("add", { title })
  const { user, client } = await openFriday("/settings/integrations")
  await user.click(await screen.findByRole("button", { name: "Restore…" }))
  const which = within(await screen.findByRole("group", { name: "Which one?" }))
  const { backups: listed } = await friday.q<{ backups: { file: string; name: string }[] }>("backups")
  const name = listed.find((b) => b.file === FILE)!.name
  await user.click(await which.findByRole("button", { name: new RegExp(`^${name}$`, "i") }))
  const ask = within(await screen.findByRole("group", { name: `Go back to ${name}?` }))
  expect(ask.getByText(/^What you did since then goes: 2 to-dos added\./)).toBeTruthy()
  await user.click(ask.getByRole("button", { name: "Restore it" }))
  expect(await screen.findByText(`Friday is as it was ${name}.`, undefined, GOES)).toBeTruthy()
  expect((await waitForSent("backup_restore")).body).toEqual({ file: FILE })
  expect(await titles()).not.toContain("Call grandma")

  await answered(client)
  await user.click(screen.getByRole("button", { name: "Come back to today" }))
  expect(await screen.findByRole("button", { name: "Restore…" }, GOES)).toBeTruthy()
  await waitFor(async () => expect(await titles()).toEqual(expect.arrayContaining(["Return the library book", "Call grandma"])))
}, 120_000)

it("a downloaded one through the file box, and one that isn't a backup refused where you chose it", async () => {
  const whole = await download()
  await friday.c("add", { title: "Buy stamps" })
  const { user } = await openFriday("/settings/integrations")
  await user.click(await screen.findByRole("button", { name: "Restore…" }))
  const file = await screen.findByLabelText("A backup you downloaded")
  await user.upload(file, new File(["My essay"], "essay.db"))
  expect((await screen.findByRole("alert")).textContent).toBe("That file isn't a backup of Friday's")
  await user.upload(file, new File([whole], "friday.db"))
  await user.click(await screen.findByRole("button", { name: "Restore it" }))
  expect(await screen.findByText(/^Friday is as it was /, undefined, GOES)).toBeTruthy()
  expect(await titles()).not.toContain("Buy stamps")
}, 120_000)
