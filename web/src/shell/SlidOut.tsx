// The sidebar slid over the page in a narrow window: a dialog's keys while it's open (23 Dec, the audit: only a press
// beside it closed it, and Tab went on through the page under it). Picking something in it is done with it: a link, or
// what's marked `data-pick`.

import type { ReactNode } from "react"
import { useDialogKeys } from "@/dialogs/Dialogs"

export function SlidOut({ width, onClose, children }: { width: string; onClose: () => void; children: ReactNode }) {
  const box = useDialogKeys(onClose)
  return (
    <>
      <div onClick={onClose} style={{ position: "absolute", inset: 0, zIndex: 30, background: "color-mix(in srgb, #000 40%, transparent)" }} />
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Menu" className="fr-float" onClick={(e) => (e.target as HTMLElement).closest("a, [data-pick]") && onClose()} style={{ position: "absolute", left: 0, top: 0, bottom: 0, width, zIndex: 31, display: "flex", borderRadius: 0, outline: "none" }}>
        {children}
      </div>
    </>
  )
}
