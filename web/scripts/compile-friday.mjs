// Friday's packed code (pack-friday.py) compiled by the very Python a page runs it on, so no page compiles it: that was
// 0.7 of the 3.1 seconds a page took to begin (25 Dec).
//
//   node web/scripts/compile-friday.mjs PACK.zip     (compiled where it is)
import { readFileSync, writeFileSync } from "node:fs"
import path from "node:path"

const PYTHON = path.resolve(import.meta.dirname, "../pyodide")
const pack = process.argv[2]
const { loadPyodide } = await import(path.join(PYTHON, "pyodide.mjs"))
const python = await loadPyodide({ indexURL: PYTHON })
python.FS.writeFile("/pack.zip", new Uint8Array(readFileSync(pack)))
python.runPython(`
import zipfile
from pathlib import Path
from py_compile import PycInvalidationMode, compile

with zipfile.ZipFile("/pack.zip") as given:
    names = given.namelist()
    given.extractall("/pack")
with zipfile.ZipFile("/compiled.zip", "w", zipfile.ZIP_DEFLATED) as out:
    for name in names:
        file = Path("/pack", name)
        if file.suffix == ".py":  # its name in a traceback stays as it's written
            compile(file, file.with_suffix(".pyc"), dfile=name, doraise=True, invalidation_mode=PycInvalidationMode.UNCHECKED_HASH)
            name, file = f"{name}c", file.with_suffix(".pyc")
        out.writestr(zipfile.ZipInfo(name), file.read_bytes(), zipfile.ZIP_DEFLATED)
`)
writeFileSync(pack, python.FS.readFile("/compiled.zip"))
