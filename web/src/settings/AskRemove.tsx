// A removal nothing can undo asks first (23 Dec, the audit: one click on Remove deleted an app password, a sign-in or an
// AI key, and a new one had to be made): the button, then what goes and what bringing it back takes, with the same
// button again and Keep, as removing a Google account has. In a row that wraps, the question takes a line of its own.

import { type CSSProperties, useState } from "react"
import { useOnce } from "./Held"

export function AskRemove(props: { says: string; label?: string; className?: string; style?: CSSProperties; onYes: () => Promise<unknown> }) {
  const { says, label = "Remove", className = "btn btn-secondary", style, onYes } = props
  const [asking, setAsking] = useState(false)
  const [busy, once] = useOnce()
  if (!asking)
    return (
      <button className={className} onClick={() => setAsking(true)} style={{ fontSize: 12, ...style }}>
        {label}
      </button>
    )
  return (
    <span style={{ flexBasis: "100%", display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 10px" }}>
      <span style={{ fontSize: 12, color: "var(--color-neutral-300)", textWrap: "pretty", flex: "1 1 240px" }}>{says}</span>
      <span style={{ display: "flex", gap: 6 }}>
        <button className="btn btn-ghost" onClick={() => once(async () => (await onYes()) && setAsking(false))} disabled={busy} style={{ fontSize: 12, color: "var(--fr-due)" }}>
          {label}
        </button>
        <button className="btn btn-ghost" onClick={() => setAsking(false)} disabled={busy} style={{ fontSize: 12 }}>
          Keep
        </button>
      </span>
    </span>
  )
}
