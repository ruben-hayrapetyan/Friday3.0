// Buffers live in the `buffer` rule's parameters (DESIGN §12.2): a default and one per tag and per kind.

import { useCommand } from "@/hooks/useCommand"
import { useSettings } from "@/hooks/queries"

export interface RuleSpec {
  type: string
  name: string
  weight: number
  params: Record<string, unknown>
  [key: string]: unknown
}

export interface Buffers {
  minutes: string
  by_area: Record<string, string>
  by_preset: Record<string, string>
}

export const BUFFER_OPTIONS = ["0m", "15m", "30m", "45m"]

/** A saved buffer as the plan uses it (core/settings.in_quarters): whole quarter hours, up; a bare number is quarter
 * hours already (24 Dec, the user's answer: "10 min" was offered and shown, and the plan kept 15). */
export function inQuarters(saved: string | number | undefined): string {
  if (typeof saved === "number") return `${saved * 15}m`
  const [, h, m] = /^(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?$/.exec(saved ?? "") ?? []
  return `${Math.ceil((Number(h ?? 0) * 60 + Number(m ?? 0)) / 15) * 15}m`
}

/** The buffers to pick from, with the one saved among them when it's another, an hour (23 Dec, the audit: Schedule
 * marked none of its choices). */
export function bufferChoices(saved: string | undefined, from = BUFFER_OPTIONS): string[] {
  if (!saved || from.includes(saved)) return from
  return [...from, saved].sort((a, b) => parseInt(a) - parseInt(b))
}

export const bufferLabel = (v: string) => (v === "0m" ? "None" : v.replace("m", " min"))

export function useBuffers(): { buffers: Buffers; set: (change: Partial<Buffers>) => void } {
  const settings = useSettings().data as Record<string, unknown> | undefined
  const save = useCommand("settings_set", { label: () => "Buffer saved" })
  const rules = (settings?.rules as RuleSpec[]) ?? []
  const rule = rules.find((r) => r.type === "buffer")
  // switched off in Rules, it keeps nothing apart: shown as none, and a pick of some switches it on, with only what you
  // pick (23 Dec, the audit: "Buffer saved", and the plan had none)
  const off = rule?.enabled === false
  const p = (off ? {} : (rule?.params ?? {})) as Partial<Buffers>
  const each = (own: Record<string, string> | undefined) => Object.fromEntries(Object.entries(own ?? {}).map(([name, v]) => [name, inQuarters(v)]))
  const buffers = { minutes: inQuarters(p.minutes), by_area: each(p.by_area), by_preset: each(p.by_preset) }
  const set = (change: Partial<Buffers>) => {
    const params = { ...buffers, ...change }
    const next = rule
      ? rules.map((r) => (r === rule ? { ...r, ...(off ? { enabled: true } : {}), params } : r))
      : [...rules, { type: "buffer", name: "buffer", weight: 3, params }]
    save({ key: "rules", value: next })
  }
  return { buffers, set }
}
