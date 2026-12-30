// One of your devices (drawn 26 Dec): its name, when it was last heard from, and removing it; or this one, and leaving the
// others. Removing always erases what Friday has there, and says so before you press it (the user, 27 Dec: "if u remove a
// phone why would u want anythign to be on it").
import { useQueryClient } from "@tanstack/react-query"
import { type FormEvent, type ReactNode, useId, useState } from "react"
import { errorWords, leaveDevices, removeDevice, renameDevice, type YourDevice, type YourDevices } from "@/api/client"
import { H } from "@/components/fr/controls"
import { thisDevice } from "@/devices/thisDevice"
import { Modal } from "@/dialogs/Dialogs"

/** What's asked of your devices, one at a time: what they are after it, or why not. */
function useAsk() {
  const client = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [wrong, setWrong] = useState<string | null>(null)
  const ask = async (does: () => Promise<YourDevices>, then: () => void) => {
    setBusy(true)
    setWrong(null)
    try {
      const devices = await does()
      await client.cancelQueries({ queryKey: ["devices"] }) // one on its way was asked before this
      client.setQueryData(["devices"], devices)
      then()
    } catch (e) {
      setWrong(errorWords(e))
      setBusy(false)
    }
  }
  return { ask, busy, wrong }
}

export function DeviceCard({ device, heard, onClose, onRemoved }: { device: YourDevice; heard?: string; onClose: () => void; onRemoved: () => void }) {
  const [asking, setAsking] = useState(false)
  const { ask, busy, wrong } = useAsk()
  if (!asking)
    return (
      <Card id={device.id} name={device.name} onClose={onClose} heard={heard}>
        <button type="button" className="btn btn-ghost dv-gone" onClick={() => setAsking(true)}>
          Remove this device…
        </button>
      </Card>
    )
  const title = `Remove ${device.name}?`
  return (
    <Modal onClose={onClose} width={420} label={title}>
      <H size={20}>{title}</H>
      <span>Everything Friday has on it is erased: your week, its backups and the accounts it's signed in to. If it's off now, that happens as soon as it's online again.</span>
      <span>Your other devices keep everything.</span>
      {wrong && (
        <span role="alert" className="dv-wrong">
          {wrong}
        </span>
      )}
      <span className="dv-line dv-end">
        <button type="button" className="btn btn-secondary" onClick={() => setAsking(false)} disabled={busy}>
          Cancel
        </button>
        <button type="button" className="btn btn-primary" onClick={() => ask(() => removeDevice(device.id), () => (onRemoved(), onClose()))} disabled={busy}>
          Remove and erase it
        </button>
      </span>
    </Modal>
  )
}

export function OwnCard({ devices, onClose, onLeft }: { devices: YourDevices; onClose: () => void; onLeft: () => void }) {
  const { ask, busy, wrong } = useAsk()
  const { kind } = thisDevice()
  return (
    <Card id={devices.id ?? ""} name={devices.here ?? ""} label={`This ${kind}`} onClose={onClose} wrong={wrong} says={`Leaving keeps this week here. What you change after that stays on this ${kind}, and what your other devices change doesn't reach it.`}>
      <button type="button" className="btn btn-ghost dv-gone" onClick={() => ask(leaveDevices, () => (onLeft(), onClose()))} disabled={busy}>
        Leave the others
      </button>
    </Card>
  )
}

/** The name, which Done or Enter keeps, what's said of the device, and beside Done what else it can do. */
function Card(props: { id: string; name: string; label?: string; heard?: string; says?: string; wrong?: string | null; children: ReactNode; onClose: () => void }) {
  const { id, name, label = name, heard, says, wrong, children, onClose } = props
  const box = useId()
  const [text, setText] = useState(name)
  const { ask, busy, wrong: refused } = useAsk()
  const keep = (e: FormEvent) => {
    e.preventDefault()
    const typed = text.trim()
    if (!typed || typed === name) onClose()
    else void ask(() => renameDevice(id, typed), onClose)
  }
  return (
    <Modal onClose={onClose} width={420} label={label}>
      <form className="dv-card" onSubmit={keep}>
        <div className="dv-pair">
          <label className="fr-kicker" htmlFor={box}>
            Name
          </label>
          <input className="input" id={box} value={text} maxLength={40} onChange={(e) => setText(e.target.value)} />
          {heard && (
            <>
              <span className="fr-kicker">Last heard</span>
              <span>{heard}</span>
            </>
          )}
        </div>
        {says && <span>{says}</span>}
        {(wrong ?? refused) && (
          <span role="alert" className="dv-wrong">
            {wrong ?? refused}
          </span>
        )}
        <span className="dv-line dv-ends">
          {children}
          <button type="submit" className="btn btn-secondary" disabled={busy}>
            Done
          </button>
        </span>
      </form>
    </Modal>
  )
}
