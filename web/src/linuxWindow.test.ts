// The Linux window's code (Linux/window) is plain JavaScript run by Electron: nothing here compiles it, so a name it uses
// and never imports is only found where a test runs that very line. 22 Dec: `keptPort` was one. The window's own tests
// always said the port, so in every real install it opened and never reached Friday, and nothing failed but the packages'.
import { readdirSync } from "node:fs"
import { resolve } from "node:path"
import ts from "typescript"
import { expect, it } from "vitest"

const WINDOW = resolve(__dirname, "../../Linux/window")
const UNKNOWN = new Set([2304, 2305, 2552, 2614, 2724, 18004]) // no such name; no such export

function unknown(files: string[]): string[] {
  const program = ts.createProgram(files, {
    allowJs: true, checkJs: true, noEmit: true, skipLibCheck: true, strict: false,
    target: ts.ScriptTarget.ESNext, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
    lib: ["lib.esnext.d.ts", "lib.dom.d.ts"], types: ["node"], typeRoots: [resolve(__dirname, "../node_modules/@types")],
  })
  return files.flatMap((file) =>
    program.getSemanticDiagnostics(program.getSourceFile(file)).filter((d) => UNKNOWN.has(d.code)).map((d) =>
      `${file.slice(WINDOW.length + 1)}: ${ts.flattenDiagnosticMessageText(d.messageText, " ")}`),
  )
}

it("every name the window's code uses is there, whether a test runs its line or not", () => {
  const files = readdirSync(WINDOW).filter((f) => /\.c?js$/.test(f)).map((f) => resolve(WINDOW, f))
  expect(files.length).toBeGreaterThan(6)
  expect(unknown(files)).toEqual([])
}, 60_000) // TypeScript reads Node's and the browser's own types: seconds on a busy computer
