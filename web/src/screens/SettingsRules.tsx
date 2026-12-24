// Settings that change rules (DESIGN §17.5): a few plain-language preferences, and any key as JSON (the expert
// Rules view). Both show a full preview's change list before saving.

import { useState } from "react"
import { command, errorWords, type Schemas } from "@/api/client"
import { ChangeList } from "@/components/ChangeList"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { useCommand } from "@/hooks/useCommand"
import { useStatus } from "@/hooks/queries"
import { hours } from "@/lib/format"

interface Rule {
  type: string
  name: string
  params: Record<string, unknown>
}

// Each control edits one parameter of a reference rule, found by name; a control whose rule is gone is hidden.
const CONTROLS: [string, string, string][] = [
  ["Keep free on weekday evenings", "weekday_evenings", "free"],
  ["Keep free on weekends", "weekends", "free"],
  ["Daily load soft limit", "daily_load", "threshold"],
  ["Longest deep stretch", "deep_run", "threshold"],
]

type Settings = Record<string, unknown>

export function Preferences({ settings, today }: { settings: Settings; today: string }) {
  const saved = settings.rules as Rule[]
  const [rules, setRules] = useState(saved)
  const set = (name: string, param: string, value: string) =>
    setRules(rules.map((r) => (r.name === name ? { ...r, params: { ...r.params, [param]: `${Number(value)}h` } } : r)))
  const changed = JSON.stringify(rules) !== JSON.stringify(saved)
  return (
    <div className="space-y-2">
      {CONTROLS.map(([label, name, param]) => {
        const rule = rules.find((r) => r.name === name)
        if (!rule) return null
        return (
          <label key={name} className="flex items-center gap-3">
            <span className="flex-1">{label}</span>
            <Input
              type="number"
              className="h-8 w-20"
              min={0}
              max={24}
              step={0.5}
              value={hours(String(rule.params[param] ?? ""))}
              onChange={(e) => set(name, param, e.target.value)}
            />
            <span className="w-40 text-xs text-muted-foreground">
              hours · {rule.type} {name}.{param}
            </span>
          </label>
        )
      })}
      <PreviewSave settingKey="rules" value={changed ? rules : null} today={today} onReset={() => setRules(saved)} />
    </div>
  )
}

export function Advanced({ settings, today }: { settings: Settings; today: string }) {
  const [key, setKey] = useState("rules")
  // what you've typed, by setting, until it's saved or put back (23 Dec, the audit: a look at another setting dropped it)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const saved = JSON.stringify(settings[key], null, 2)
  const text = drafts[key] ?? saved
  const setText = (typed: string) => setDrafts((d) => ({ ...d, [key]: typed }))
  let value: unknown = null
  let error: string | null = null
  try {
    value = JSON.parse(text)
  } catch (e) {
    error = (e as Error).message
  }
  const unsaved = (k: string) => {
    if (drafts[k] === undefined) return false
    try {
      return JSON.stringify(JSON.parse(drafts[k])) !== JSON.stringify(settings[k])
    } catch {
      return true // half typed
    }
  }
  const changed = !error && unsaved(key)
  const pick = (k: string) => {
    setDrafts(Object.fromEntries(Object.entries(drafts).filter(([d]) => unsaved(d))))
    setKey(k)
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1">
        {Object.keys(settings).map((k) => (
          <Button key={k} size="xs" variant={k === key ? "secondary" : "ghost"} onClick={() => pick(k)}>
            {k}
            {unsaved(k) && " (not saved)"}
          </Button>
        ))}
      </div>
      <Textarea className="h-80 font-mono text-xs" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} />
      {error && <p className="text-destructive">{error}</p>}
      <PreviewSave
        settingKey={key}
        value={changed ? value : null}
        today={today}
        edited={unsaved(key)}
        onReset={() => setText(saved)}
        // saved, it's as Friday keeps it, filled in, unless you've typed on since (24 Dec, the audit: it still read "(not saved)")
        onSaved={() => setDrafts(({ [key]: draft, ...rest }) => (draft === undefined || draft === text ? rest : { ...rest, [key]: draft }))}
      />
    </div>
  )
}

interface PreviewProps {
  settingKey: string
  value: unknown // null while nothing changed
  edited?: boolean // there's something to put back, though it can't be read; left out, when there's a value
  today: string
  onReset: () => void
  onSaved?: () => void // what was sent is kept
}

function PreviewSave({ settingKey, value, today, edited = value !== null, onReset, onSaved }: PreviewProps) {
  const owned = (useStatus().data?.config_keys ?? []).includes(settingKey)
  const [changes, setChanges] = useState<{ of: unknown; out: Schemas["ChangeOut"] | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<{ of: string; said: string } | null>(null)
  const save = useCommand("settings_set")
  const of = `${settingKey} ${JSON.stringify(value)}` // the setting and the value an answer is about
  const preview = async () => {
    setBusy(true)
    setError(null)
    try {
      const out = await command("settings_set", { key: settingKey, value }, { preview: "full" })
      setChanges({ of: value, out: out.changes ?? null })
    } catch (e) {
      setError({ of, said: errorWords(e) })
    }
    setBusy(false)
  }
  // A preview of an earlier edit says nothing about this one.
  const shown = changes && JSON.stringify(changes.of) === JSON.stringify(value) ? changes.out : null
  return (
    <div className="space-y-2">
      {(shown || busy) && <ChangeList changes={shown} today={today} busy={busy} />}
      {/* of this setting and this value (24 Dec, the audit: it stayed under the next one, or the one put right) */}
      {error?.of === of && <p className="text-destructive">{error.said}</p>}
      <div className="flex gap-2">
        <Button size="sm" variant="outline" disabled={value === null || busy} onClick={preview}>
          Preview
        </Button>
        <Button size="sm" disabled={value === null || owned} onClick={async () => (await save({ key: settingKey, value })) && onSaved?.()}>
          {owned ? "Set in friday.toml" : "Save"}
        </Button>
        <Button size="sm" variant="ghost" disabled={!edited} onClick={onReset}>
          Reset
        </Button>
      </div>
    </div>
  )
}
