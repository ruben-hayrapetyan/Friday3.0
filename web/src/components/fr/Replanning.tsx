/** "Replanning…" in a page's head (Plan, To-do) while a change is planned: a dot and the word, or the dot alone. */
export function Replanning({ tight }: { tight: boolean }) {
  // in a full row (What if on, a lateness note) the word gives way, down to the dot, after the note's words have: it
  // was drawn over Day and 3 days (20 Nov, the user's screenshot)
  return (
    <span role="status" title="Replanning…" style={{ flex: "0 1 auto", minWidth: 7, overflow: "hidden", display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, color: "var(--color-accent-200)", whiteSpace: "nowrap" }}>
      <span aria-hidden style={DOT} />
      {tight ? <span className="sr-only">Replanning…</span> : <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>Replanning…</span>}
    </span>
  )
}

export const DOT = { width: 7, height: 7, flex: "none", borderRadius: "50%", background: "var(--color-accent)", animation: "fr-pulse 1.2s ease-in-out infinite" } as const
