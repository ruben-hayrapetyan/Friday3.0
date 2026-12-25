// The week kept in the browser's own files (change 1): SQLite, as the browser's Python carries it, writing straight into
// them. The files here are made up, and remember every write, so a tab can be closed, or the power cut, at any of them.
// Needs the browser's Python (web/get-pyodide.sh, the user's to fetch): skipped without it.
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import type { DatabaseSync } from "node:sqlite"
import { describe, expect, it } from "vitest"
import { keepFiles, KEPT } from "./files"

const PYTHON = path.resolve(import.meta.dirname, "../../pyodide")

/** The browser's files, as they are after each thing done to them. */
class Disk {
  done: { name: string; at?: number; bytes?: Uint8Array; size?: number }[] = [] // neither: put on the disk
  now: Record<string, Uint8Array> = Object.fromEntries(KEPT.map((name) => [name, new Uint8Array(0)]))

  file(name: string) {
    return {
      read: (into: ArrayBufferView, how?: { at?: number }) => {
        const said = this.now[name].subarray(how?.at ?? 0, (how?.at ?? 0) + into.byteLength)
        new Uint8Array(into.buffer, into.byteOffset, into.byteLength).set(said)
        return said.length
      },
      write: (from: ArrayBufferView, how?: { at?: number }) => {
        this.did({ name, at: how?.at ?? 0, bytes: new Uint8Array(from.buffer, from.byteOffset, from.byteLength).slice() })
        return from.byteLength
      },
      truncate: (size: number) => this.did({ name, size }),
      getSize: () => this.now[name].length,
      flush: () => this.did({ name }),
    }
  }

  did(what: Disk["done"][number]): void {
    this.done.push(what)
    this.now[what.name] = Disk.after(this.now[what.name], what)
  }

  static after(file: Uint8Array, { at, bytes, size }: Disk["done"][number]): Uint8Array {
    if (size !== undefined) {
      const cut = new Uint8Array(size)
      cut.set(file.subarray(0, size))
      return cut
    }
    if (!bytes) return file
    const end = at! + bytes.length
    const grown = end > file.length ? new Uint8Array(end) : file.slice()
    if (end > file.length) grown.set(file)
    grown.set(bytes, at!)
    return grown
  }
}

/** A tab opened: a Python of its own, over the same files. `run` gives back what the code's last line says. */
async function tab(disk: Disk) {
  const { loadPyodide } = await import(/* @vite-ignore */ path.join(PYTHON, "pyodide.mjs"))
  const python = await loadPyodide({ indexURL: PYTHON })
  const settle = keepFiles(python.FS, "/data", Object.fromEntries(KEPT.map((name) => [name, disk.file(name)])))
  const run = (code: string): unknown => python.runPython(code)
  run("import sqlite3, os\ndef opened():\n    c = sqlite3.connect('/data/friday.db', isolation_level=None)\n    assert c.execute('PRAGMA journal_mode = WAL').fetchall() == [('wal',)]\n    return c\nweek = opened(); None")
  return { run, settle }
}

describe.skipIf(!existsSync(path.join(PYTHON, "pyodide.mjs")))("a week kept in the browser's files", () => {
  it("is there again after the tab was closed without a word, and without what was half done", async () => {
    const disk = new Disk()
    const { run } = await tab(disk)
    run("week.execute('CREATE TABLE todo (title)'); week.execute(\"INSERT INTO todo VALUES ('essay')\"); None")
    run("week.execute('PRAGMA cache_size = 5'); week.execute('BEGIN'); week.executemany('INSERT INTO todo VALUES (?)', [('x' * 3000,)] * 400); None")
    expect(disk.now["friday.db-wal"].length, "half written").toBeGreaterThan(400_000)
    const next = await tab(disk)
    expect(next.run("str(week.execute('SELECT title FROM todo').fetchall()) + week.execute('PRAGMA integrity_check').fetchone()[0]")).toBe("[('essay',)]ok")
  }, 60_000)

  it("goes on through closing and opening, for two at once, beside files that aren't kept", async () => {
    const disk = new Disk()
    const { run } = await tab(disk)
    run("week.execute('CREATE TABLE todo (title)'); week.close()")
    for (let i = 1; i <= 3; i++)
      run(`week, other = opened(), opened()
week.executemany('INSERT INTO todo VALUES (?)', [('y' * 2000,)] * 100); assert other.execute('SELECT count(*) FROM todo').fetchone()[0] == ${100 * i}
week.close(); other.close()`)
    expect(disk.now["friday.db-wal"].length, "put into the week itself once nobody has it open").toBe(0)
    expect(disk.now["friday.db"].length).toBeGreaterThan(600_000)
    expect(run("os.makedirs('/data/backups'); f = open('/data/backups/note', 'w'); f.write('hello'); f.close(); open('/data/backups/note').read()")).toBe("hello")
    expect(run("week = opened(); week.execute('DELETE FROM todo'); week.execute('VACUUM'); week.close(); os.stat('/data/friday.db').st_size")).toBe(disk.now["friday.db"].length)
    expect(disk.now["friday.db"].length, "made smaller").toBeLessThan(20_000)
  }, 60_000)

  it("outlives a power cut at any moment: whole, with every change said to be done", async () => {
    const disk = new Disk()
    const { run, settle } = await tab(disk)
    run("week.execute('PRAGMA wal_autocheckpoint = 12'); week.execute('CREATE TABLE todo (title, n)'); None")
    const said: number[] = [] // for each thing done to the files, how many to-dos had been said to be kept by then
    for (let n = 1; n <= 40; n++) {
      run(`week.execute('INSERT INTO todo VALUES (?, ?)', ('z' * 6000, ${n})); None`)
      settle()
      while (said.length < disk.done.length) said.push(n - 1)
      said[said.length - 1] = n
    }
    const { DatabaseSync } = process.getBuiltinModule("node:sqlite") as { DatabaseSync: new (at: string) => DatabaseSync }
    const folder = mkdtempSync(path.join(tmpdir(), "friday-cut-"))
    const now: Record<string, Uint8Array> = Object.fromEntries(KEPT.map((name) => [name, new Uint8Array(0)]))
    const sure = { ...now } // what's on the disk for certain; the rest of a file's writes may or may not be
    let cuts = 0
    let checkpoints = 0
    disk.done.forEach((what, i) => {
      now[what.name] = Disk.after(now[what.name], what)
      if (!what.bytes && what.size === undefined) sure[what.name] = now[what.name]
      if (what.name === "friday.db" && what.bytes) checkpoints++
      for (const [week, log] of [[now, now], [sure, sure], [now, sure], [sure, now]]) {
        writeFileSync(path.join(folder, "friday.db"), week["friday.db"])
        writeFileSync(path.join(folder, "friday.db-wal"), log["friday.db-wal"])
        rmSync(path.join(folder, "friday.db-shm"), { force: true })
        const after = new DatabaseSync(path.join(folder, "friday.db"))
        const whole = (after.prepare("PRAGMA integrity_check").get() as { integrity_check: string }).integrity_check
        const kept = said[i] === 0 ? 0 : (after.prepare("SELECT count(*) AS n FROM todo").get() as { n: number }).n
        after.close()
        expect([whole, kept >= said[i]], `cut after ${i} writes: ${kept} kept of the ${said[i]} said`).toEqual(["ok", true])
        cuts++
      }
    })
    rmSync(folder, { recursive: true })
    expect(checkpoints, "the changes were put into the week along the way").toBeGreaterThan(20)
    expect(cuts).toBeGreaterThan(400)
  }, 60_000)
})
