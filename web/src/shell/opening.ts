// What opens by itself as Friday does, one window at a time: setup the first time, then the updater's window or What's
// new, then each morning the brief, once.

import { useCallback, useEffect, useRef, useState } from "react"
import { briefDue, useBriefSwitch } from "@/dialogs/Dialogs"
import { useSetup } from "@/dialogs/Setup"
import { useUpdates } from "@/updates/updates"
import { useShell } from "./ShellContext"

export function useOpening() {
  const { today, dialog, setDialog } = useShell()
  const setup = useSetup().data
  const setupDone = setup?.done
  const toured = setup?.toured
  const [briefOn] = useBriefSwitch()
  // The updater's windows first, so not before Friday has said whether there's one: the brief opened under What's new,
  // out of sight, with the keys, and counted as shown (24 Dec, the audit). A ref too: they open in the same turn this
  // looks, before the state is here.
  const updates = useRef(false)
  const [updating, setUpdating] = useState(false)
  const onUpdates = useCallback((open: boolean) => {
    updates.current = open
    setUpdating(open)
  }, [])
  const asked = !useUpdates().isPending
  // The day the morning brief was decided for: the quests wait for it, so a reload doesn't show the two at once (the
  // quests' check ran first, with nothing open yet); the brief comes first and the quests come back when it closes.
  const [briefDecided, setBriefDecided] = useState<string | null>(null)
  useEffect(() => {
    if (setupDone === false && dialog !== "setup") setDialog("setup") // the first time Friday opens: a few questions before anything else, and back if anything took its place
    else if (setupDone && toured !== undefined && briefOn !== undefined && briefDecided !== today && asked && !updates.current) {
      if (toured && briefOn && briefDue(today)) setDialog("brief") // not on top of the first quests
      setBriefDecided(today)
    }
  }, [today, setDialog, setupDone, toured, briefOn, dialog, briefDecided, asked, updating])
  return { setupDone, toured, briefDecided, onUpdates }
}
