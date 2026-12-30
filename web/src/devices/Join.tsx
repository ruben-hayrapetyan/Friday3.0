// "Already use Friday on another device?" (change 1, drawn 25 Dec): nine words typed here, or a code scanned, and this
// device has the whole week too. In Settings → Devices, and in the first minute.
import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useId, useState } from "react"
import { errorWords, joinDevices, lookAtWords } from "@/api/client"
import "./devices.css"
import { thisDevice } from "./thisDevice"

type Found = Awaited<ReturnType<typeof lookAtWords>>
const NINE = 9
const TYPED = 700 // ms after the last letter: a word half typed isn't one of them yet

const counted = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`

/** What's on this device already, which it can bring: "4 to-dos and 1 event". */
export const hereAlready = ({ todos, events }: Pick<Found, "todos" | "events">): string =>
  [todos && counted(todos, "to-do"), events && counted(events, "event")].filter(Boolean).join(" and ")

export function Join({ start = "", onJoined }: { start?: string; onJoined?: () => void }) {
  const client = useQueryClient()
  const id = useId()
  const { name, kind } = thisDevice()
  const [text, setText] = useState(start)
  const [found, setFound] = useState<Found | null>(null)
  const [wrong, setWrong] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [joined, setJoined] = useState(false)
  const words = text.toLowerCase().match(/[a-z]+/g) ?? []
  const all = words.join(" ")
  const enough = words.length >= NINE

  // They're handed over once, so they're asked about once, however the box is typed in after.
  useEffect(() => {
    setWrong(null)
    if (!enough) return
    const wait = setTimeout(() => lookAtWords(all).then(setFound, (e) => setWrong(errorWords(e))), TYPED)
    return () => clearTimeout(wait)
  }, [all, enough])

  const join = async (bring: boolean) => {
    setBusy(true)
    try {
      const devices = await joinDevices(name, bring)
      setJoined(true)
      onJoined?.()
      client.setQueryData(["devices"], devices)
      void client.invalidateQueries()
    } catch (e) {
      setWrong(errorWords(e))
    } finally {
      setBusy(false)
    }
  }

  if (joined)
    return (
      <div role="status" className="dv-col">
        <b>You're in step</b>
        <span className="fr-kicker">This {kind} has the whole week now, and keeps planning offline.</span>
      </div>
    )
  const here = found && hereAlready(found)
  const them = found && found.todos + found.events === 1 ? "it" : "them"
  return (
    <div className="dv-col">
      <label htmlFor={id}>
        <b>Already use Friday on another device?</b>
      </label>
      <input className="input" id={id} value={text} onChange={(e) => setText(e.target.value)} disabled={!!found} placeholder="Type its nine words, or scan its code" autoCapitalize="none" autoComplete="off" autoCorrect="off" spellCheck={false} style={{ width: "100%" }} />
      <div aria-live="polite" className="dv-col">
        {found ? (
          <>
            <span>
              This joins <b>{found.name}</b>.{here && ` There ${found.todos + found.events === 1 ? "is" : "are"} ${here} on this ${kind} already.`}
            </span>
            <span className="dv-line">
              <button className="btn btn-primary" disabled={busy} onClick={() => join(true)}>
                {here ? `Join and bring ${them}` : "Join"}
              </button>
              {here && (
                <button className="btn btn-secondary" disabled={busy} onClick={() => join(false)}>
                  Join without {them}
                </button>
              )}
            </span>
          </>
        ) : (
          !wrong && <span className="fr-kicker">{!words.length ? "They're good once, for 15 minutes." : enough ? "Looking…" : `${NINE - words.length} more ${words.length === NINE - 1 ? "word" : "words"}`}</span>
        )}
        {wrong && (
          <span role="alert" style={{ color: "var(--fr-warn)" }}>
            {wrong}
          </span>
        )}
      </div>
    </div>
  )
}
