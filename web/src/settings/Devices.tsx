// Settings → Devices (change 1, drawn 25 Dec): the devices that show this week, a way to add one, and a way for this one
// to join. Each keeps the whole week by itself; what passes between them is sealed (src/friday/server/post.py).
import { useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { useLocation } from "react-router"
import { errorWords, type Invitation, inviteDevice, yourDevices } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { Join } from "@/devices/Join"
import { iconOf, thisDevice } from "@/devices/thisDevice"
import { QrCode } from "./Phone"
import { SectionHead } from "./SettingsPage"

const OFTEN = 2_000 // while the words are shown: the other device is in your hand

export function Devices() {
  const { name, kind } = thisDevice()
  const scanned = (useLocation().state as { words?: string } | null)?.words
  const [shown, setShown] = useState<(Invitation & { before: string[] }) | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  const devices = useQuery({ queryKey: ["devices"], queryFn: yourDevices, refetchInterval: shown ? OFTEN : 10_000 }).data
  const others = devices?.others ?? []
  const [joined, setJoined] = useState(false) // from here just now: what it says of that stays

  const came = shown && others.find((d) => !shown.before.includes(d))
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
      setShown({ ...(await inviteDevice(name, location.href.split("#")[0])), before: others })
    } catch (e) {
      setSaid(errorWords(e))
    } finally {
      setAsking(false)
    }
  }
  if (!devices) return null
  return (
    <div className="dv">
      <SectionHead title="Devices" note="Each device keeps the whole week and works offline. A small server passes sealed messages between them and can't read any." />
      <div>
        <Row icon={iconOf(name)} name={`This ${kind}`} />
        {others.map((d) => (
          <Row key={d} icon={iconOf(d)} name={d} note={devices.reached ? "In step" : "Waiting for the internet"} />
        ))}
      </div>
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

const Row = ({ icon, name, note }: { icon: string; name: string; note?: string }) => (
  <div className="fr-row dv-row">
    <Icon name={icon} size={20} />
    <span>{name}</span>
    {note && <span className="fr-kicker">{note}</span>}
  </div>
)
