// What a device you removed shows (drawn 26 Dec; the user, 27 Dec: "if u remove a phone why would u want anythign to be
// on it"): what happened to it, and the two ways on. All of Friday here was erased (src/friday/server/erasing.py).
import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { beginAnew, errorWords } from "@/api/client"
import { H } from "@/components/fr/controls"
import { forgetAll } from "@/lib/forgetAll"
import "./devices.css"
import { Join } from "./Join"
import { thisDevice } from "./thisDevice"

export function Removed({ by }: { by: string }) {
  const client = useQueryClient()
  const [joining, setJoining] = useState(false)
  const [wrong, setWrong] = useState<string | null>(null)
  useEffect(() => void forgetAll(), []) // it may have been closed when it was erased

  const begin = async () => {
    try {
      await beginAnew()
      await client.invalidateQueries()
    } catch (e) {
      setWrong(errorWords(e))
    }
  }
  return (
    <main className="dv-removed">
      <div className="dv-col">
        <H size={26}>This {thisDevice().kind} was removed</H>
        <p>You removed it on your {by}, so Friday erased everything it had here. Your other devices still have your week.</p>
        {joining ? (
          <>
            <Join /* which brings your week, and that you know Friday's terms */ />
            <button className="btn btn-ghost" onClick={() => setJoining(false)} style={{ alignSelf: "start" }}>
              Back
            </button>
          </>
        ) : (
          <span className="dv-line">
            <button className="btn btn-primary" onClick={begin}>
              Start a new week
            </button>
            <button className="btn btn-secondary" onClick={() => setJoining(true)}>
              Join with nine words
            </button>
          </span>
        )}
        {wrong && (
          <span role="alert" className="dv-wrong">
            {wrong}
          </span>
        )}
      </div>
    </main>
  )
}
