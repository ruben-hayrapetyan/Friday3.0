// Tags and kinds (v22): each tag's name, color and hours this week, with its own buffer; kinds in priority order
// (who gets the time when it can't all fit), each with a buffer too, and whether short-term work comes before long.

import { useQuery } from "@tanstack/react-query"
import { Fragment, useState } from "react"
import { query } from "@/api/client"
import { H, Icon, Menu, Seg, Switch } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { useAreas, useSettings } from "@/hooks/queries"
import { usePresets } from "@/todo/AddBox"
import { PIGMENTS } from "@/lib/pigments"
import { AUTO_PAINTS, hueOf, paintOf, useLook } from "@/theme/LookProvider"
import { BUFFER_OPTIONS, bufferChoices, bufferLabel, useBuffers } from "./buffers"
import { SectionHead } from "./SettingsPage"
import { fitHint } from "@/lib/fitHint"
import { useTogether } from "./together"

// Chroma's paints, and the neutral gray.
const SWATCHES: { id: string; name: string }[] = [...PIGMENTS.map((p) => ({ id: p.id, name: p.name })), { id: "n", name: "Gray" }]

export function TagsKinds() {
  const all = useAreas().data ?? []
  const areas = all.filter((a) => !a.archived)
  const archived = all.filter((a) => a.archived)
  const { light } = useLook()
  const { buffers, set } = useBuffers()
  const add = useCommand("area_add", { label: () => "Tag added" })
  const edit = useCommand("area_edit", { label: () => "Saved" })
  const archive = useCommand("area_edit", { label: (o) => (o.result.archived ? `${o.result.name} archived` : `${o.result.name} is back`) })
  const bringBack = (id: number) => archive({ id, archived: false })
  const paint = useTogether("area_edit")
  const dealt = (i: number) => AUTO_PAINTS[i % AUTO_PAINTS.length]
  // one change to undo, and the ones already in their paint left alone
  const deal = () => paint(areas.flatMap((a, i) => (a.color === dealt(i) ? [] : [{ id: a.id, color: dealt(i) }])), "Colors assigned")
  const week = useQuery({ queryKey: ["week_review", "settings"], queryFn: () => query("week_review", {}) }).data
  const hours = new Map((week?.areas ?? []).map((a) => [a.area, a.actual_h]))
  return (
    <>
      <SectionHead title="Tags/Kinds" note="Tags say what something belongs to; kinds say what sort of work it is." />
      {areas.map((a, i) => {
        const hue = hueOf(a.color, i)
        return (
          <div key={a.id} className="fr-row fr-tag-row" style={{ display: "grid", gridTemplateColumns: "28px minmax(0,min(180px,30%)) minmax(0,1fr)", gap: "10px 16px", alignItems: "center", padding: "14px 0" }}>
            <span style={{ width: 28, height: 28, borderRadius: 8, background: paintOf(hue, light) }} />
            <div style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0, gridColumn: "2" }}>
              <NameInput key={a.name} name={a.name} archived={archived} onSave={(name) => edit({ id: a.id, name })} onBringBack={bringBack} />
              {week && <span className="tnum fr-kicker">{hours.get(a.name) ?? 0} h this week</span>}
            </div>
            <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
              {SWATCHES.map((p) => (
                <button
                  key={p.id}
                  onClick={() => edit({ id: a.id, color: p.id })}
                  aria-label={p.name}
                  aria-pressed={p.id === hue}
                  title={p.name}
                  style={{ width: 22, height: 22, border: 0, borderRadius: 6, background: paintOf(p.id, light), boxShadow: p.id === hue ? "0 0 0 2px var(--color-bg), 0 0 0 3px var(--color-text)" : "none", cursor: "pointer" }}
                />
              ))}
            </div>
            <button className="fr-link" onClick={() => archive({ id: a.id, archived: true })} style={{ fontSize: 11, color: "var(--color-neutral-500)", justifySelf: "start" }}>
              Archive
            </button>
            {/* in a narrow window its choices go under the word, whole (25 Dec: "Default" ran 5px past its button at 720) */}
            <span style={{ gridColumn: 3, display: "flex", alignItems: "center", flexWrap: "wrap", gap: "4px 8px", minWidth: 0 }}>
              <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>Buffer</span>
              <Seg
                options={[{ value: "default", label: "Default" }, ...bufferChoices(buffers.by_area[a.name], BUFFER_OPTIONS.slice(1)).map((v) => ({ value: v, label: bufferLabel(v) }))]}
                value={buffers.by_area[a.name] ?? "default"}
                onPick={(v) => {
                  const { [a.name]: _, ...rest } = buffers.by_area
                  set({ by_area: v === "default" ? rest : { ...rest, [a.name]: v } })
                }}
                size="small"
                onBg
              />
            </span>
          </div>
        )
      })}
      <div className="fr-row" style={{ display: "flex", gap: 8, paddingTop: 16 }}>
        <button className="btn btn-secondary" onClick={() => add({ name: tagName(areas.length + 1, all.map((a) => a.name)), color: dealt(areas.length) })}>
          <Icon name="plus" size={15} />
          Add tag
        </button>
        <button className="btn btn-ghost" onClick={deal}>
          <Icon name="arrow-counter-clockwise" size={15} />
          Auto-assign colors
        </button>
      </div>
      {archived.length > 0 && <Archived tags={archived} onBringBack={bringBack} />}
      <Kinds />
    </>
  )
}

/** The tags you archived, folded, each to bring back (23 Dec, the audit: once its toast had gone, nothing listed one, and
 * making it again was refused because it exists). */
function Archived({ tags, onBringBack }: { tags: { id: number; name: string }[]; onBringBack: (id: number) => Promise<unknown> }) {
  const [open, setOpen] = useState(false)
  return (
    <div style={{ display: "flex", flexDirection: "column", paddingTop: 10 }}>
      <button className="fr-plain fr-hover" onClick={() => setOpen(!open)} aria-expanded={open} style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 10px", margin: "0 -10px", borderRadius: "var(--radius-md)", textAlign: "left", fontSize: 13, color: "var(--color-neutral-400)" }}>
        <Icon name={open ? "caret-down" : "caret-right"} size={13} />
        Archived ({tags.length})
      </button>
      {open &&
        tags.map((t) => (
          <div key={t.id} style={{ display: "flex", alignItems: "center", gap: 14, padding: "6px 0 6px 21px" }}>
            <span style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{t.name}</span>
            <button className="fr-link" onClick={() => onBringBack(t.id)} aria-label={`Bring back ${t.name}`} style={{ fontSize: 12 }}>
              Bring back
            </button>
          </div>
        ))}
    </div>
  )
}

/** "Tag 3", or the next number no tag has, archived ones too (audit, 12 Nov: with one archived, Add tag offered a
 * name in use and was refused every time). */
export function tagName(from: number, taken: string[]): string {
  const used = new Set(taken.map((t) => t.toLowerCase()))
  let n = from
  while (used.has(`tag ${n}`)) n++
  return `Tag ${n}`
}

/** A tag's name, saved as you leave it; a name Friday refuses goes back (keyed on the name, so Undo shows too), and one
 * you archived is offered back. */
function NameInput(props: { name: string; archived: { id: number; name: string }[]; onSave: (name: string) => Promise<unknown>; onBringBack: (id: number) => Promise<unknown> }) {
  const { name, archived, onSave, onBringBack } = props
  const [value, setValue] = useState(name)
  const [typed, setTyped] = useState<number | null>(null) // the archived tag whose name you typed
  const kept = archived.find((a) => a.id === typed)
  const save = async () => {
    const same = value === name ? undefined : archived.find((a) => a.name.toLowerCase() === value.trim().toLowerCase())
    setTyped(same?.id ?? null)
    if (!value.trim() || value === name || same) return setValue(name)
    if (!(await onSave(value.trim()))) setValue(name)
  }
  return (
    <>
      <input
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        aria-label="Tag name"
        style={{ border: 0, outline: 0, background: "transparent", color: "var(--color-text)", font: "inherit", fontWeight: 500, padding: 0 }}
      />
      {kept && (
        <span role="status" style={{ display: "flex", flexWrap: "wrap", gap: "0 6px", fontSize: 12, color: "var(--fr-warn)" }}>
          <span>“{kept.name}” is archived.</span>
          <button className="fr-link" onClick={() => onBringBack(kept.id)}>
            Bring it back
          </button>
        </span>
      )}
    </>
  )
}

const READ_INTO = ["Assignment", "Exam prep", "Class", "Exam", "Event"] // calendars and mail are read into these
const MADE_AS = ["Project", "Goal", "Routine"] // projects from a template, ongoing ones, and meals are made as these

function RemoveKind({ kind, others, onDone }: { kind: string; others: string[]; onDone: () => void }) {
  const remove = useCommand("kind_remove", { label: (o) => o.result.message ?? "Deleted" })
  const [to, setTo] = useState(others[0] ?? "")
  return (
    <div className="fr-well" style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 12px", margin: "6px 0", flexWrap: "wrap" }}>
      <span>Delete {kind}. Anything of this kind becomes</span>
      <Menu options={others.map((o) => ({ value: o, label: o }))} value={to} onPick={setTo} label="Move its items to" />
      <button className="btn btn-primary" onClick={async () => (await remove({ name: kind, move_to: to })) && onDone()} style={{ fontSize: 12 }}>
        Delete
      </button>
      <button className="btn btn-ghost" onClick={onDone} style={{ fontSize: 12 }}>
        Cancel
      </button>
    </div>
  )
}

function AddKind({ presets }: { presets: string[] }) {
  const add = useCommand("kind_add", { label: (o) => o.result.message ?? "Added" })
  const [name, setName] = useState("")
  const [picked, setPicked] = useState<string | null>(null)
  // of the kinds you have: out of school there are no assignments (23 Dec, the audit)
  // and still there: one picked, then deleted, was sent and refused (24 Dec, the audit)
  const like = picked && presets.includes(picked) ? picked : (presets.includes("Assignment") ? "Assignment" : presets.includes("Task") ? "Task" : (presets[0] ?? ""))
  return (
    <div className="fr-row" style={{ display: "flex", alignItems: "center", gap: 8, padding: "12px 0", flexWrap: "wrap" }}>
      <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="New kind, e.g. Lab report" aria-label="New kind" ref={fitHint} style={{ width: 200, padding: "5px 8px", minHeight: 0 }} />
      <span className="fr-kicker">works like</span>
      <Menu options={presets.map((p) => ({ value: p, label: p }))} value={like} onPick={setPicked} label="Starts as a copy of" />
      <button className="btn btn-secondary" disabled={!name.trim()} onClick={async () => (await add({ name: name.trim(), like })) && setName("")} style={{ fontSize: 12 }}>
        Add kind
      </button>
    </div>
  )
}

function Kinds() {
  const presets = usePresets()
  const settings = useSettings().data as Record<string, unknown> | undefined
  const order = (settings?.kind_order as string[] | undefined) ?? []
  const all = Object.keys((settings?.presets as Record<string, unknown> | undefined) ?? {})
  const save = useCommand("settings_set", { label: () => "Order saved" })
  const saveShort = useCommand("settings_set", { label: () => "Saved" })
  const { buffers, set } = useBuffers()
  const ranked = [...order.filter((p) => presets.includes(p)), ...presets.filter((p) => !order.includes(p))]
  const [removing, setRemoving] = useState<string | null>(null)
  // a to-do can't become a kind that's for things at a set time (an Event, a Class)
  const kinds = (settings?.presets ?? {}) as Record<string, { when?: string }>
  const timed = (kind: string) => kinds[kind]?.when === "fixed"
  const move = (i: number, by: number) => {
    const j = i + by
    if (j < 0 || j >= ranked.length) return
    // the two swapped in the whole order, so out of school its kinds, out of sight here, keep their places (24 Dec, the
    // audit: a move there dropped them, and back in school they came after everything)
    const next = [...order, ...all.filter((k) => !order.includes(k))]
    const [a, b] = [next.indexOf(ranked[i]), next.indexOf(ranked[j])]
    ;[next[a], next[b]] = [next[b], next[a]]
    save({ key: "kind_order", value: next })
  }
  return (
    <>
      <div style={{ display: "flex", flexDirection: "column", gap: 4, paddingTop: 34, paddingBottom: 10 }}>
        <H size={22}>Kinds, in priority order</H>
        <span className="fr-kicker" style={{ textWrap: "pretty" }}>
          When not everything fits before its deadline, kinds higher on the list get time first.
          {/* 24 Dec, the audit: numbered 1 to 18 before any order was set, when the plan counts them all alike */}
          {settings && !order.length && " All count the same until you move one."}
        </span>
      </div>
      <div className="fr-row" style={{ display: "flex", alignItems: "center", gap: 14, padding: "12px 0" }}>
        <span style={{ display: "flex", flexDirection: "column", gap: 2, flex: 1, minWidth: 0 }}>
          <span style={{ fontWeight: 500 }}>I'm in school</span>
          <span className="fr-kicker">Adds classes, assignments, readings and exam prep. Off, Friday never suggests them.</span>
        </span>
        <Switch on={settings?.school !== false} onToggle={() => saveShort({ key: "school", value: settings?.school === false })} label="I'm in school" />
      </div>
      <div className="fr-row" style={{ display: "flex", alignItems: "center", gap: 14, padding: "12px 0" }}>
        <span style={{ display: "flex", flexDirection: "column", gap: 2, flex: 1, minWidth: 0 }}>
          <span style={{ fontWeight: 500 }}>Short term before long term</span>
          <span className="fr-kicker">Long-term work waits until this week’s short-term work is done, unless it’s due this week.</span>
        </span>
        <Switch on={!!settings?.short_term_first} onToggle={() => saveShort({ key: "short_term_first", value: !settings?.short_term_first })} label="Short term before long term" />
      </div>
      {ranked.map((k, i) => (
        <Fragment key={k}>
        <div className="fr-row" style={{ display: "grid", gridTemplateColumns: "24px 22px minmax(0,1fr) auto 28px", gap: 14, alignItems: "center", padding: "12px 0" }}>
          <span className="fr-h tnum" style={{ fontSize: 18, color: "var(--color-neutral-400)" }}>
            {order.includes(k) ? i + 1 : ""}
          </span>
          <span style={{ display: "flex", flexDirection: "column" }}>
            <button className="fr-plain" onClick={() => move(i, -1)} disabled={i === 0} aria-label="Move up" style={{ height: 13, color: "var(--color-neutral-300)", opacity: i === 0 ? 0.3 : 1 }}>
              <Icon name="caret-up" size={13} />
            </button>
            <button className="fr-plain" onClick={() => move(i, 1)} disabled={i === ranked.length - 1} aria-label="Move down" style={{ height: 13, color: "var(--color-neutral-300)", opacity: i === ranked.length - 1 ? 0.3 : 1 }}>
              <Icon name="caret-down" size={13} />
            </button>
          </span>
          <span style={{ fontWeight: 500 }}>{k}</span>
          <span style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 4 }}>
            <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>Buffer</span>
            <Seg
              options={[{ value: "default", label: "Default" }, ...bufferChoices(buffers.by_preset[k], BUFFER_OPTIONS.slice(1)).map((v) => ({ value: v, label: bufferLabel(v) }))]}
              value={buffers.by_preset[k] ?? "default"}
              onPick={(v) => {
                const { [k]: _, ...rest } = buffers.by_preset
                set({ by_preset: v === "default" ? rest : { ...rest, [k]: v } })
              }}
              size="small"
              onBg
            />
          </span>
          {READ_INTO.includes(k) || MADE_AS.includes(k) ? (
            <span title={READ_INTO.includes(k) ? "Calendars and mail are read into this kind" : "Friday makes projects, ongoing projects and meals as this kind"} />
          ) : (
            <button className="btn btn-icon btn-ghost" onClick={() => setRemoving(removing === k ? null : k)} aria-label={`Delete ${k}`} style={{ width: 28, height: 28, color: "var(--color-neutral-500)" }}>
              <Icon name="trash" />
            </button>
          )}
        </div>
        {removing === k && <RemoveKind kind={k} others={ranked.filter((o) => o !== k && (timed(k) || !timed(o)))} onDone={() => setRemoving(null)} />}
        </Fragment>
      ))}
      <AddKind presets={presets} />
      <span className="fr-kicker" style={{ paddingTop: 10 }}>
        The largest of Schedule’s buffer, the tag’s and the kind’s is used. “Default” uses Schedule’s.
      </span>
    </>
  )
}
