// Settings → Phone (C61, 8 Nov: your phone's browser over Tailscale, everything Friday does; paired by scanning a QR
// code; paired until you remove it). The switch makes Friday answer on this Mac's Tailscale address too; a phone
// opens Friday only once paired. Everything stays on this Mac: the phone is a window onto it, so the Mac must be on
// and awake for the phone to reach it. Below, the iPhone app's link through iCloud (C145, 10 Dec: "yes" to a line
// saying how it's going), once the Mac app has said: linked and when it last synced, or why not. Until a phone has
// linked, where to get the app, with a QR code (phone_status.iphone_app: a test user's Friday on a Mac, 14 Dec), and
// beside it what keeps iCloud from being ready, while that's so.

import { useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { query, type Schemas } from "@/api/client"
import { Icon, Switch } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { when } from "@/lib/format"
import { useShell } from "@/shell/ShellContext"
import { SectionHead } from "./SettingsPage"
import { computerWords, useOnLinux } from "@/host"

/** A QR code the server drew (segno's SVG, never anything typed in), `size` pixels square: the SVG has no size of its
 * own, only a viewBox, so all of it scales into the box (14 Dec: with segno's own 222px, a 180px box cut two of its
 * corner squares off and no camera could read it). */
export function QrCode({ svg, label, size }: { svg: string; label: string; size: number }) {
  return (
    <span
      aria-label={label}
      role="img"
      style={{ width: size, height: size, flex: "none", lineHeight: 0, borderRadius: 8, overflow: "hidden" }}
      dangerouslySetInnerHTML={{ __html: svg.replace("<svg ", `<svg width="${size}" height="${size}" `) }}
    />
  )
}

/** The iPhone app's link as the Mac app last said it (phone_status.iphone): one line, in the Mac app's own words. None
 * for a link that never was and isn't spoken of any more (23 Dec, the audit: a bare "Not linked." for good, in place of
 * where to get the app, after iCloud wasn't ready once). */
export function iphoneWords(link: Schemas["IPhoneLink"], today: string): string | null {
  const since = link.synced ? when(link.synced, today) : null
  switch (link.state) {
    case "linked":
      return `Linked through iCloud · last synced ${since ?? when(link.at, today)}`
    case "unlinked":
      return `Not linked. ${link.said ?? ""}`.trim()
    case "failed":
      return `Couldn't sync at ${when(link.at, today)}. ${link.said ?? ""}`.trim()
    case "stopped":
      return since && `Hasn't synced since ${since}.`
  }
}

export function Phone() {
  const linux = useOnLinux()
  const { today } = useShell()
  const status = useQuery({ queryKey: ["phone_status"], queryFn: () => query("phone_status"), refetchInterval: 10_000 }).data
  const set = useCommand("phone_set", { label: (o) => o.result.message ?? "Saved" })
  const forget = useCommand("phone_forget", { label: (o) => o.result.message ?? "Removed" })
  const pairing = useCommand("phone_pair", { quiet: true })
  // The code shown, and the phones there were before it: it works once and for a while, then goes, saying which
  // (23 Dec, the audit: it stayed, looking as good as new, and the next phone was turned away)
  const [code, setCode] = useState<(Schemas["PairCode"] & { before: string[] }) | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const phones = status?.phones ?? []
  const paired = code && phones.find((p) => !code.before.includes(p.id))
  useEffect(() => {
    if (!paired) return
    setOver(`That code paired ${paired.name}. Each code works once.`)
    setCode(null)
  }, [paired])
  useEffect(() => {
    if (!code) return
    const wait = setTimeout(() => (setOver("That code has expired."), setCode(null)), code.minutes * 60_000)
    return () => clearTimeout(wait)
  }, [code])
  if (!status) return null
  const pair = async () => {
    const made = (await pairing({}))?.result
    setOver(null)
    setCode(made ? { ...made, before: phones.map((p) => p.id) } : null)
  }
  const where = status.name ?? status.address
  const linkWords = status.iphone && iphoneWords(status.iphone, today)
  const offer = status.iphone?.synced ? null : status.iphone_app // until a phone has linked
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <SectionHead title="Phone" note={computerWords("Use Friday in your phone’s browser over Tailscale. Your data stays on this Mac.", linux)} />
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <Switch on={status.on} onToggle={() => (setCode(null), setOver(null), set({ on: !status.on }))} label="Use Friday on my phone" />
        <span style={{ fontWeight: 500 }}>Use Friday on my phone</span>
      </div>
      <span className="fr-kicker" style={{ color: status.on && !where ? "var(--fr-warn)" : undefined }}>
        {computerWords(
          !status.on
            ? "Off: Friday answers on this Mac alone."
            : where
              ? `On at ${where}. Your Mac must be awake for your phone to reach it.`
              : "This Mac isn't on Tailscale. Open Tailscale and sign in; Friday is reachable within seconds.",
          linux,
        )}
      </span>
      {status.on && where && (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {code ? (
            <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
              <QrCode svg={code.svg} label="Pairing code to scan" size={180} />
              <span style={{ display: "flex", flexDirection: "column", gap: 6, maxWidth: 320 }}>
                <span>Point your phone's camera at the code and open the link. That phone is then paired until you remove it here.</span>
                <span className="fr-kicker">Works once, for {code.minutes} minutes. Your phone needs Tailscale on, with the same account.</span>
                <button className="btn btn-ghost" onClick={() => setCode(null)} style={{ alignSelf: "flex-start", fontSize: 12 }}>
                  Hide the code
                </button>
              </span>
            </div>
          ) : (
            <>
              {over && (
                <span role="status" className="fr-kicker">
                  {over}
                </span>
              )}
              <button className="btn btn-primary" onClick={pair} style={{ alignSelf: "flex-start" }}>
                <Icon name="qr-code" />
                Pair a phone
              </button>
            </>
          )}
        </div>
      )}
      <div style={{ display: "flex", flexDirection: "column" }}>
        <span className="fr-eyebrow">Paired</span>
        {status.phones.length === 0 && <span className="fr-kicker">No phone yet.</span>}
        {status.phones.map((p) => (
          <div key={p.id} className="fr-row" style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: "10px 0" }}>
            <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <span style={{ fontWeight: 500 }}>{p.name}</span>
              <span className="fr-kicker">
                Paired {when(p.paired, today)}
                {p.last_used ? ` · last opened ${when(p.last_used, today)}` : " · not opened yet"}
              </span>
            </span>
            <button className="btn btn-ghost" onClick={() => forget({ id: p.id })} title="It can't open Friday until it's paired again" style={{ fontSize: 12, color: "var(--fr-due)" }}>
              Remove
            </button>
          </div>
        ))}
      </div>
      {(linkWords || offer) && (
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="fr-eyebrow">iPhone app</span>
          {linkWords && (
            <span className="fr-kicker" style={{ color: status.iphone?.state === "linked" ? undefined : "var(--fr-warn)" }}>
              {linkWords}
            </span>
          )}
          {offer && (
            <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap", marginTop: 4 }} data-testid="iphone-app-offer">
              <QrCode svg={offer.svg} label="Code to open Friday for iPhone on the App Store" size={132} />
              <span style={{ display: "flex", flexDirection: "column", gap: 6, maxWidth: 360 }}>
                <span>Friday for iPhone shows this plan on your phone and sends what you change there back here, through your iCloud.</span>
                <span className="fr-kicker">Point your iPhone's camera at the code to open it on the App Store. Sign in to the same iCloud on your iPhone as on this Mac, then open the app.</span>
                <a className="btn btn-ghost" href={offer.url} target="_blank" rel="noreferrer" style={{ alignSelf: "flex-start" }}>
                  <Icon name="device-mobile" />
                  Get it on the App Store
                </a>
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
