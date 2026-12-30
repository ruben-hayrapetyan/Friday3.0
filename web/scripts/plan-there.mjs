// Weeks planned by the Python and the search a page has, for tests/page/test_same_plans.py to hold beside this
// computer's own.
//
//   node web/scripts/plan-there.mjs SEARCH.wasm WEEKS.pickle     (what `planned` says of them, on the standard output)
import { readdirSync, readFileSync, statSync } from "node:fs"
import path from "node:path"
import { searchIn } from "../src/page/search.ts"

const ROOT = path.resolve(import.meta.dirname, "../..")
const PYTHON = path.join(ROOT, "web/pyodide")
const [search, weeks] = process.argv.slice(2)
const { loadPyodide } = await import(path.join(PYTHON, "pyodide.mjs"))
const python = await loadPyodide({ indexURL: PYTHON, env: { HOME: "/home/friday", FRIDAY_CONFIG: "/nowhere" } })
await python.loadPackage(["numpy", "pydantic", "python-dateutil", "tzdata", "scipy"], { messageCallback: () => undefined })
put(path.join(ROOT, "src/friday"), "/app/friday")
python.FS.writeFile("/app/planned.py", readFileSync(path.join(ROOT, "tests/page/planned.py")))
python.registerJsModule("friday_search", searchIn((await WebAssembly.instantiate(readFileSync(search))).instance.exports))
python.runPython('import sys; sys.path.insert(0, "/app")\nfrom friday.page.start import planner; planner()\nfrom planned import planned')
const given = python.toPy(new Uint8Array(readFileSync(weeks)))
process.stdout.write(python.runPython("lambda given: planned(bytes(given))")(given))

function put(from, to) {
  python.FS.mkdirTree(to)
  for (const name of readdirSync(from)) {
    const at = path.join(from, name)
    if (statSync(at).isDirectory()) name !== "__pycache__" && put(at, `${to}/${name}`)
    else python.FS.writeFile(`${to}/${name}`, readFileSync(at))
  }
}
