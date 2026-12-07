// A name you change where it is (6 Dec, the user: "when i click on an exam, after making it i can't change the date ...
// i want everything to be customizable if the user clicks on the space"): an exam's, a project's, a step's, an ongoing
// project's. A click turns it into a box of the same size; Enter or leaving the box keeps the new name, Escape puts
// the old one back. Hovering says it can be changed: a soft wash and a pencil (fr-editable, theme/friday.css).

import { type CSSProperties, useState } from "react"
import { Icon } from "@/components/fr/controls"

export function Renamable(props: {
  value: string
  onRename: (name: string) => void
  /** what it is, for the box's label and the hint: "exam", "project", "step" */
  what: string
  /** a heading's size (the name at the top of a popup); else the text around it */
  heading?: number
  style?: CSSProperties
}) {
  const { value, onRename, what, heading, style } = props
  const [naming, setNaming] = useState(false)
  const [text, setText] = useState(value)
  const font: CSSProperties = heading ? { fontSize: heading, lineHeight: heading >= 26 ? 1.08 : 1.2 } : {}
  const keep = () => {
    const name = text.trim().replace(/\s+/g, " ")
    setNaming(false)
    if (name && name !== value) onRename(name)
  }
  if (naming)
    return (
      <input
        autoFocus
        className={`input fr-renaming${heading ? " fr-h" : ""}`}
        value={text}
        maxLength={200}
        aria-label={`Rename the ${what} ${value}`}
        onFocus={(e) => e.target.select()}
        onChange={(e) => setText(e.target.value)}
        onBlur={keep}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.preventDefault(), keep())
          else if (e.key === "Escape") (e.preventDefault(), e.stopPropagation(), setText(value), setNaming(false))
        }}
        style={{ ...font, ...style, width: "100%", minWidth: 0 }}
      />
    )
  return (
    <button
      type="button"
      className={`fr-plain fr-editable${heading ? " fr-h" : ""}`}
      onClick={() => (setText(value), setNaming(true))}
      title={`Click to rename the ${what}`}
      style={{ ...font, ...style, overflowWrap: "anywhere", alignSelf: "flex-start", maxWidth: "100%" }}
    >
      {value}
      <span className="fr-edit-hint" aria-hidden>
        <Icon name="pencil-simple" size={heading ? Math.round(heading * 0.55) : 13} />
      </span>
    </button>
  )
}
