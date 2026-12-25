// The update popup (H124; since 15 Nov whenever a new version is found, H208/H209) with every newer version's
// notes, Later and Update; then the download with its seconds counting and Stop, which you can close and keep
// working; and once the new version first opens, what changed in it, shown once (H118). Settings → Updates opens
// the same popup (`dialog === "update"`).

import { useCallback, useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { H, Icon } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { Modal } from "@/dialogs/Dialogs"
import { inMacApp, useSetup } from "@/dialogs/Setup"
import { nextStart, useHere, useOnLinux } from "@/host"
import { useShell } from "@/shell/ShellContext"
import { headline, newest, popupOpen, progressLine, shownOf, type UpdateStatus, type UpdateVersion, useLookWhenOpened, useNewPageForNewServer, useSwapWhenReady, useUpdateAct, useUpdates } from "./updates"

const SECTIONS = [["new", "New"], ["changed", "Changed"], ["fixed", "Fixed"]] as const

/** One version's notes: its sentence, then New, Changed and Fixed (a heading only when it has lines; H143). */
export function Notes({ version, titled }: { version: UpdateVersion; titled: boolean }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {titled && <H size={18}>Friday {version.shown || version.version}</H>}
      <span style={{ textWrap: "pretty" }}>{version.summary}</span>
      {SECTIONS.map(([key, title]) =>
        version[key]?.length ? (
          <div key={key} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <span className="fr-kicker">{title}</span>
            <ul style={{ margin: 0, paddingLeft: 18, listStyle: "disc", display: "flex", flexDirection: "column", gap: 2 }}>
              {version[key]?.map((line) => <li key={line}>{line}</li>)}
            </ul>
          </div>
        ) : null,
      )}
    </div>
  )
}

// When the download under way began: its own, whether or not the window is open (23 Dec, the audit: closed and opened
// again a minute in, it read "60% · 0 s").
let began: number | null = null
function useBegan(state: UpdateStatus["state"] | undefined): void {
  useEffect(() => {
    began = state === "downloading" ? (began ?? Date.now()) : null
  }, [state])
}

function useSeconds(running: boolean): number {
  const [, tick] = useState(0)
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(timer)
  }, [running])
  return running && began !== null ? (Date.now() - began) / 1000 : 0
}

function Progress({ status, onStop, onClose }: { status: UpdateStatus; onStop: () => void; onClose: () => void }) {
  const seconds = useSeconds(status.state === "downloading")
  const done = status.state === "ready"
  const quitting = status.restart === "quit"
  const linux = useOnLinux()
  const here = useHere()
  // Friday for Linux puts it in itself; the Mac app swaps it in, which a browser can't: it said it was restarting, and
  // sat there (23 Dec, the audit)
  const now = linux
    ? "Friday is restarting into it; this page loads again once it's back…"
    : inMacApp() ? "Friday is restarting into it…" : "Open the Friday app to finish updating."
  const later = linux
    ? `It goes in the next time Friday starts: ${nextStart(!!here)}.`
    : "It goes in when you quit Friday, and opens the next time you do."
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ height: 6, borderRadius: 3, background: "color-mix(in srgb, var(--color-text) 10%, transparent)", overflow: "hidden" }}>
        <div style={{ width: `${Math.round((done ? 1 : (status.progress ?? 0)) * 100)}%`, height: "100%", background: "var(--color-accent)", transition: "width .4s" }} />
      </div>
      {done ? (
        <span>{quitting ? later : now}</span>
      ) : (
        <>
          <span className="tnum" style={{ color: "var(--color-neutral-400)" }}>{progressLine(status.progress ?? 0, seconds, status.trying)}</span>
          <span style={{ fontSize: 13, color: "var(--color-neutral-400)" }}>You can close this and keep working; Friday carries on.</span>
        </>
      )}
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
        {!done && (
          <button className="btn btn-secondary" onClick={onStop} title="Stop; nothing changes">
            Stop
          </button>
        )}
        <button className="btn btn-primary" onClick={onClose}>
          {done ? "OK" : "Close"}
        </button>
      </div>
    </div>
  )
}

/** `onShown`: told as one of its windows opens and closes, for what opens after it (shell/opening.ts). */
export function UpdateDialogs({ onShown }: { onShown?: (open: boolean) => void }) {
  const { dialog, setDialog, tour } = useShell()
  const status = useUpdates().data
  const setup = useSetup()
  const act = useUpdateAct()
  // closed for the version it showed: a newer one opens it again (H209, 15 Nov: closing hid every later version too)
  const [closedFor, setClosedFor] = useState<string | null>(null)
  const toast = useToast()
  const navigate = useNavigate()
  useSwapWhenReady(status, useCallback(() => void act("update_install"), [act]))
  useNewPageForNewServer()
  useLookWhenOpened(status?.checks)
  useBegan(status?.state)
  const asked = dialog === "update"
  // One window at a time: with another open, what comes meanwhile waits until it closes (23 Dec, the audit: it opened
  // under Setup, out of sight, and took the keys; 24 Dec: and over the morning's brief). So does the first tour, and one
  // that's showing (24 Dec, the audit: just after Setup the two opened together); asked for, it's shown.
  const touring = tour || setup.isPending || (!!setup.data?.done && setup.data.toured === false)
  const waits = (dialog !== null || touring) && !asked
  const open = !!status && !waits && popupOpen(status, asked, closedFor)
  // closed while it downloads, one that fails is said (23 Dec, the audit: it went quiet, and seemed on its way)
  const was = useRef(status?.state)
  const heldBefore = useRef(status?.held)
  useEffect(() => {
    const failed = was.current === "downloading" && status?.state === "failed"
    // it didn't start when it was tried: there's nothing left to show here, so Settings has why (25 Dec)
    const refused = was.current === "downloading" && !!status?.held && status.held !== heldBefore.current
    was.current = status?.state
    heldBefore.current = status?.held
    if (refused && !open) toast({ message: status.held ?? "", tone: "error", action: dialog === "setup" ? undefined : { label: "See why", run: () => navigate("/settings/updates") } })
    if (failed && !open) toast({ message: `Friday ${shownOf(newest(status))} couldn't be downloaded`, tone: "error", action: dialog === "setup" ? undefined : { label: "See it", run: () => setDialog("update") } }) // it would close Setup
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status?.state])
  const news = !!status?.whats_new?.length
  const shown = !!status && !waits && ((open && !!newest(status)) || (!open && news))
  useEffect(() => onShown?.(shown), [onShown, shown])
  if (!status || waits) return null
  const working = status.state === "downloading" || status.state === "ready"
  if (news && !open) return <WhatsNew status={status} onSeen={() => act("whats_new_seen")} />
  if (!open || !newest(status)) return null
  const close = () => {
    setClosedFor(newest(status)?.version ?? null)
    if (asked) setDialog(null)
  }
  const later = () => {
    if (!working) void act("update_later")
    close()
  }
  const versions = status.versions ?? []
  return (
    <Modal onClose={later} width={560} label="Update Friday">
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 2 }}>
          <H size={24}>{working ? headline(status) : `Friday ${shownOf(newest(status))} is ready`}</H>
          <span style={{ fontSize: 13, color: "var(--color-neutral-400)" }}>
            You have {status.have_shown ?? status.have}
            {newest(status)?.test ? " · for test users, before everyone" : ""}
          </span>
        </div>
        <button className="btn btn-icon btn-ghost" onClick={later} aria-label="Close" style={{ width: 28, height: 28 }}>
          <Icon name="x" />
        </button>
      </div>
      <div className="fr-scroll-column" style={{ display: "flex", flexDirection: "column", gap: 18, maxHeight: "50vh", overflowY: "auto" }}>
        {versions.map((v) => (
          <Notes key={v.version} version={v} titled={versions.length > 1} />
        ))}
      </div>
      {status.message && <span style={{ color: "var(--fr-warn)" }}>{status.message}</span>}
      {working ? (
        <Progress status={status} onStop={() => act("update_stop")} onClose={close} />
      ) : (
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
          <button className="btn btn-secondary" onClick={later} title="Ask again tomorrow, or as soon as a newer version is out">
            Later
          </button>
          <button className="btn btn-primary" onClick={() => (setClosedFor(null), act("update_start"))}>
            Update
          </button>
        </div>
      )}
    </Modal>
  )
}

/** The first time a new version opens: what changed since the one you had, once (H118). */
function WhatsNew({ status, onSeen }: { status: UpdateStatus; onSeen: () => void }) {
  const versions = status.whats_new ?? []
  return (
    <Modal onClose={onSeen} width={560} label={`What's new in Friday ${status.have_shown ?? status.have}`}>
      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        <span className="fr-kicker">Updated</span>
        <H size={24}>What's new in Friday {status.have_shown ?? status.have}</H>
      </div>
      <div className="fr-scroll-column" style={{ display: "flex", flexDirection: "column", gap: 18, maxHeight: "55vh", overflowY: "auto" }}>
        {versions.map((v) => (
          <Notes key={v.version} version={v} titled={versions.length > 1} />
        ))}
      </div>
      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <button className="btn btn-primary" onClick={onSeen}>
          Got it
        </button>
      </div>
    </Modal>
  )
}
