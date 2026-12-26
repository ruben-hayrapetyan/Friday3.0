// A real Friday for the screen tests (11 Nov: "write tests to get the coverage higher or at least cover all
// functionalities"): `fridayd demo` with Alex, a sample first-year three weeks into using Friday (sim/history.py),
// on a port of its own. Built once a run (globalSetup.ts); each test file serves its own copy, so what one changes
// another never sees. Node only: the screens reach it through fetch (setup.ts).

import { type ChildProcess, spawn } from "node:child_process"
import { cpSync, mkdtempSync, readdirSync, rmSync } from "node:fs"
import { get } from "node:http"
import { createServer } from "node:net"
import { tmpdir } from "node:os"
import path from "node:path"
import { sampleEnv } from "../../scripts/sample-env.mjs"

export const REPO = path.resolve(__dirname, "../../..")
export const CASE = "alex"

/** A port nothing is listening on. */
export function freePort(): Promise<number> {
  return new Promise((done, fail) => {
    const probe = createServer()
    probe.once("error", fail)
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address() as { port: number }
      probe.close(() => done(port))
    })
  })
}

/** Alex's zone (sim/sample.py ZONE). 25 Nov: the screen tests run in it, the page and the tests alike (setup.ts,
 * globalSetup.ts): they write Friday's local times from the page's Date ("due in 20 minutes", a meal begun now), and on
 * a Mac an hour west of New York those were an hour off: work due in 20 minutes was due 40 minutes ago. */
export const SCREEN_ZONE = "America/New_York"

/** The hour of the screen tests' Thursday, in SCREEN_ZONE. */
export const SCREEN_HOUR = 14
// The Thursday the screen tests were written for: Alex's homework, prelims and Inbox are that week's (HW 8, Prelim 2).
export const SCREEN_DAY = "2026-11-12"

/** How many minutes from now the screen tests' Friday runs: to 2pm on Thursday 12 November 2026, on this machine's
 * clock. Alex's sample is lived up to its "now", so its tasks are that week's whatever week the tests run in: run as
 * this week's Thursday, a new week brought new homework (HW 9 for HW 8) and on Monday 16 Nov every test naming last
 * week's failed. One weekday and hour too: late in the evening the Inbox's late work read differently (13 Nov). The
 * clock is read in SCREEN_ZONE, set before this is asked (globalSetup.ts, 25 Nov): it's Alex's 2pm. */
export function shiftToThursday(now = new Date()): number {
  const [y, m, d] = SCREEN_DAY.split("-").map(Number)
  const thursday = new Date(y, m - 1, d, SCREEN_HOUR, 0)
  return Math.round((thursday.getTime() - now.getTime()) / 60_000)
}

export type Served = { child: ChildProcess; port: number }
type How = { seconds?: number; shiftMinutes?: number; also?: Record<string, string>; ports?: () => Promise<number> }

/** `fridayd demo` over `folder`, on a port of its own; resolves once it answers. `also`: more of its environment (a
 * Linux page's Friday says FRIDAY_APP_HOST=linux: setup.ts). Two files can find the same port free: the one that comes
 * second tries another (27 Dec: it took the first's Friday for its own, which was stopped when that file was done). */
export async function serve(folder: string, how: How = {}): Promise<Served> {
  for (let tries = 1; ; tries++) {
    const port = await (how.ports ?? freePort)()
    try {
      return { child: await begun(folder, port, how), port }
    } catch (e) {
      if (tries === 3 || !/address already in use/i.test(String(e))) throw e
    }
  }
}

async function begun(folder: string, port: number, { seconds = 60, shiftMinutes = 0, also = {} }: How): Promise<ChildProcess> {
  const env = { ...sampleEnv(), ...also } // the same on any machine: its planning, its services' keys, its AI
  const child = spawn("uv", ["run", "--quiet", "fridayd", "--data-dir", folder, "demo", "--case", CASE, "--ready", "--port", String(port), "--shift-minutes", String(shiftMinutes)], {
    cwd: REPO,
    env,
    stdio: ["ignore", "ignore", "pipe"],
  })
  let said = ""
  child.stderr?.on("data", (d: Buffer) => (said = (said + d.toString()).slice(-4000)))
  const ended = new Promise<void>((done) => child.once("close", () => done())) // and all it said is read
  const until = Date.now() + seconds * 1000
  while (Date.now() < until) {
    if (child.exitCode !== null) {
      await ended
      throw new Error(`fridayd demo stopped (${child.exitCode}):\n${said}`)
    }
    if (await answers(port, folder)) {
      // gone in the middle of a test, the tests only say that nothing answers
      child.once("close", (code, signal) => child.killed || console.error(`Friday stopped by itself (${code ?? signal}):\n${said}`))
      return child
    }
    await new Promise((r) => setTimeout(r, 250))
  }
  child.kill("SIGKILL")
  throw new Error(`fridayd demo didn't answer in ${seconds}s:\n${said}`)
}

/** Whether `folder`'s Friday answers on `port` yet (Node's own HTTP: a page's fetch would be held to the page's origin). */
function answers(port: number, folder: string): Promise<boolean> {
  return new Promise((done) => {
    const asked = get({ host: "127.0.0.1", port, path: "/api/q/status", timeout: 2000 }, (r) => {
      let said = ""
      r.on("data", (d: Buffer) => (said += d.toString()))
      r.on("end", () => done(r.statusCode === 200 && path.basename((JSON.parse(said) as { data_dir: string }).data_dir) === path.basename(folder)))
    })
    asked.on("error", () => done(false))
    asked.on("timeout", () => (asked.destroy(), done(false)))
  })
}

export function stop(child: ChildProcess): Promise<void> {
  return new Promise((done) => {
    if (child.exitCode !== null) return done()
    child.once("exit", () => done())
    child.kill("SIGTERM")
    setTimeout(() => child.kill("SIGKILL"), 3000)
  })
}

const COPY = "friday-screens-"

/** A copy of the sample built this run, for one test file, named for the run (`run`); `putAway` removes it with the
 * file's Friday. */
export function copyOf(built: string, run: string, under = tmpdir()): string {
  const folder = mkdtempSync(path.join(under, `${COPY}${run}-`))
  cpSync(built, folder, { recursive: true })
  return folder
}

/** A test file's Friday put away: stopped, and its copy of the sample removed. Left behind, 11 MB a file, they filled
 * debian's 12 GB /tmp in the middle of a run, and a hundred tests failed with "database or disk is full" (8 Dec: 514
 * copies there, about 9,000 on the Mac). */
export async function putAway(child: ChildProcess | null, folder: string | null): Promise<void> {
  if (child) await stop(child)
  if (folder) rmSync(folder, { recursive: true, force: true })
}

/** At the end of a run, the copies it made that are still there (a test file that crashed before putting its own
 * away), removed; how many. Only this run's, by its name: another run's, in use, stays. */
export function sweepCopies(run: string, under = tmpdir()): number {
  const mine = readdirSync(under).filter((name) => name.startsWith(`${COPY}${run}-`))
  for (const name of mine) rmSync(path.join(under, name), { recursive: true, force: true })
  return mine.length
}
