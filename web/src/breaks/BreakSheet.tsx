// A break day's list on a phone (26 Dec): up from the bottom when you tap the break's line, as the iPhone app's does. A
// phone has no room for it beside the hours (breaks/BreakLane.tsx): it lay over the day's date.
import { createPortal } from "react-dom"
import type { Schemas } from "@/api/client"
import { useDialogKeys } from "@/dialogs/Dialogs"
import { BreakDayList } from "./BreakDay"

export function BreakSheet({ date, on, onClose }: { date: string; on: Schemas["VacationDay"]; onClose: () => void }) {
  const box = useDialogKeys(onClose)
  return createPortal(
    <div className="ph-shade" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} tabIndex={-1} className="ph-sheet ph-break" role="dialog" aria-modal="true" aria-label={`${on.name} · day ${on.day_n} of ${on.days}`}>
        <BreakDayList date={date} on={on} onClose={onClose} />
      </div>
    </div>,
    document.body,
  )
}
