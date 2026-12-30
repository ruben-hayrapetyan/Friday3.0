// Settings → Devices (change 1, drawn 25 Dec): the devices that show this week, a way to add one, and a way for this one
// to join. Each keeps the whole week by itself; what passes between them is sealed (src/friday/server/post.py).
import { useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { useLocation } from "react-router"
import { errorWords, type Invitation, inviteDevice, yourDevices } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { Join } from "@/devices/Join"
import { lastHeard, standing } from "@/devices/lastHeard"
import { iconOf, thisDevice } from "@/devices/thisDevice"
import { DeviceCard, OwnCard } from "./DeviceCard"
import { QrCode } from "./Phone"
import { SectionHead } from "./SettingsPage"

const OFTEN = 2_000 // while the words are shown (the other device is in your hand), or nothing is known of the others yet

export function Devices() {
  const { name, kind } = thisDevice()
  const scanned = (useLocation().state as { words?: string } | null)?.words
  const [shown, setShown] = useState<(Invitation & { before: string[] }) | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  const [opened, setOpened] = useState<string | null>(null) // the device whose card is open, by its number
  const devices = useQuery({ queryKey: ["devices"], queryFn: yourDevices, refetchInterval: ({ state: { data } }) => (shown || (data?.others.length && data.reached === null) ? OFTEN : 10_000) }).data
  const others = devices?.others ?? []
  const [joined, setJoined] = useState(false) // from here just now: what it says of that stays

  const came = shown && others.find((d) => !shown.before.includes(d.id))?.name
  useEffect(() => {
    if (!came) return
    setSaid(`${came} joined.`)
    setShown(null)
  }, [came])
  useEffect(() => {
    if (!shown) return
    const over = setTimeout(() => (setSaid("Those words are over. Add a device to get new ones."), setShown(null)), shown.minutes * 60_000)
    return () => clearTimeout(over)
  }, [shown])

  const add = async () => {
    setAsking(true)
    setSaid(null)
    try {
      setShown({ ...(await inviteDevice(name, location.href.split("#")[0])), before: others.map((d) => d.id) })
    } catch (e) {
      setSaid(errorWords(e))
    } finally {
      setAsking(false)
    }
  }
  if (!devices) return null
  const card = others.find((d) => d.id === opened)
  return (
    <div className="dv">
      <SectionHead title="Devices" note="Each device keeps the whole week and works offline. A small server passes sealed messages between them and can't read any." />
      <div>
        <Row icon={iconOf(name)} name={`This ${kind}`} onOpen={others.length ? () => setOpened(devices.id) : undefined} />
        {others.map((d) => (
          <Row key={d.id} icon={iconOf(d.name)} name={d.name} note={standing(d, devices.reached)} onOpen={() => setOpened(d.id)} />
        ))}
      </div>
      {opened !== null && opened === devices.id && <OwnCard devices={devices} onClose={() => setOpened(null)} onLeft={() => setSaid(`This ${kind} is on its own now, with the week it had.`)} />}
      {card && <DeviceCard key={card.id} device={card} heard={devices.reached === null ? undefined : lastHeard(card)} onClose={() => setOpened(null)} onRemoved={() => setSaid(`${card.name} was removed. What Friday has on it is erased as soon as it's online.`)} />}
      {shown ? (
        <div className="dv-col">
          <div className="dv-line dv-code">
            <QrCode svg={shown.svg} label="A code to scan" size={148} />
            <ol className="dv-nine" aria-label="Nine words">
              {shown.words.map((word, n) => (
                <li key={n}>{word}</li>
              ))}
            </ol>
          </div>
          <span className="fr-kicker">Scan it, or type the words on the other device. Good once, for {shown.minutes} minutes.</span>
        </div>
      ) : (
        <div className="dv-col">
          {said && (
            <span role="status" className="fr-kicker">
              {said}
            </span>
          )}
          <button className="btn btn-primary" onClick={add} disabled={asking} style={{ alignSelf: "flex-start" }}>
            Add a device
          </button>
        </div>
      )}
      {(joined || !others.length) && !shown && <Join start={scanned} onJoined={() => setJoined(true)} />}
    </div>
  )
}

/** A device; pressed, its card. */
function Row({ icon, name, note, onOpen }: { icon: string; name: string; note?: string; onOpen?: () => void }) {
  const inside = (
    <>
      <Icon name={icon} size={20} />
      <span className="dv-name">{name}</span>
      <span className="fr-kicker">{note}</span>
      {onOpen && <Icon name="caret-right" size={12} />}
    </>
  )
  if (!onOpen) return <div className="fr-row dv-row">{inside}</div>
  return (
    <button type="button" className="fr-row dv-row" onClick={onOpen}>
      {inside}
    </button>
  )
}
