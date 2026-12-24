// Programs the window runs, and ends with whatever they started.
import assert from "node:assert/strict"
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { test } from "node:test"
import { started } from "../run.js"

const wait = (ms) => new Promise((r) => setTimeout(r, ms))

test("whether a program did it, and what it said", async () => {
  assert.deepEqual(await started("/bin/sh", ["-c", "echo out; echo ' why ' >&2"]).done, { ok: true, said: "why" })
  assert.deepEqual(await started("/bin/sh", ["-c", "echo why >&2; exit 3"]).done, { ok: false, said: "why" })
  assert.deepEqual(await started("/nowhere/friday-open", ["--serve"]).done, { ok: false, said: "" })
})

test("ended, a program goes with all it started, and does nothing more", async (t) => {
  // 24 Dec, the audit: Friday was quit while friday-open waited for a new version, and that started it again later
  const folder = mkdtempSync(join(tmpdir(), "friday-run-"))
  t.after(() => rmSync(folder, { recursive: true }))
  const log = join(folder, "log")
  writeFileSync(log, "")
  const going = started("/bin/sh", ["-c", `echo began >> "${log}"; (sleep 1; echo its child >> "${log}") & sleep 1; echo again >> "${log}"`])
  for (let tries = 0; tries < 100 && !readFileSync(log, "utf8"); tries++) await wait(50)
  await going.end()
  assert.equal((await going.done).ok, false)
  await wait(1500)
  assert.equal(readFileSync(log, "utf8"), "began\n")
  await going.end() // over already: nothing
})

test("one that takes too long is ended too", async () => {
  const began = Date.now()
  assert.equal((await started("/bin/sh", ["-c", "sleep 30; true"], 200).done).ok, false)
  assert.ok(Date.now() - began < 10_000)
})
