// What the build that needs no server carries beside the app (`vite build --mode page`, change 1): the browser's Python
// (web/get-pyodide.sh fetches it) and Friday's own code.
import { execFileSync } from "node:child_process";
import { cpSync, existsSync } from "node:fs";
import path from "node:path";
import type { Plugin } from "vite";

export function fridayInPage(): Plugin {
  const python = path.resolve(__dirname, "pyodide");
  return {
    name: "friday-in-page",
    config: () => ({ define: { __BUILT__: Date.now() } }), // tells an older version's tab from a newer's (src/page/tabs.ts)
    buildStart() {
      if (!existsSync(python)) this.error("The browser's Python isn't here yet: bash web/get-pyodide.sh");
    },
    writeBundle({ dir }) {
      cpSync(python, path.join(dir!, "pyodide"), { recursive: true });
      const packed = path.join(dir!, "friday.zip");
      execFileSync("python3", ["-I", path.resolve(__dirname, "scripts/pack-friday.py"), packed]);
      const node = (script: string, ...given: string[]) => execFileSync(process.execPath, [path.resolve(__dirname, "scripts", script), packed, ...given]);
      node("first-answers.mjs", path.join(dir!, "first.json"));
      node("compile-friday.mjs");
    },
  };
}
