// The small controls v22 repeats everywhere (theme/friday.css draws them).

import { type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type ReactNode, type RefObject, useEffect, useRef, useState } from "react"
import { useMenuPlace } from "@/lib/menuPlace"

/** A Phosphor icon by name, e.g. `gear-six`; `fill` for the filled set. */
export function Icon({ name, size, fill, style }: { name: string; size?: number; fill?: boolean; style?: CSSProperties }) {
  return <i className={`${fill ? "ph-fill" : "ph"} ph-${name}`} style={{ fontSize: size, ...style }} aria-hidden />
}

export interface Option<T> {
  value: T
  label: ReactNode
  name?: string // what it's called in full, where its label is shortened (To-do's lists on a phone)
  hint?: ReactNode // under its label, in the open list only (a calendar's account)
  note?: ReactNode // under that, what picking it would do that you'd want to know first (24 Dec: what stays behind)
}

/** A segmented control: one of a few options. */
export function Seg<T extends string | number>(props: {
  options: readonly (Option<T> | T)[]
  value: T | null
  onPick: (value: T) => void
  size?: "small" | "big"
  onBg?: boolean
  label?: string
}) {
  const { options, value, onPick, size, onBg, label } = props
  return (
    <div className={`fr-seg ${size ?? ""} ${onBg ? "on-bg" : ""}`} role="group" aria-label={label}>
      {options.map((o) => {
        const option: Option<T> = typeof o === "object" ? o : { value: o, label: String(o) }
        return (
          <button key={String(option.value)} aria-label={option.name} aria-pressed={option.value === value} onClick={() => onPick(option.value)}>
            {option.label}
          </button>
        )
      })}
    </div>
  )
}

/** A dropdown: the value on a button, the options in a floating list; Escape or a click elsewhere closes it. Every
 * dropdown in Friday is one (20 Nov: the system's own, in Settings and an event's pane, were "default dropdown menus"
 * the user didn't love). Opened, the chosen option is in view: a long list (times, a service's models) opens at it. */
export function Menu<T extends string>(props: { options: readonly Option<T>[]; value: T; onPick: (value: T) => void; label: string; disabled?: boolean }) {
  const { options, value, onPick, label, disabled } = props
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const escape = useMenuClose(open, setOpen, box, button)
  const list = useRef<HTMLDivElement>(null)
  useMenuPlace(open, button, list) // over the page beside its button: nothing clips it, and it stays on the screen
  const arrows = useListKeys(open, list)
  return (
    <div ref={box} className="fr-menu" onKeyDown={(e) => (escape(e), arrows(e))}>
      <button ref={button} className="fr-menu-button" aria-haspopup="listbox" aria-expanded={open} aria-label={label} disabled={disabled} onClick={() => setOpen(!open)}>
        <MenuChoice options={options} value={value} />
        <Icon name="caret-down" size={12} />
      </button>
      {open && (
        <div ref={list} className="fr-float fr-menu-list" role="listbox" aria-label={label}>
          {options.map((o) => (
            <button
              key={o.value}
              role="option"
              aria-selected={o.value === value}
              onClick={() => {
                onPick(o.value)
                setOpen(false)
                button.current?.focus()
              }}
            >
              {o.hint || o.note ? (
                <span className="fr-menu-option">
                  <span>{o.label}</span>
                  {o.hint && <span className="fr-menu-hint">{o.hint}</span>}
                  {o.note && <span className="fr-menu-hint">{o.note}</span>}
                </span>
              ) : (
                <span>{o.label}</span>
              )}
              {o.value === value && <Icon name="check" size={13} />}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** The chosen option's words, in a cell as wide as the longest option's (the others laid under it, unseen): the
 * button keeps its width whichever is picked, and is no wider than they need (14 Nov). The others' words are drawn
 * by CSS from an attribute, so they aren't text a search of the page, or a screen reader, would come upon. */
export function MenuChoice<T extends string>({ options, value }: { options: readonly Option<T>[]; value: T }) {
  const chosen = options.some((o) => o.value === value)
  return (
    <span className="fr-menu-choice">
      {!chosen && <span data-chosen="">{value}</span>}
      {options.map((o) =>
        o.value === value ? (
          <span key={o.value} data-chosen="">
            {o.label}
          </span>
        ) : typeof o.label === "string" ? (
          <span key={o.value} aria-hidden data-label={o.label} />
        ) : (
          <span key={o.value} aria-hidden>
            {o.label}
          </span>
        ),
      )}
    </span>
  )
}

/** An open menu's list closes on Escape or a press outside `box`; Escape puts the focus back on its `button` (the audit,
 * 12 Nov: the pigment menu had no Escape). Returns the menu's own key handler: an Escape that closes the list goes no
 * further, not to the pane or dialog it's in (the audit, 31 Oct), while one pressed with it closed does. The window
 * hears Escape too, for when the focus is nowhere (a click in Safari doesn't focus a button). While it's open its button
 * is marked, so a popup or dialog around it knows that the Escape is the list's (23 Dec, the audit: menuOpenIn). */
export function useMenuClose(open: boolean, setOpen: (open: boolean) => void, box: RefObject<HTMLElement | null>, button: RefObject<HTMLButtonElement | null>): (e: ReactKeyboardEvent) => void {
  const shut = useRef(setOpen)
  shut.current = setOpen
  useEffect(() => {
    if (!open) return
    const opener = button.current
    opener?.setAttribute("data-list-open", "")
    const away = (e: PointerEvent) => box.current && !box.current.contains(e.target as Node) && shut.current(false)
    const escape = (e: KeyboardEvent) => e.key === "Escape" && (shut.current(false), button.current?.focus())
    window.addEventListener("pointerdown", away)
    window.addEventListener("keydown", escape)
    return () => {
      opener?.removeAttribute("data-list-open")
      window.removeEventListener("pointerdown", away)
      window.removeEventListener("keydown", escape)
    }
  }, [open, box, button])
  return (e) => {
    if (!open || e.key !== "Escape") return
    e.stopPropagation()
    shut.current(false)
    button.current?.focus()
  }
}

/** An open list's options by the keyboard: the one chosen has the focus as it opens, or the first; the arrows, Home and
 * End go through them, and only here, so the page neither scrolls nor turns its day. They're buttons, so Return picks.
 * (24 Dec, the audit: the menus said they were lists, where the arrows are how you choose, and only Tab went through.) */
export function useListKeys(open: boolean, list: RefObject<HTMLElement | null>): (e: ReactKeyboardEvent) => void {
  const options = () => [...(list.current?.querySelectorAll<HTMLElement>("[role='option']") ?? [])]
  const go = (option: HTMLElement | undefined) => (option?.focus({ preventScroll: true }), option?.scrollIntoView?.({ block: "nearest" }))
  useEffect(() => {
    if (open) go(options().find((o) => o.getAttribute("aria-selected") === "true") ?? options()[0])
  }, [open])
  return (e) => {
    if (!open || !["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return
    e.preventDefault()
    e.stopPropagation()
    const all = options()
    const at = all.indexOf(document.activeElement as HTMLElement)
    go(all[e.key === "Home" ? 0 : e.key === "End" ? all.length - 1 : e.key === "ArrowDown" ? Math.min(at + 1, all.length - 1) : Math.max(at - 1, 0)])
  }
}

export function Switch({ on, onToggle, label }: { on: boolean; onToggle: () => void; label: string }) {
  return (
    <button
      className="fr-switch"
      role="switch"
      aria-checked={on}
      aria-label={label}
      onClick={(e) => {
        e.stopPropagation()
        onToggle()
      }}
    >
      <span />
    </button>
  )
}

export function Chip(props: { on?: boolean; swatch?: string; onClick: () => void; children: ReactNode; title?: string; disabled?: boolean }) {
  return (
    <button className="fr-chip" aria-pressed={props.on ?? false} onClick={props.onClick} title={props.title} disabled={props.disabled}>
      {props.swatch && <span className="fr-swatch" style={{ background: props.swatch }} />}
      {props.children}
    </button>
  )
}

/** A round check for to-dos. */
export function Check({ done, onToggle, small, label }: { done: boolean; onToggle: () => void; small?: boolean; label?: string }) {
  const size = small ? 15 : 18
  return (
    <button
      className="fr-check"
      role="checkbox"
      aria-checked={done}
      aria-label={label ?? (done ? "Mark not done" : "Mark done")}
      style={{ width: size, height: size }}
      onClick={(e) => {
        e.stopPropagation()
        onToggle()
      }}
    >
      {done && <Icon name="check" size={small ? 9 : 11} />}
    </button>
  )
}

/** A square check inside a list of choices: only its picture. The button it's in says it, with aria-pressed (23 Dec, the
 * audit: a checkbox inside a button is read by nobody). */
export function Box({ on }: { on: boolean }) {
  return (
    <span className="fr-box" aria-hidden="true" data-on={on || undefined}>
      {on && <Icon name="check" size={11} />}
    </span>
  )
}

/** A heading in the design's display face. */
export function H({ size, children, style, id }: { size: number; children: ReactNode; style?: CSSProperties; id?: string }) {
  return (
    <span id={id} className="fr-h" style={{ fontSize: size, lineHeight: size >= 26 ? 1 : 1.2, ...style }}>
      {children}
    </span>
  )
}
