// Shortcuts (v22): what the keyboard does.

import { useOnLinux } from "@/host"
import { SectionHead } from "./SettingsPage"

const KEYS: [string, string[]][] = [
  ["Search everything", ["⌘", "K"]],
  ["Search everything, as on a Mac", ["⌘", "F"]],
  ["Add a to-do", ["N"]],
  ["Shove: take time back", ["S"]],
  ["Change pace", ["P"]],
  ["Start or pause the timer", ["Space"]],
  ["Day, 3 days, week or month", ["D", "3", "W", "M"]],
  ["Earlier or later period", ["[", "]"]],
  ["Show or hide the to-do list", ["T"]],
  ["Move the selected block by 15 minutes", ["↑", "↓"]],
  ["Open the selected block's to-do", ["Enter"]],
  ["Undo", ["⌘", "Z"]],
  ["Close a panel", ["Esc"]],
  ["The next or previous message in the Inbox", ["↑", "↓"]],
  ["Answer how much of a task you did, in the Inbox", ["1", "2", "3", "4"]],
  ["Accept, edit or reject in the Inbox", ["A", "E", "R"]],
]

export function Shortcuts() {
  const linux = useOnLinux() // a Linux keyboard: Ctrl where a Mac's has ⌘ (hooks/useKeys.ts takes either)
  return (
    <>
      <SectionHead title="Shortcuts" note="Everything on the plan works from the keyboard." />
      {KEYS.map(([action, keys]) => (
        <div key={action} className="fr-row" style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 24, alignItems: "center", padding: "12px 0" }}>
          <span>{linux ? action.replace(", as on a Mac", ", as in other apps") : action}</span>
          <span style={{ display: "flex", gap: 4 }}>
            {keys.map((k) => (linux && k === "⌘" ? "Ctrl" : k)).map((k) => (
              <kbd key={k} style={{ minWidth: 24, padding: "2px 7px", borderRadius: 6, background: "var(--color-bg)", boxShadow: "0 0 0 1px color-mix(in srgb, var(--color-text) 8%, transparent), 0 1px 0 color-mix(in srgb, var(--color-text) 14%, transparent)", font: "inherit", fontSize: 12, textAlign: "center" }}>
                {k}
              </kbd>
            ))}
          </span>
        </div>
      ))}
    </>
  )
}
