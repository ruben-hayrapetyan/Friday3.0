// Quick-add's hooks (DESIGN §18.5): `parse` as you type, `add`, and the AI fallback for a line the grammar can't read
// (§22.7). The add box (todo/AddBox.tsx) and the drawer draw them.

import { useEffect, useState } from "react"
import { command, errorWords, query, type QueryParams, type Schemas } from "@/api/client"
import type { Toast } from "@/components/Toasts"
import { inTurn, useCommand } from "@/hooks/useCommand"
import { startWhen } from "@/lib/format"
import { type AddHint, addedStandIn } from "@/now/instant"
import { useShell } from "@/shell/ShellContext"

type Parsed = Schemas["ParseOutput"]
/** What the box has beside the line, for the length Friday would give it (24 Dec, change 7): in the same answer as the
 * rest of the line, so it's there as you type, and never a second wait. */
type Beside = Omit<QueryParams<"parse">, "text">

/** How a quick-add line reads, asked of the server 120 ms after typing stops. An answer that comes once the line has
 * changed is dropped (the audit, 12 Nov: "essay fri"'s came after the box was emptied, and showed its due on nothing). */
export function useParsed(text: string, box: Beside = {}): Parsed | null {
  const [parsed, setParsed] = useState<Parsed | null>(null)
  const beside = JSON.stringify(box)
  useEffect(() => {
    if (!text.trim()) return setParsed(null)
    let gone = false
    const timer = setTimeout(() => query("parse", { text, ...(JSON.parse(beside) as Beside) }).then((p) => gone || setParsed(p), () => gone || setParsed(null)), 120)
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [text, beside])
  return parsed
}

/** A line as it reads now, title and all: "pset due today" and a quick Enter has a due, which the reading of a moment ago
 * hadn't. Null when Friday doesn't answer. Read in the order they're sent, and gone on with in that order: of two typed
 * fast, the one read first was added first (27 Dec). */
export function readLine(text: string): Promise<(Read & { title: string | null }) | null> {
  return inTurn(LINES, async () => {
    const fields = await query("parse", { text }).then((p) => p.fields ?? {}, () => null)
    return fields && { ...readFields(fields), title: typeof fields.title === "string" ? fields.title : null }
  })
}

/** One that needs no reading, once those sent before it are read. */
export const afterLinesBefore = (): Promise<null> => inTurn(LINES, async () => null)

const LINES = "lines being read"

const A_REPEAT = "a repeat Friday knows"
const A_DAY = "a day Friday knows"

/** What Friday couldn't read of a line: a repeat or a day it doesn't know (23 Dec, the audit: "gym every blue moon" was
 * added once with nothing said). The parser's other notes are on the chips already; nor is one said of what's `set`
 * another way. */
export function unknownIn(warnings: string[] | undefined, set: { repeat?: boolean; due?: boolean } = {}): string | undefined {
  const unsaid = [...(set.repeat ? [] : [A_REPEAT]), ...(set.due ? [] : [A_DAY])]
  return warnings?.find((w) => unsaid.some((words) => w.includes(words)))
}

/** Add, shown in the lists at once (now/instant.ts addedStandIn); `hint`, what the box read of the line just before.
 * One with a time of its own isn't a to-do: it's on the calendar then, so no row stands in for it, and the message says
 * where it went (23 Dec, the audit: "call mom sat 3pm" was "Added call mom", and in no list). */
export function useAdd(hint: () => AddHint & { start?: string | null } = () => ({})) {
  const { today } = useShell()
  return useCommand("add", {
    label: (out) => {
      // a repeat is no one item: its name, and how it goes (24 Dec, the audit: "Added  (120)")
      const { item, series_id, warnings, title, repeats } = out.result
      const at = item?.when === "fixed" && item.start ? ` to your calendar: ${startWhen(item.start, today)}` : ""
      const often = repeats ? `, ${repeats[0].toLowerCase()}${repeats.slice(1)}` : ""
      const unknown = unknownIn(warnings, { repeat: series_id != null, due: !!item?.due })
      return `Added ${item?.title ?? title ?? "it"}${at}${often}${unknown ? `. ${unknown}.` : ""}`
    },
    optimistic: (client, input) => {
      const { start, ...said } = hint()
      if (!start) addedStandIn(client, input as Record<string, unknown>, said)
    },
  })
}

/** Said when a line wasn't added and another is already being typed: which one, and a way back for it (23 Dec, the
 * audit: only why was said, and the line was gone); none once the box it came from is gone. */
export const notAdded = (line: string, putBack?: () => void): Toast => ({ message: `“${line.trim()}” wasn’t added.`, tone: "error", ...(putBack ? { action: { label: "Put it back", run: putBack } } : {}) })

/** A line put back in the box, before what's being typed there. */
export const before = (line: string, typed: string): string => (typed.trim() ? `${line.trim()} ${typed.trimStart()}` : line)

/** The quick-add AI fallback (DESIGN §22.7): what it read, held until you press Enter; editing the line forgets it, and
 * a wait or an error of the line as it was (23 Dec, the audit: the error stood under the next line you typed). Like
 * every wait on your AI, it has its seconds and can be stopped. */
export function useAsk(text: string) {
  const [result, setResult] = useState<{ for: string; fields: Record<string, unknown> } | null>(null)
  const [asked, setAsked] = useState<{ for: string; began: number; call: AbortController } | null>(null)
  const [error, setError] = useState<{ for: string; said: string } | null>(null)
  const [, tick] = useState(0)
  useEffect(() => {
    if (!asked) return
    const timer = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(timer)
  }, [asked])
  const ask = async () => {
    asked?.call.abort() // asked of another line meanwhile: that one's answer isn't waited for
    const mine = { for: text, began: Date.now(), call: new AbortController() }
    setAsked(mine)
    setError(null)
    try {
      const out = await command("ask_ai", { text }, { signal: mine.call.signal })
      setResult({ for: text, fields: out.result as Record<string, unknown> })
    } catch (e) {
      if (!mine.call.signal.aborted) setError({ for: text, said: errorWords(e) })
    }
    setAsked((now) => (now === mine ? null : now))
  }
  const busy = asked?.for === text
  return {
    fields: result && result.for === text ? result.fields : null,
    ask,
    stop: () => asked?.call.abort(),
    busy,
    seconds: asked && busy ? Math.max(0, Math.floor((Date.now() - asked.began) / 1000)) : 0,
    error: error?.for === text ? error.said : null,
  }
}

export interface Read {
  preset: string | null
  area: string | null
  due: string | null
  duration_min: number | null
  every: string | null
  per_window: number | null
  start: string | null // a time of its own ("sat 3pm"): it goes on the calendar then, and needs no due
}

/** The fields a line was read as, whether by the grammar (its own names) or the AI (the add command's). */
export function readFields(f: Record<string, unknown>): Read {
  const text = (k: string) => (typeof f[k] === "string" ? (f[k] as string) : null)
  const num = (k: string) => (typeof f[k] === "number" ? (f[k] as number) : null)
  const units = num("duration_units")
  const rule = text("rrule")
  return {
    preset: text("preset"),
    area: text("area"),
    due: text("due") ?? text("due_local"),
    duration_min: num("duration_min") ?? (units !== null ? units * 15 : null),
    every: text("every") ?? (rule ? `rrule:${rule}` : null),
    per_window: num("per_window"),
    start: text("start") ?? text("start_local"),
  }
}
