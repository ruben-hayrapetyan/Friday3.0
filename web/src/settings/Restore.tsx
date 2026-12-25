// Going back to a backup (24 Dec, the user's answer; drawn that day): a row under "Back up" that opens the backups
// Friday makes each night, or a file you downloaded; then what goes, said before anything does; then what Friday is as
// of, with the way back to today. The server does it as one write and keeps how things are now first
// (commands/restoring.py), so the page only asks, and shows where it stands: that's read from Friday, so every window
// says the same.

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useEffect, useRef, useState } from "react"
import { errorWords, query, type Schemas, sendBackup } from "@/api/client"
import { IN_PAGE } from "@/api/wire"
import { Icon } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { useCommand } from "@/hooks/useCommand"
import { sentence } from "@/projects-v2/ProjectOptions"
import { useOnce } from "./Held"
import { Spinner } from "./TokenIntegration"

type Look = Schemas["BackupLook"]

/** One line of the backups' box: what it is, what it does, its button. */
export function BackupRow({ icon, title, note, children }: { icon: string; title: string; note: string; children: ReactNode }) {
  return (
    <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "8px 14px" }}>
      <Icon name={icon} size={18} />
      <span style={{ flex: "1 1 200px", display: "flex", flexDirection: "column", gap: 2 }}>
        <span style={{ fontWeight: 500 }}>{title}</span>
        <span className="fr-kicker" style={{ textWrap: "pretty" }}>
          {note}
        </span>
      </span>
      {children}
    </div>
  )
}

export function Restore() {
  const client = useQueryClient()
  const toast = useToast()
  const { data } = useQuery({ queryKey: ["backups"], queryFn: ({ signal }) => query("backups", undefined, signal) })
  const [step, setStep] = useState<"closed" | "which" | Look>("closed")
  const [busy, once] = useOnce()
  const [trouble, setTrouble] = useState<string | null>(null)
  const restore = useCommand("backup_restore")
  const file = useRef<HTMLInputElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const opener = useRef<HTMLButtonElement>(null)
  const moved = useRef(false) // the focus follows what you press here; never on its own as the page opens
  const done = data?.restored && data.come_back ? data.restored : null

  // what you pressed has gone from the page: the focus goes to what took its place
  useEffect(() => {
    if (!moved.current) return
    moved.current = false
    ;(box.current ?? opener.current)?.focus()
  }, [step, done])

  const go = (to: typeof step) => {
    moved.current = true
    setTrouble(null)
    setStep(to)
  }
  /** What it would undo, asked of Friday, and with it whether the file can be gone back to at all. */
  const look = (name: string | Promise<string>) =>
    once(async () => {
      setTrouble(null)
      try {
        go(await query("backup_look", { file: await name }))
      } catch (error) {
        setTrouble(errorWords(error))
      }
    })
  const choose = (picked: File) => look(sendBackup(picked).then((sent) => sent.file))
  const goBack = async (name: string) => {
    const out = await restore({ file: name })
    if (!out) return // refused: a toast says why, and nothing has changed
    // shown at once here; the rest of the page is read again as for any change
    client.setQueryData<Schemas["BackupsOut"]>(["backups"], (was) => was && { ...was, restored: out.result.come_back ? out.result.name : null, come_back: out.result.come_back })
    if (!out.result.come_back) toast({ message: out.result.message }) // it's today again: no line stays to say so
    go("closed")
  }
  /** Back to today: straight away when you've done nothing since, else what goes is said first. */
  const comeBack = (name: string) =>
    once(async () => {
      setTrouble(null)
      try {
        const found = await query("backup_look", { file: name })
        if (found.nothing) await goBack(name)
        else go(found)
      } catch (error) {
        setTrouble(errorWords(error))
      }
    })

  const said = trouble && (
    <span role="alert" style={{ fontSize: 12, color: "var(--fr-due)", textWrap: "pretty" }}>
      {trouble}
    </span>
  )
  const asking = (label: string, inside: ReactNode) => (
    <div
      ref={box}
      tabIndex={-1}
      role="group"
      aria-label={label}
      aria-busy={busy}
      onKeyDown={(e) => {
        if (e.key !== "Escape" || busy) return
        e.stopPropagation()
        go("closed")
      }}
      style={{ display: "flex", flexDirection: "column", gap: 4, outline: "none" }}
    >
      <span style={{ fontWeight: 500 }}>{label}</span>
      {inside}
    </div>
  )

  if (typeof step === "object")
    return asking(
      `Go back to ${step.name}?`,
      <>
        <span style={{ textWrap: "pretty" }}>{step.said} {IN_PAGE ? "Until you close Friday, you can come back to how things are now." : "Friday first keeps a backup of how things are now, so you can come back. Your calendars aren’t touched."}</span>
        <span style={{ display: "flex", flexWrap: "wrap", gap: 6, paddingTop: 6 }}>
          <button className="btn btn-primary" onClick={() => once(() => goBack(step.file))} disabled={busy} style={{ fontSize: 12 }}>
            {busy ? (
              <>
                <Spinner /> Going back…
              </>
            ) : (
              "Restore it"
            )}
          </button>
          <button className="btn btn-ghost" onClick={() => go("closed")} disabled={busy} style={{ fontSize: 12 }}>
            Cancel
          </button>
        </span>
      </>,
    )
  if (step === "which")
    return asking(
      "Which one?",
      <>
        {data?.backups.map((b) => (
          <button key={b.file} className="fr-plain fr-hover-soft" onClick={() => look(b.file)} disabled={busy} style={{ display: "flex", flexWrap: "wrap", gap: "0 8px", alignItems: "baseline", textAlign: "left", padding: "6px 8px", borderRadius: 5 }}>
            {sentence(b.name)}
            {b.before && <span className="fr-kicker">before you went back</span>}
          </button>
        ))}
        {data?.backups.length === 0 && !IN_PAGE && <span className="fr-kicker">Friday makes its first one tonight.</span>}
        {said}
        <span style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6, paddingTop: 6 }}>
          <button className="btn btn-ghost" onClick={() => file.current?.click()} disabled={busy} style={{ fontSize: 12 }}>
            Choose a file…
          </button>
          <button className="btn btn-ghost" onClick={() => go("closed")} disabled={busy} style={{ fontSize: 12 }}>
            Cancel
          </button>
          {busy && (
            <span className="fr-kicker" role="status">
              <Spinner /> Looking…
            </span>
          )}
        </span>
        <input
          ref={file}
          type="file"
          accept=".db"
          aria-label="A backup you downloaded"
          style={{ display: "none" }}
          onChange={(e) => {
            const picked = e.target.files?.[0]
            e.target.value = "" // so the same file can be chosen again
            if (picked) void choose(picked)
          }}
        />
      </>,
    )
  if (done)
    return (
      <div ref={box} tabIndex={-1} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "8px 14px", outline: "none" }}>
        <Icon name="clock-counter-clockwise" size={18} />
        <span role="status" style={{ flex: "1 1 200px", textWrap: "pretty" }}>
          Friday is as it was {done}.
        </span>
        {said}
        <button className="btn btn-secondary" onClick={() => comeBack(data!.come_back!)} disabled={busy} style={{ fontSize: 12 }}>
          {busy ? (
            <>
              <Spinner /> Going back…
            </>
          ) : (
            "Come back to today"
          )}
        </button>
      </div>
    )
  return (
    <BackupRow icon="clock-counter-clockwise" title="Restore" note={IN_PAGE ? "From a file you downloaded, here or in Friday for Mac or Linux." : "Friday keeps one from each night. A file you downloaded works too."}>
      <button ref={opener} className="btn btn-secondary" onClick={() => go("which")} style={{ fontSize: 12 }}>
        Restore…
      </button>
    </BackupRow>
  )
}
