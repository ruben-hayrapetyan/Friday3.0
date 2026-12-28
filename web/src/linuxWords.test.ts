// Friday for Linux never says "this Mac" (22 Dec, the review: Setup's town ran a model "on this Mac", the updates said
// the site "no longer knows this Mac"). Every word the page can show that names a Mac, or one of its keys, is said
// through host.ts (computerWords, keyWords, thisComputer), or in a choice that asks which computer this is, or is here
// with why Linux never shows it. The server's words: tests/test_linux_words.py.

import ts from "typescript"
import { describe, expect, it } from "vitest"

const files = import.meta.glob(["./**/*.tsx", "./**/*.ts", "!./**/*.test.ts", "!./**/*.test.tsx", "!./api/schema.ts", "!./host.ts", "!./test/**"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>

const A_MAC = /\b([Tt]his|[Yy]our|[Tt]he) Mac\b|\bMac app\b|\bmacOS\b|\bmenu bar\b|\bSystem Settings\b|[⌘⌥⌃⇧]/
const SAYS_IT = new Set(["computerWords", "keyWords", "thisComputer"])
const ASKS = /\b(linux|onLinux|useOnLinux|inMacApp|onMac|onAMac|here|IN_THE_APP)\b/i

// file: the words' beginnings, and why Linux never shows them
const ONLY_A_MACS: Record<string, [string[], string]> = {
  "app/Pages.tsx": [["Asking your Mac"], "the iPhone app's pages, whose Friday is on a Mac"],
  "app/wire.ts": [["That's done in Friday on your Mac"], "the same"],
  "lib/shortcuts.ts": [["⌘", "⌥", "⌃", "⇧", "in Friday's Mac app"], "the caps themselves, which asCaps names; the Go menu's row, which a Linux list leaves out"],
  "settings/AiConnect.tsx": [["Anthropic's. Through Claude Code on this Mac", "On this Mac", "Claude Code on this Mac"], "said through computerWords where they're drawn"],
  "settings/Calendars.tsx": [["These appear once the Mac app runs", ". For Google's, add your account to the Mac in", "These appear once Friday on your Mac"], "the Mac's calendars, none yet: Linux shows them only once it has some; the last is the iPhone app's"],
  "settings/Integrations.tsx": [["The Mac app reads every calendar", "Calendars on this Mac", "Friday reads every calendar in your Mac", "Add an account to this Mac", "In System Settings"], "the Mac's calendars: MacCalendars says Linux's own first"],
  "settings/MacAccounts.tsx": [["On this Mac"], "byAccount's own default; the page gives it the computer's"],
  "settings/Phone.tsx": [["Point your iPhone's camera"], "the iPhone app, which a Mac's Friday offers"],
  "settings/TokenIntegration.tsx": [["Your lists show here once Friday's Mac app has read"], "Apple Reminders and Things, which Linux doesn't offer"],
  "settings/gallery.ts": [
    ["Paste it here. If Deputy", "In the Homebase app", "Friday then reads your shifts", "Calendars on this Mac", "Every calendar your Mac has", "Select everything in the editor", "macOS asks once", "Have Things 3 on this Mac"],
    "said through computerWords or keyWords where they're drawn, or onThisComputer's, or Apple Reminders' and Things'",
  ],
  "shell/HelpOverlay.tsx": [["Click a to-do for everything about it"], "said through keyWords where it's drawn"],
}

/** The words in a file that name a Mac and aren't said for either computer, each with its line. */
function namesAMac(name: string, source: string): [number, string][] {
  const file = ts.createSourceFile(name, source, ts.ScriptTarget.Latest, true, name.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const out: [number, string][] = []
  const saidForEither = (node: ts.Node): boolean => {
    for (let at: ts.Node = node; at.parent; at = at.parent) {
      const up = at.parent
      if (ts.isCallExpression(up) && SAYS_IT.has(up.expression.getText(file))) return true
      if (ts.isConditionalExpression(up) && up.condition !== at && ASKS.test(up.condition.getText(file))) return true
      if (ts.isBinaryExpression(up) && up.right === at && up.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken && ASKS.test(up.left.getText(file))) return true
    }
    return false
  }
  const visit = (node: ts.Node) => {
    const words = ts.isJsxText(node) || ts.isStringLiteralLike(node) || ts.isTemplateHead(node) || ts.isTemplateMiddleOrTemplateTail(node) ? node.text.trim() : ""
    if (A_MAC.test(words) && !saidForEither(node)) out.push([file.getLineAndCharacterOfPosition(node.getStart(file)).line + 1, words])
    ts.forEachChild(node, visit)
  }
  visit(file)
  return out
}

const found = Object.entries(files).flatMap(([path, source]) => namesAMac(path.slice(2), source).map(([line, words]) => ({ file: path.slice(2), line, words })))
const allowed = (f: { file: string; words: string }) => ONLY_A_MACS[f.file]?.[0].some((start) => f.words.startsWith(start))

describe("on Linux", () => {
  it("no page names a Mac or its keys", () => {
    expect(found.filter((f) => !allowed(f)).map((f) => `${f.file}:${f.line} ${f.words.slice(0, 90)}`)).toEqual([])
  })

  it("none is let by that isn't there any more", () => {
    for (const [file, [starts]] of Object.entries(ONLY_A_MACS)) for (const start of starts) expect(found.some((f) => f.file === file && f.words.startsWith(start)), `${file}: ${start}`).toBe(true)
  })
})
