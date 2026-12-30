// Settings → Shortcuts (21 Dec, approved: UI/shortcuts/index.html; the user's recording of 20 Dec): every shortcut in
// one place, each changed with a click and the new keys. In Friday's Mac app the keys from any app come first: never
// one your Mac or another app uses (the Mac app says which it couldn't take, and why); then the in-app keys. In Friday
// for Linux's window (22 Dec, approved: UI/linux-app) the same, where its desktop lets apps have such keys.

import { useEffect, useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { query } from "@/api/client"
import { IN_PAGE } from "@/api/wire"
import { type Here, theApp, useHere, useOnLinux } from "@/host"
import { Switch } from "@/components/fr/controls"
import { useSettings } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { actionOf, ANYWHERE, type AnywhereAction, asCaps, asInApp, asLabeled, caps, clash, FIXED, IN_APP, type InAppAction, keymap, ONLY_MODIFIERS, placed, pressed, said, stays } from "@/lib/shortcuts"
import { useAi } from "./AiConnect"
import { Field, SectionHead } from "./SettingsPage"

type Kept = { anywhere: boolean; open: string; new_event: string; ask_claude: string; keys: Record<string, string> }
type Changing = { action: string; anywhere: boolean }
type Clash = { action: string; key: string; other: string; anywhere: boolean; across?: boolean } // `across`: one works from any app, one in Friday

const DEFAULTS = Object.fromEntries(ANYWHERE.map((a) => [a.action, a.key])) as Record<AnywhereAction, string>

export function Shortcuts() {
  const kept = (useSettings().data as { shortcuts?: Kept } | undefined)?.shortcuts
  const save = useCommand("settings_set", { label: () => "Saved" })
  const linux = useOnLinux() // a Linux keyboard: Ctrl where a Mac's has ⌘ (hooks/useKeys.ts takes either)
  const app = !!theApp() // told when the keys change, it takes them at once; told new ones are waited for, it lets go of
  // its own meanwhile, or pressing one here would do what it does instead of being read (22 Dec)
  const here = useHere()
  const fromAny = app && here?.keys !== false
  const ai = useAi().name
  const taken = useQuery({ queryKey: ["shortcuts_taken"], queryFn: () => query("shortcuts_taken"), enabled: fromAny, refetchInterval: 2000 })
  const [changing, setChanging] = useState<Changing | null>(null)
  const [asked, setAsked] = useState<Clash | null>(null)
  const [hint, setHint] = useState<string | null>(null)
  const map = keymap(kept?.keys)
  const anywhere: Record<AnywhereAction, string> = kept ? { open: kept.open, new_event: kept.new_event, ask_claude: kept.ask_claude } : DEFAULTS

  const fromAnyApp = kept && JSON.stringify([kept.anywhere, kept.open, kept.new_event, kept.ask_claude])
  useEffect(() => {
    if (fromAnyApp) theApp()?.postMessage({ shortcuts: true }) // however they changed: here, or by an Undo
  }, [fromAnyApp])
  const waiting = changing !== null
  useEffect(() => {
    if (!waiting) return
    theApp()?.postMessage({ recording: true })
    return () => theApp()?.postMessage({ recording: false })
  }, [waiting])

  const keep = async (change: Partial<Kept>) => {
    if (!kept) return
    await save({ key: "shortcuts", value: { ...kept, ...change } })
    theApp()?.postMessage({ shortcuts: true }) // the app takes them at once, no restart
  }
  /** The in-app keys as you set them: one back to Friday's own isn't kept as a change. */
  const inApp = (keys: Record<string, string>) =>
    Object.fromEntries(Object.entries(keys).filter(([action, key]) => IN_APP.find((k) => k.action === action)?.key !== key))

  const set = (c: { action: string; key: string; anywhere: boolean; other?: string }, swap = false) => {
    const other = swap ? c.other : undefined
    setAsked(null)
    if (c.anywhere) {
      const was = anywhere[c.action as AnywhereAction]
      return keep({ [c.action]: c.key, ...(other ? { [other]: was } : {}) })
    }
    const was = map[c.action as InAppAction]
    return keep({ keys: inApp({ ...map, [c.action]: c.key, ...(other ? { [other]: was } : {}) }) })
  }

  /** Friday's own, and nothing left asked on a row (23 Dec, the audit: "swap them?" stayed, and Swap then swapped them). */
  const putBack = () => {
    setAsked(null)
    setHint(null)
    setChanging(null)
    void keep({ ...DEFAULTS, keys: {} })
  }

  // Changing one: the next keys pressed (Esc lets it be), before anything else on the page can take them
  useEffect(() => {
    if (!changing) return
    const press = (e: KeyboardEvent) => {
      e.preventDefault()
      e.stopPropagation()
      if (e.key === "Escape") return (setChanging(null), setHint(null))
      if (ONLY_MODIFIERS.has(e.key)) return
      const key = changing.anywhere ? placed(e) : pressed(e)
      if (changing.anywhere && !/(^|\+)(ctrl|cmd)\+/.test(key)) {
        return setHint(`Hold ${linux ? "Ctrl or Super" : "⌃ or ⌘"} too: without, it types a character in every app, which Friday would take.`)
      }
      const inPage = changing.anywhere ? asInApp(key, linux) : key // what it is in Friday, if anything
      const theirs = inPage && stays(changing.anywhere ? "palette" : (changing.action as InAppAction), inPage)
      if (theirs) return setHint(`${said(key, linux)} is “${asLabeled(theirs, linux)}”, which stays: press another.`)
      setChanging(null)
      setHint(null)
      const other = changing.anywhere ? clash(anywhere, changing.action as AnywhereAction, key) : clash(map, changing.action as InAppAction, key)
      if (other) return setAsked({ action: changing.action, key, other, anywhere: changing.anywhere })
      // the app takes one from any app before Friday's page sees it (22 Dec, the review: only its own list was looked at)
      const across = changing.anywhere ? inPage && actionOf(map, inPage) : fromAny && kept?.anywhere && ANYWHERE.find((a) => asInApp(anywhere[a.action], linux) === key)?.action
      if (across) return setAsked({ action: changing.action, key, other: across, anywhere: changing.anywhere, across: true })
      void set({ action: changing.action, key, anywhere: changing.anywhere })
    }
    // a press elsewhere, or another app, lets it be, as it closes Friday's menus (24 Dec, the audit: the next key, typed in
    // another box, was taken as the shortcut)
    const away = () => (setChanging(null), setHint(null))
    const point = (e: PointerEvent) => {
      if (!(e.target instanceof Element && e.target.closest(`[data-shortcut="${changing.action}"]`))) away()
    }
    window.addEventListener("keydown", press, true)
    window.addEventListener("pointerdown", point, true)
    window.addEventListener("blur", away)
    return () => {
      window.removeEventListener("keydown", press, true)
      window.removeEventListener("pointerdown", point, true)
      window.removeEventListener("blur", away)
    }
  })

  if (!kept) return null
  const labelOf = (action: string) => (action === "ask_claude" ? `Ask ${ai}` : ([...IN_APP, ...ANYWHERE].find((k) => k.action === action)?.label ?? action))
  const row = (action: string, label: string, key: string, isAnywhere: boolean, why?: string) => {
    const now = changing?.action === action && changing.anywhere === isAnywhere
    const clashing = asked?.action === action && asked.anywhere === isAnywhere ? asked : null
    // the other would get this one's: not a swap when it can't have it
    const swaps = clashing && !clashing.across && (isAnywhere || !stays(clashing.other as InAppAction, key))
    // picked before it was one that stays (24 Dec, the user's answer: ⌃⌘1–6 are the Go menu's now): said on its row
    const here = isAnywhere ? asInApp(key) : key
    const theirs = here && stays(isAnywhere ? "palette" : (action as InAppAction), here)
    const pick = () => (setAsked(null), setHint(null), setChanging({ action, anywhere: isAnywhere }))
    return (
      <div key={action} className="fr-row" data-shortcut={action} style={{ ...rowStyle, ...(now ? recordingStyle : clashing || why || theirs ? clashStyle : {}) }}>
        <span style={{ minWidth: 0 }}>{label}</span>
        <span style={{ display: "flex", gap: 4, alignItems: "center" }}>
          {now ? (
            <span role="status" style={{ fontFamily: "var(--font-mono)", fontSize: 13, color: "var(--color-accent)" }}>
              Press the new keys… Esc to cancel
            </span>
          ) : (
            <>
              {caps(clashing ? clashing.key : key, linux).map((cap, i) => (
                <Kbd key={i}>{cap}</Kbd>
              ))}
              {clashing ? (
                <>
                  {swaps && (
                    <button className="fr-plain fr-link" onClick={() => void set(clashing, true)} aria-label={`Swap ${label} and ${labelOf(clashing.other)}`} style={change}>
                      Swap
                    </button>
                  )}
                  <button className="fr-plain fr-link" onClick={pick} aria-label={`Pick another for ${label}`} style={change}>
                    Pick another
                  </button>
                </>
              ) : (
                <button className="fr-plain fr-link" onClick={pick} aria-label={`Change ${label}`} style={change}>
                  Change
                </button>
              )}
            </>
          )}
        </span>
        {/* the row's whole width under it: beside the keys, a narrow window left it a word a line */}
        {why && !now && !clashing && <small style={note}>{`${said(key, linux)}: ${why}. Not taken: pick another.`}</small>}
        {theirs && !why && !now && !clashing && <small style={note}>{`${said(key, linux)} is “${theirs}”, which stays: pick another.`}</small>}
        {clashing && <small style={note}>{`${said(clashing.key, linux)} is ${labelOf(clashing.other)} already: ${swaps ? "swap them, or " : ""}pick another.`}</small>}
        {now && hint && <small style={note}>{hint}</small>}
      </div>
    )
  }

  return (
    <>
      <SectionHead title="Shortcuts" note="Click a shortcut to change it, then press the new keys." />
      {fromAny && (
        <Field name="From any app" note={linux ? `Work while Friday is in the background. If another app answers to one of these too, change it here.${here?.asks ? " This desktop asks you once whether Friday may have them." : ""}` : "Work while Friday is in the background. Friday never takes keys your Mac uses. If another app answers to one of these too, change it here."}>
          <label style={{ display: "flex", alignItems: "center", gap: 10, padding: "0 10px 6px" }}>
            <Switch on={kept.anywhere} onToggle={() => void keep({ anywhere: !kept.anywhere })} label="Use these from any app" />
            <span>Use these from any app</span>
          </label>
          <div style={{ display: "flex", flexDirection: "column", gap: 2, opacity: kept.anywhere ? 1 : 0.55 }}>
            {ANYWHERE.map((a) => row(a.action, labelOf(a.action), anywhere[a.action], true, kept.anywhere ? taken.data?.[a.action] : undefined))}
          </div>
        </Field>
      )}
      {here && <OnThisDesktop here={here} />}
      <Field name="In Friday" note="Single keys work when you aren't typing.">
        <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {IN_APP.map((k) => row(k.action, k.label, map[k.action], false))}
          {FIXED.filter((f) => !((linux || IN_PAGE) && f.mac)).map((f) => (
            <div key={f.label} className="fr-row" style={rowStyle}>
              <span style={{ minWidth: 0 }}>
                {asLabeled(f.label, linux)}
                {f.note && <small style={small}>{f.note}</small>}
              </span>
              <span style={{ display: "flex", gap: 4 }}>
                {asCaps(f.keys, linux).map((cap) => (
                  <Kbd key={cap}>{cap}</Kbd>
                ))}
              </span>
            </div>
          ))}
        </div>
      </Field>
      <button className="fr-plain fr-link" onClick={putBack} style={{ ...change, marginTop: 14 }}>
        Put back Friday’s shortcuts
      </button>
    </>
  )
}

/** Friday for Linux's window: opening at login, and what this desktop hasn't got, said rather than a switch that would
 * do nothing. */
function OnThisDesktop({ here }: { here: Here }) {
  const client = useQueryClient()
  const login = () => {
    client.setQueryData<Here>(["here"], { ...here, login: !here.login })
    theApp()?.postMessage({ login: !here.login })
  }
  return (
    <Field name="On this computer">
      <label style={{ display: "flex", alignItems: "center", gap: 10, padding: "0 10px 6px" }}>
        <Switch on={here.login} onToggle={login} label="Open Friday when you log in" />
        <span>
          Open Friday when you log in
          <small style={small}>{here.tray ? "In the top bar, without its window" : `In the background, for its notifications${here.keys ? " and keys" : ""}`}</small>
        </span>
      </label>
      {!here.keys && <p style={{ ...small, padding: "0 10px 6px", margin: 0 }}>This desktop doesn’t let apps have keys that work everywhere, so Friday’s work in its own window.</p>}
      {!here.tray && <p style={{ ...small, padding: "0 10px 6px", margin: 0 }}>This desktop has no place for Friday’s icon and its timer. On GNOME, the AppIndicator extension adds one.</p>}
    </Field>
  )
}

function Kbd({ children }: { children: React.ReactNode }) {
  return (
    <kbd style={{ minWidth: 24, padding: "2px 7px", borderRadius: 6, background: "var(--color-bg)", boxShadow: "0 0 0 1px color-mix(in srgb, var(--color-text) 8%, transparent), 0 1px 0 color-mix(in srgb, var(--color-text) 14%, transparent)", font: "inherit", fontFamily: "var(--font-mono)", fontSize: 12, textAlign: "center" }}>
      {children}
    </kbd>
  )
}

const rowStyle: React.CSSProperties = { display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", columnGap: 16, rowGap: 2, alignItems: "center", padding: "7px 10px", borderRadius: 9 }
const recordingStyle: React.CSSProperties = { background: "color-mix(in oklab, var(--color-accent) 10%, transparent)", boxShadow: "inset 0 0 0 1.5px var(--color-accent)" }
const clashStyle: React.CSSProperties = { background: "color-mix(in oklab, var(--fr-mark) 8%, transparent)", boxShadow: "inset 3px 0 0 var(--fr-mark)" }
const small: React.CSSProperties = { display: "block", fontSize: 12, color: "var(--color-neutral-500)" }
const note: React.CSSProperties = { ...small, gridColumn: "1 / -1", color: "var(--fr-warn)" } // --fr-mark is a fill: too faint for words in the light
const change: React.CSSProperties = { fontSize: 13, fontWeight: 600, padding: "2px 4px" }
