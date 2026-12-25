// What Friday says to everyone the first time, written beside the page (first.json), so its terms and the first box are
// there at once and the few seconds it takes to load pass while you read and type (page/start.ts).
//
//   node web/scripts/first-answers.mjs PACK.zip OUT.json     (PACK: pack-friday.py's)
import { readFileSync, writeFileSync } from "node:fs"
import path from "node:path"

const PYTHON = path.resolve(import.meta.dirname, "../pyodide")
const [pack, out] = process.argv.slice(2)
const { loadPyodide } = await import(path.join(PYTHON, "pyodide.mjs"))
const python = await loadPyodide({ indexURL: PYTHON, env: { HOME: "/home/friday", FRIDAY_CONFIG: "/nowhere" } })
await python.loadPackage(["numpy", "pydantic", "python-dateutil", "tzdata"], { messageCallback: () => undefined })
python.FS.writeFile("/pack.zip", new Uint8Array(readFileSync(pack)))
python.runPython(`
import sys, zipfile
from pathlib import Path
zipfile.ZipFile("/pack.zip").extractall("/friday")
sys.path.insert(0, "/friday")
from friday.page.start import first_answers
Path("/data").mkdir()
Path("/first.json").write_text(first_answers("/data/friday.db"))
`)
writeFileSync(out, python.FS.readFile("/first.json"))
