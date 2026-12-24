// New ongoing project, as New project asks: a name, a tag, and hours a week (− and +, as New project's length).
// Rhythm, carry-over, priority and pause are in its popup once it's made.

import { useRef, useState } from "react"
import { Chip, H } from "@/components/fr/controls"
import { useDialogKeys } from "@/dialogs/Dialogs"
import { useAreas } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { useStillOpen } from "@/hooks/useStillOpen"
import { useLook } from "@/theme/LookProvider"
import { LengthField } from "@/todo/Pickers"
import { MOST_A_WEEK } from "./model"
import { menuOpenIn } from "./Rows"

export function NewOngoing({ onClose }: { onClose: (id?: number) => void }) {
  const { color } = useLook()
  const areas = (useAreas().data ?? []).filter((a) => !a.archived).map((a) => a.name)
  const [title, setTitle] = useState("")
  const [area, setArea] = useState<string | null>(null)
  const [hours, setHours] = useState(3)
  const add = useCommand("ongoing_add", { label: () => "Ongoing project made; Friday finds it time each week" })
  const sending = useRef(false) // a second click while the first is on its way makes it once
  const stillOpen = useStillOpen()
  const [busy, setBusy] = useState(false)
  const create = async () => {
    if (sending.current || !title.trim()) return
    sending.current = true
    setBusy(true)
    try {
      const out = await add({ title: title.trim(), hours_per_week: hours, area })
      if (out && stillOpen()) onClose((out.result as { id: number }).id)
    } finally {
      sending.current = false
      setBusy(false)
    }
  }
  const box = useDialogKeys(() => !menuOpenIn(box.current) && onClose()) // as New project's (23 Dec, the audit: Escape did nothing)
  return (
    <div className="fr-scrim">
      <div onClick={() => onClose()} style={{ position: "absolute", inset: 0 }} />
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label="New ongoing project" className="fr-float fr-dialog" style={{ width: "min(560px, 100%)", outline: "none" }}>
        <H size={26}>New ongoing project</H>
        <span className="fr-kicker" style={{ marginTop: -6 }}>
          Hours a week with no deadline, like a language, an instrument or reading.
        </span>
        <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => e.key === "Enter" && create()} placeholder="Name, e.g. Guitar practice" aria-label="Name" style={{ fontSize: 15 }} autoFocus />
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <span className="fr-kicker">Tag</span>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            <Chip on={area === null} onClick={() => setArea(null)}>
              No tag
            </Chip>
            {areas.map((a) => (
              <Chip key={a} on={area === a} swatch={color(a)} onClick={() => setArea(a)}>
                {a}
              </Chip>
            ))}
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span className="fr-kicker" style={{ width: 120 }}>
            Hours a week
          </span>
          <LengthField value={Math.round(hours * 60)} onPick={(m) => m && setHours(m / 60)} most={MOST_A_WEEK} label="Hours a week" unit=" a week" amounts={[60, 120, 180, 300, 480, 600]} />
          <span className="fr-kicker">From this week; this week's rest counts as part of a week.</span>
        </div>
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
          <button className="btn btn-ghost" onClick={() => onClose()}>
            Cancel
          </button>
          <button className="btn btn-primary" onClick={create} disabled={!title.trim() || busy}>
            Create ongoing project
          </button>
        </div>
      </div>
    </div>
  )
}
