// The screen tests' Friday runs as Thursday 12 November 2026 at 2pm (server.ts shiftToThursday): the minutes to add.
// Its week mattered as much as its hour: run as each week's Thursday, the sample's homework moved on every Monday and the
// tests naming last week's failed (16 Nov).
import { spawn } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { describe, expect, it } from "vitest"
import { copyOf, putAway, SCREEN_DAY, SCREEN_HOUR, shiftToThursday, sweepCopies } from "./server"

const at = (local: string) => new Date(local) // the machine's zone, as the tests run
const H = 60
const D = 24 * H

describe("the screen tests' Thursday afternoon", () => {
  it("is 2pm on Thursday 12 November 2026, whenever they run", () => {
    expect([SCREEN_DAY, SCREEN_HOUR]).toEqual(["2026-11-12", 14])
    expect(shiftToThursday(at("2026-11-12T14:00"))).toBe(0)
    expect(shiftToThursday(at("2026-11-09T12:00"))).toBe(3 * D + 2 * H) // that Monday noon
    expect(shiftToThursday(at("2026-11-13T22:40"))).toBe(-(D + 8 * H + 40)) // that Friday night
  })

  it("is the same Thursday the week after, and months on (it was each week's Thursday, and failed on 16 Nov)", () => {
    expect(shiftToThursday(at("2026-11-16T12:00"))).toBe(-(4 * D - 2 * H)) // the next Monday: back to the 12th
    const then = (now: Date) => new Date(now.getTime() + shiftToThursday(now) * 60_000)
    for (const now of [at("2026-11-16T09:00"), at("2026-11-26T23:30"), at("2027-03-01T08:15")]) {
      const t = then(now)
      expect([t.getFullYear(), t.getMonth() + 1, t.getDate(), t.getHours(), t.getMinutes()]).toEqual([2026, 11, 12, SCREEN_HOUR, 0])
    }
  })
})

// 8 Dec: each test file's 11 MB copy of the sample was left behind; 514 of them filled debian's 12 GB /tmp in the middle
// of a run, and a hundred tests failed with "database or disk is full"
describe("a test file's copy of the sample", () => {
  const scratch = () => mkdtempSync(path.join(tmpdir(), "copies-test-"))

  it("goes with its Friday when the file is done", async () => {
    const under = scratch()
    const built = path.join(under, "built")
    mkdirSync(built)
    writeFileSync(path.join(built, "friday.db"), "Alex")
    const copy = copyOf(built, "run1", under)
    expect(existsSync(path.join(copy, "friday.db"))).toBe(true)
    const friday = spawn(process.execPath, ["-e", "setTimeout(() => {}, 60000)"]) // a Friday still running
    await putAway(friday, copy)
    expect(existsSync(copy)).toBe(false)
    expect(friday.exitCode !== null || friday.signalCode !== null).toBe(true)
    rmSync(under, { recursive: true, force: true })
  })

  it("is swept at the end of the run when a file left it, and only this run's", () => {
    const under = scratch()
    const built = path.join(under, "built")
    mkdirSync(built)
    const others = copyOf(built, "run1", under) // another run's, in use
    const left = [copyOf(built, "run2", under), copyOf(built, "run2", under)]
    expect(sweepCopies("run2", under)).toBe(2)
    expect(left.some(existsSync)).toBe(false)
    expect(existsSync(others) && existsSync(built)).toBe(true) // another run's, and what isn't a copy: never touched
    expect(sweepCopies("run2", under)).toBe(0)
    rmSync(under, { recursive: true, force: true })
  })
})
