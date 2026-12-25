// Integrations (v22, shown and explained, decision 134): Google Calendar and Gmail, connected with a button (Google's
// page opens in your browser; no terminal), one Google account or several, the AI's key and daily budget, course feeds, a syllabus upload, a backup,
// and tokens for assistants (the "What was imported" list is gone: your ask, 11 Nov). Controls work only for keys friday.toml doesn't set. Setup's
// last step reuses the Connect button, the feed box, the upload and Gmail's switch.

import { useQuery } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { useNavigate, useSearchParams } from "react-router"
import { errorWords, query, saveBackup, type Schemas } from "@/api/client"
import { IN_PAGE } from "@/api/wire"
import { useToast } from "@/components/Toasts"
import { H, Icon, Switch } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { useSettings, useStatus } from "@/hooks/queries"
import { spoken } from "@/lib/aiName"
import { when } from "@/lib/format"
import { useInbox } from "@/inbox/InboxPage"
import { useShell } from "@/shell/ShellContext"
import { Accounts, ACCOUNTS, inMacApp, LibraryNeeded, PRIVACY } from "./MacAccounts"
import { Calendars, useCalendars, useMacCalendars } from "./Calendars"
import { AccountList, signInAgain } from "./GoogleAccounts"
import { AskRemove } from "./AskRemove"
import { APP_PASSWORDS, GmailAppForm, useGmailAppAccounts } from "./GmailAppForm"
import { accountName, ConnectGoogle, GmailConnect, GmailSwitch, googleWay, offline, readable, useGoogleAccess, useMailAsked, wantsSignIn } from "./GoogleConnect"
import { MailLog } from "./MailLog"
import { AiConnect, NoAi, useAi } from "./AiConnect"
import { SectionHead } from "./SettingsPage"
import { CATALOG, type Entry, grouped, onThisComputer, search } from "./gallery"
import { freeName, LinkIntegration, useLinkSources, ViaMac } from "./LinkIntegration"
import { mailboxesSay, MailIntegration, useMailAccounts } from "./MailIntegration"
import { OutlookMail, Spinner, TokenIntegration, useIntegrations } from "./TokenIntegration"
import { HeldRange, useOnce } from "./Held"
import { BackupRow, Restore } from "./Restore"
import { useDialogKeys } from "@/dialogs/Dialogs"
import { keyWords, leftOut, useOnLinux } from "@/host"
import { useUnsaved } from "@/dialogs/unsaved"

export function Integrations() {
  return (
    <>
      <SectionHead title="Integrations" note="Bring in your calendars, to-dos, deadlines and mail. Open a box to connect it." />
      <Gallery />
      <Backups />
      <p className="fr-kicker" style={{ paddingTop: 18 }}>
        Tokens for assistants and scripts are under <a href="#/settings/tokens">Tokens</a>.
      </p>
    </>
  )
}

const Backups = () => (
  <div className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 14, marginTop: 12, padding: "14px 18px", borderRadius: "var(--radius-lg)", boxShadow: "none" }}>
    <BackupRow icon="download-simple" title="Back up" note="Your tasks, tags, rules and history in one file.">
      {IN_PAGE ? (
        <SaveBackup />
      ) : (
        <a className="btn btn-secondary" href="/api/backup" download style={{ fontSize: 12, color: "var(--color-text)" }}>
          Download
        </a>
      )}
    </BackupRow>
    <Restore />
  </div>
)

/** Download, where the page makes the file itself. */
function SaveBackup() {
  const toast = useToast()
  const save = () => saveBackup().catch((error) => toast({ message: errorWords(error), tone: "error" }))
  return (
    <button className="btn btn-secondary" onClick={() => void save()} style={{ fontSize: 12 }}>
      Download
    </button>
  )
}

/** In its place where Friday runs in the page (change 1): it can't read other sites, so there's nothing to connect, and
 * the week is only in this browser. */
export const BackUp = () => (
  <>
    <SectionHead title="Back up" note="Your week is kept in this browser and nowhere else. Clearing the browser's data removes it, so keep a file of it too." />
    <Backups />
    <p className="fr-kicker" style={{ paddingTop: 18, textWrap: "pretty" }}>
      Calendars, mail and to-do apps are connected in Friday for Mac and Linux: a web page can&rsquo;t read other sites. Bring your week there with this file.
    </p>
  </>
)

/** The gallery (C96, your layout): a search box; what you've connected on top; then each category; a box opens its
 * panel over the gallery, with what it does and, once connected, its settings. */
function Gallery() {
  const [text, setText] = useState("")
  const [open, setOpen] = useState<Entry | null>(null)
  const [from, setFrom] = useState("") // the box that opened the popup, given the focus back when it closes
  const [asked, setAsked] = useSearchParams() // ?open=ai: come from what needs that box (24 Dec, `NoAi`)
  const wanted = asked.get("open")
  useEffect(() => {
    if (!wanted) return
    setOpen(CATALOG.find((e) => e.id === wanted) ?? null)
    setFrom(wanted)
    setAsked({}, { replace: true })
  }, [wanted, setAsked])
  const status = useStatuses()
  // Friday for Linux: nothing only the Mac app connects, but the desktop's own calendars where it has them (host.ts)
  const linux = useOnLinux()
  const here = (useMacCalendars().data ?? []).length > 0
  const catalog = linux ? CATALOG.filter((e) => !leftOut(e.id, linux, here)).map(onThisComputer) : CATALOG
  const found = search(catalog, text)
  const { connected, sections } = grouped(found, new Set(catalog.filter((e) => status(e)?.[2]).map((e) => e.id)))
  const rows: [string, Entry[]][] = [...(connected.length ? [["Connected", connected] as [string, Entry[]]] : []), ...sections]
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <input
        className="input"
        type="search"
        aria-label="Search integrations"
        placeholder="Search integrations: Todoist, Canvas, Gmail…"
        value={text}
        onChange={(e) => setText(e.target.value)}
        style={{ maxWidth: 420, padding: "7px 10px", minHeight: 0, fontSize: 13 }}
      />
      {rows.length === 0 && <span className="fr-kicker">Nothing called “{text}” yet.</span>}
      {rows.map(([title, list]) => (
        <section key={title} aria-label={title} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <H size={13}>{title}</H>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: 10 }}>
            {list.map((e) => (
              <Box key={e.id} entry={e} status={status(e)} onOpen={() => (setOpen(e), setFrom(e.id))} />
            ))}
          </div>
        </section>
      ))}
      {open && <Panel entry={open} from={from} status={status(open)} onClose={() => setOpen(null)} onOpen={(id) => setOpen(catalog.find((e) => e.id === id) ?? null)} />}
    </div>
  )
}

export type Status = [string, string, boolean, boolean?] | null // what it says, its color, connected, being read for the first time

/** Each box's status, from what the cards themselves read. */
function useStatuses(): (e: Entry) => Status {
  const settings = useSettings().data as Record<string, unknown> | undefined
  const mac = useMacCalendars().data ?? []
  const sources = (useInbox().data?.sources ?? []) as { kind: string; enabled: boolean; last_error: string | null; service?: string | null; account?: string | null }[]
  const ai = useAi()
  const integrations = useIntegrations().data ?? []
  const mailboxes = useMailAccounts().data ?? []
  const byPassword = useGmailAppAccounts().data ?? []
  const ok = "var(--color-accent-300)"
  const warn = "var(--fr-warn)"
  // `service`: only the links added from that box; null, only plain ones (the Calendar links box)
  const of = (kind: string, service?: string | null): Status => {
    const mine = sources.filter((x) => x.kind === kind && x.enabled && (service === undefined || (x.service ?? null) === service))
    if (!mine.length) return null
    return mine.some((x) => x.last_error) ? ["Needs a look", warn, true] : [mine.length > 1 ? `${mine.length} connected` : "Connected", ok, true]
  }
  // Google's connection's mail only while "Read my Gmail" is on, as its card has it (24 Dec, the audit: off, the box went
  // on saying Connected, or Needs a look); one by app password whatever that says.
  const gmail = (): Status => {
    const on = (settings?.gmail as { enabled?: boolean } | undefined)?.enabled
    const read = sources.filter((x) => x.kind === "gmail" && x.enabled && (on || (x.account ? byPassword.includes(x.account.toLowerCase()) : byPassword.length > 0)))
    const n = Math.max(read.length, byPassword.length)
    if (!n) return null
    return read.some((x) => x.last_error) ? ["Needs a look", warn, true] : [n > 1 ? `${n} connected` : "Connected", ok, true]
  }
  return (e) => {
    if (e.id === "mac-plan") return settings?.mac_plan === true ? ["On", ok, true] : null
    if (e.id === "mac-calendars") return mac.some((c) => c.on) ? [`Reading ${mac.filter((c) => c.on).length}`, ok, true] : null
    if (e.id === "calendar-links") return of("ics", null)
    if (e.link) return of("ics", e.id)
    if (e.mail) return mailboxesSay(mailboxes.filter((a) => a.provider === e.mail!.provider))
    if (e.id === "google") return of("gcal")
    if (e.id === "gmail") return gmail()
    if (e.id === "ai") return ai.none ? ["None", "var(--color-neutral-500)", false] : ai.ready ? ["Ready", ok, true] : ["Not set up", warn, false]
    if (e.id === "outlook_mail") return mailboxesSay(mailboxes.filter((a) => a.provider === "outlook"))
    if (e.token || e.onMac || e.signIn || e.script) return integrationStatus(integrations.filter((c) => c.kind === e.id))
    return null
  }
}

/** The box of one connected by token, sign-in, script or the Mac app: a problem first, then its first read under
 * way (a spinner, 13 Nov), then connected. */
export function integrationStatus(mine: Pick<Schemas["Connected"], "last_error" | "reading" | "needs_sign_in">[]): Status {
  if (mine.some((c) => c.needs_sign_in)) return ["Sign in again", "var(--fr-warn)", true]
  if (!mine.length) return null
  if (mine.some((c) => c.last_error)) return ["Needs a look", "var(--fr-warn)", true]
  return [mine.some((c) => c.reading) ? "Reading" : "Connected", "var(--color-accent-300)", true, mine.some((c) => c.reading)]
}

function Box({ entry, status, onOpen }: { entry: Entry; status: Status; onOpen: () => void }) {
  return (
    <button
      className="fr-plain"
      onClick={onOpen}
      data-integration={entry.id}
      aria-label={`${entry.name}${status ? `, ${status[0]}` : ""}`}
      style={{ textAlign: "left", display: "grid", gridTemplateColumns: "36px minmax(0,1fr)", gap: 12, alignItems: "start", padding: 14, borderRadius: "var(--radius-lg)", background: "var(--color-bg)", boxShadow: "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 8%, transparent)" }}
    >
      <Tile entry={entry} />
      <span style={{ display: "flex", flexDirection: "column", gap: 3, minWidth: 0 }}>
        <span style={{ fontWeight: 500 }}>{entry.name}</span>
        <span className="fr-kicker" style={{ textWrap: "pretty", lineHeight: 1.35 }}>
          {entry.line}
        </span>
        {status && (
          <span style={{ display: "inline-flex", gap: 5, alignItems: "center", fontSize: 11, color: status[1] }}>
            {status[3] ? <Spinner /> : <span style={{ width: 6, height: 6, borderRadius: "50%", background: status[1] }} />}
            {status[3] ? "Reading for the first time…" : status[0]}
          </span>
        )}
      </span>
    </button>
  )
}

function Tile({ entry }: { entry: Entry }) {
  return (
    <span aria-hidden="true" style={{ width: 36, height: 36, borderRadius: 10, display: "flex", alignItems: "center", justifyContent: "center", background: `color-mix(in srgb, ${entry.hue} 22%, var(--color-surface))`, color: entry.hue }}>
      <Icon name={entry.icon} size={18} />
    </span>
  )
}

/** A box's popup, in the middle of the window over the gallery: Escape, the ×, or a click beside it closes it. It keeps
 * Tab inside it, and closed, gives the focus back to the box that opened it (`from`), wherever that box now sits: one
 * just connected moves up into Connected. */
function Panel({ entry, from, status, onClose, onOpen }: { entry: Entry; from: string; status: Status; onClose: () => void; onOpen: (id: string) => void }) {
  const box = useDialogKeys(onClose, () => document.querySelector<HTMLElement>(`[data-integration="${from}"]`))
  return (
    // a popup in the middle of the window, as Friday's other dialogs are (11 Nov: "a central opening popup which then
    // users can either x out of or hit esc"); a click beside it closes it too
    <div className="fr-scrim" style={{ position: "fixed", zIndex: 40 }}>
      <div role="presentation" onClick={onClose} style={{ position: "absolute", inset: 0 }} />
      <div
        ref={box}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={entry.name}
        className="fr-float fr-dialog"
        style={{ width: "min(600px, 100%)", padding: 22, gap: 16, boxSizing: "border-box", outline: "none" }}
      >
        <div style={{ display: "grid", gridTemplateColumns: "36px minmax(0,1fr) auto", gap: 12, alignItems: "center" }}>
          <Tile entry={entry} />
          <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <H size={17}>{entry.name}</H>
            <span className="fr-kicker">{status ? `${entry.category} · ${status[0]}` : entry.category}</span>
          </span>
          <button className="fr-plain" aria-label="Close" onClick={onClose} style={{ padding: 6, borderRadius: 8 }}>
            <Icon name="x" size={16} />
          </button>
        </div>
        <span style={{ fontSize: 13, textWrap: "pretty" }}>{entry.line}.</span>
        {waitsForAi(entry) && <NoAi>{waitsForAi(entry)}</NoAi>}
        <PanelBody entry={entry} onOpen={onOpen} />
      </div>
    </div>
  )
}

/** What a box brings in that only an AI can read, and so waits while you've chosen none. */
function waitsForAi(entry: Entry): string | null {
  if (entry.id === "gmail" || entry.id === "outlook_mail" || entry.mail) return "No AI is chosen, so new mail waits unread."
  if (entry.id === "slack") return "No AI is chosen, so your mentions wait unread."
  if (entry.id === "syllabus") return "No AI is chosen, so documents wait unread."
  if (entry.id === "ask-ai") return "No AI is chosen, so there's none to ask yet."
  return null
}

/** What each box opens: the card it has always had, or, for one connected by token, its connect form and settings. */
function PanelBody({ entry, onOpen }: { entry: Entry; onOpen: (id: string) => void }) {
  if (entry.id === "outlook_mail")
    return (
      <>
        <OutlookMail entry={entry} />
        <BoxFilters provider="outlook" />
      </>
    )
  if (entry.howTo) return <HowTo entry={entry} />
  if (entry.token || entry.onMac || entry.signIn || entry.script) return <TokenIntegration entry={entry} />
  if (entry.link) return <LinkIntegration entry={entry} />
  if (entry.mail)
    return (
      <>
        <MailIntegration entry={entry} />
        <BoxFilters provider={entry.mail.provider} />
      </>
    )
  if (entry.viaMac) return <ViaMac entry={entry} onOpen={onOpen} />
  switch (entry.id) {
    case "mac-calendars":
      return <MacCalendars />
    case "mac-plan":
      return <MacPlan />
    case "calendar-links":
      return <Feeds />
    case "google":
      return <GoogleDirect />
    case "gmail":
      return <GmailApp onOpen={onOpen} />
    case "ai":
      return <Ai />
    case "ask-ai":
      return <AskClaude />
    case "syllabus":
      return (
        <Card icon="file-pdf" title="Syllabus upload" note="Turns a syllabus PDF or saved course page into classes, readings and assignments in your Inbox." right={<Upload />}>
          <Documents />
        </Card>
      )
  }
  return null
}

/** Nothing to connect, only how to use it (Homebase): its steps, and links when it has any. */
function HowTo({ entry }: { entry: Entry }) {
  const how = entry.howTo!
  const linux = useOnLinux()
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <ol style={{ margin: 0, paddingLeft: 20, listStyle: "decimal", display: "flex", flexDirection: "column", gap: 4, fontSize: 13 }}>
        {how.steps.map((s) => (
          <li key={s}>{keyWords(s, linux)}</li>
        ))}
      </ol>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {how.links.map((l) => (
          <div key={l.url} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <code style={{ fontSize: 12, userSelect: "all" }}>{l.url}</code>
            <span className="fr-kicker">{l.says}</span>
          </div>
        ))}
      </div>
      {how.note && <span className="fr-kicker">{how.note}</span>}
    </div>
  )
}

/** Your plan as a "Friday" calendar in iCloud (C113): Friday's Mac app keeps it equal to the plan, so your iPhone
 * shows it; switched off, it removes the calendar it made. */
function MacPlan() {
  const settings = useSettings().data as Record<string, unknown> | undefined
  const save = useCommand("settings_set", { label: () => "Saved" })
  const on = settings?.mac_plan === true
  // Why there's no calendar, as the Mac app last said (23 Dec, the audit: with Calendars refused the switch said On,
  // and nothing came). Asked again while the box is open: the Mac app looks at the plan each minute.
  const plan = useQuery({ queryKey: ["mac_plan"], queryFn: () => query("mac_plan"), enabled: on, refetchInterval: 20_000 }).data
  const problem = on ? plan?.problem : null
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <span style={{ flex: 1, fontSize: 13, fontWeight: 500 }}>Show my plan in Calendar</span>
        <Switch on={on} onToggle={() => save({ key: "mac_plan", value: !on })} label="Show my plan in Calendar" />
      </div>
      <span className="fr-kicker">
        Keeps a “Friday” calendar in iCloud matching your plan, so your iPhone shows it too. Switching this off removes that calendar.
      </span>
      {(problem || !inMacApp()) && <span style={{ fontSize: 13, color: "var(--fr-warn)" }}>{problem || "This needs Friday's Mac app open, with Calendars on this Mac allowed."}</span>}
    </div>
  )
}

/** The calendars on this Mac (8 Nov: users "can't connect google", and Setup was the only place this was): every
 * calendar the Mac's Calendar app has, Google's too once its account is added to the Mac, with no sign-in in Friday. */
function MacCalendars() {
  const navigate = useNavigate()
  const mac = useMacCalendars().data ?? []
  const linux = useOnLinux()
  const onMac = inMacApp() || mac.length > 0
  const reading = mac.filter((c) => c.on)
  const state: [string, string] = reading.length ? [`Reading ${reading.length}`, "var(--color-accent-300)"] : ["None yet", "var(--fr-warn)"]
  const choose = (
    <button className="fr-link" onClick={() => navigate("/settings/calendars")} style={{ fontSize: 12 }}>
      Choose which calendars count
    </button>
  )
  if (linux)
    return (
      <Card icon="calendar-dots" title="Calendars on this computer" status={state} note="Friday reads every calendar your desktop has. Add Google, Microsoft or Nextcloud to this computer to bring them in.">
        <Accounts calendars={mac} />
        <span>{choose}</span>
        <span className="fr-kicker" style={{ textWrap: "pretty" }}>
          In Settings → Online Accounts, choose the account, sign in and keep Calendar on; its calendars appear here within a minute.
        </span>
      </Card>
    )
  if (!onMac)
    return (
      <Card icon="calendar-dots" title="Your calendars" note="The Mac app reads every calendar on your Mac, with nothing to connect. In a browser, paste a calendar’s private link under Calendar links.">
        <a className="fr-link" href="https://calendar.google.com/calendar/r/settings" target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
          Find your Google calendar's private link (“Secret address in iCal format”)
        </a>
      </Card>
    )
  return (
    <Card icon="calendar-dots" title="Calendars on this Mac" status={state} note="Friday reads every calendar in your Mac’s Calendar app. Add Google, iCloud or Outlook to the Mac to bring them in.">
      {mac.length > 0 && <Accounts calendars={mac} />}
      <span style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 12 }}>
        <a className="fr-link" href={ACCOUNTS}>
          Add an account to this Mac…
        </a>
        {choose}
      </span>
      <span className="fr-kicker" style={{ textWrap: "pretty" }}>
        In System Settings, choose the account, sign in and keep Calendars on; its calendars appear here in seconds.
        {mac.length === 0 && (
          <>
            {" "}
            Nothing here? Allow Friday in{" "}
            <a className="fr-link" href={PRIVACY}>
              Privacy & Security → Calendars
            </a>
            .
          </>
        )}
      </span>
    </Card>
  )
}

/** Whether Google's own connection opens by itself: when it's in use; in your own Friday also while Gmail is on or there
 * are no Mac calendars. Not for Gmail by app password in a download, which switched Gmail on too until 24 Dec (C81). */
export function advancedOpens(p: { direct: boolean; googleCalendar: boolean; gmailOn: boolean; macCalendars: boolean }): boolean {
  return p.googleCalendar || (p.direct && (p.gmailOn || !p.macCalendars))
}

/** Google's own connection and Gmail, under More when the Mac's calendars are the way in: open while either is in use. */
function GoogleDirect() {
  const access = useGoogleAccess()
  const gmail = usePart<{ enabled: boolean }>("gmail")
  const mac = useMacCalendars().data ?? []
  // Only your own Friday carries Google's client (C77); in a download this is for someone with a Google Cloud key of
  // their own, so it stays closed until used.
  const way = googleWay(!!access?.client_file)
  const direct = way.direct
  // Gmail by app password switched `gmail.enabled` on too, so in a download only Google's own connection opens it
  // (C81: a user who connected Gmail properly then saw the key-file card and took Google for calendar-only).
  const used = advancedOpens({ direct, googleCalendar: !!access?.calendar, gmailOn: !!gmail?.enabled, macCalendars: inMacApp() || mac.length > 0 })
  const [open, setOpen] = useState(used)
  useEffect(() => {
    if (used) setOpen(true)
  }, [used])
  return (
    <>
      <button className="fr-plain fr-hover" onClick={() => setOpen(!open)} aria-expanded={open} style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 10px", borderRadius: "var(--radius-md)", alignSelf: "flex-start", color: "var(--color-neutral-300)" }}>
        <Icon name={open ? "caret-down" : "caret-right"} size={13} />
        {way.settingsMore}
      </button>
      {open && (
        <>
          <Google />
          <Gmail />
        </>
      )}
    </>
  )
}

function Card(props: { icon: string; title: string; status?: [string, string]; note: string; right?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14, padding: 18, borderRadius: "var(--radius-lg)", background: "var(--color-bg)" }}>
      <div style={{ display: "grid", gridTemplateColumns: "36px minmax(0,1fr) auto", gap: 14, alignItems: "center" }}>
        <span style={{ width: 36, height: 36, borderRadius: 10, display: "flex", alignItems: "center", justifyContent: "center", background: "var(--color-surface)" }}>
          <Icon name={props.icon} size={18} />
        </span>
        <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
          <span style={{ display: "flex", gap: 8, alignItems: "center", fontWeight: 500 }}>
            {props.title}
            {props.status && (
              <span style={{ display: "inline-flex", gap: 5, alignItems: "center", fontSize: 11, fontWeight: 400, color: props.status[1] }}>
                <span style={{ width: 6, height: 6, borderRadius: "50%", background: props.status[1] }} />
                {props.status[0]}
              </span>
            )}
          </span>
          <span className="fr-kicker" style={{ textWrap: "pretty" }}>
            {props.note}
          </span>
        </span>
        {props.right ?? <span />}
      </div>
      {props.children && (
        <div className="fr-card-body" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {props.children}
        </div>
      )}
    </div>
  )
}

function Command({ text }: { text: string }) {
  return <code style={{ padding: "2px 6px", borderRadius: 4, background: "var(--color-surface)", fontSize: 12 }}>{text}</code>
}

const usePart = <T,>(key: string) => (useSettings().data as Record<string, unknown> | undefined)?.[key] as T | undefined

const CONSENT = "https://console.cloud.google.com/auth/audience"

/** Ask Claude's one setting (27 Oct): whether a change to calendar events waits for your yes, as everything else does. */
function AskClaude() {
  const claude = usePart<{ events_without_asking: boolean }>("claude")
  const status = useStatus().data
  const save = useCommand("settings_set", { label: () => "Saved" })
  const on = !!claude?.events_without_asking
  const ai = useAi().name
  return (
    <Card icon="chat-circle-text" title={`Ask ${ai}`} note={`Ask for changes in your own words${inMacApp() ? " (⌘J)" : ""}; ${spoken(ai)} suggests each one for you to keep or not.`}>
      <label style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <Switch on={on} onToggle={() => save({ key: "claude", value: { ...claude, events_without_asking: !on } })} label="Change calendar events without asking" />
        <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          <span>Change calendar events without asking</span>
          <span className="fr-kicker" style={{ textWrap: "pretty" }}>
            {on ? `Event changes apply as soon as ${spoken(ai)} answers, with Undo.` : `Off: ${spoken(ai)} asks before every change.`} Tasks, rules and settings always ask.
            {(status?.config_keys ?? []).includes("claude") ? " Set in friday.toml." : ""}
          </span>
        </span>
      </label>
    </Card>
  )
}

function Google() {
  const { today } = useShell()
  const status = useStatus().data
  const access = useGoogleAccess()
  const gcal = usePart<{ read: string[]; trusted: string[]; publish: boolean }>("gcal")
  const owned = (status?.config_keys ?? []).includes("gcal")
  const save = useCommand("settings_set", { label: () => "Saved" })
  const sync = useCommand("sync_now", { label: (o) => o.result.message ?? "Syncing" })
  const calendars = useCalendars().data ?? []
  const accounts = access?.accounts ?? []
  const reading = calendars.filter((c) => c.on)
  const connected = !!access?.calendar
  const asking = !access?.justNow && accounts.some((a) => signInAgain(a, calendars)) // until the next sync, after a new sign-in
  const linux = useOnLinux()
  const here = (useMacCalendars().data ?? []).length > 0 // the desktop's own calendars (Linux/calendars.py)
  const wanted = !!gcal && (calendars.length > 0 || gcal.read.length > 0 || gcal.publish)
  const state: [string, string] = !connected ? (wanted ? ["Not connected", "var(--fr-warn)"] : ["Off", "var(--color-neutral-500)"]) : asking ? ["Connect again", "var(--fr-warn)"] : reading.some((c) => c.error && !offline(c.error)) ? ["Trouble reading", "var(--fr-due)"] : reading.some((c) => offline(c.error)) ? ["Offline", "var(--fr-warn)"] : ["Connected", "var(--color-accent-300)"]
  const last = reading.map((c) => c.last_sync).filter(Boolean).sort().at(-1)
  const another = (
    <>
      For a school or work account too. If Google says access is blocked, add that address as a test user in{" "}
      <a className="fr-link" href={CONSENT} target="_blank" rel="noreferrer">
        Google Cloud
      </a>{" "}
      first.
    </>
  )
  return (
    <Card icon="google-logo" title="Google Calendar" status={state} note="Events become fixed time. Friday plans around them.">
      {access && !access.client_file && !connected && (
        <span className="fr-kicker" style={{ color: "var(--fr-warn)", textWrap: "pretty" }}>
          Most people don't need this: {!linux ? "add your Google account to this Mac for its calendars (Calendars on this Mac, at the top)" : here ? "add your Google account to this computer for its calendars (Calendars on this computer, at the top)" : "paste your calendar's private link instead (Calendar links, under Calendars)"}, and connect Gmail with an app password (the Gmail card). This is only for someone with a Google Cloud project of their own.
        </span>
      )}
      <LibraryNeeded className="fr-kicker" />
      {connected && <AccountList accounts={accounts} calendars={calendars} demo={!!status?.demo} justNow={access?.justNow} />}
      {access && !status?.demo && <ConnectGoogle why={connected ? another : undefined} done="Switch on the calendars Friday should read below." />}
      {connected && <Calendars />}
      {connected && gcal && (
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <Switch on={gcal.publish} onToggle={() => !owned && save({ key: "gcal", value: { ...gcal, publish: !gcal.publish } })} label="Publish the plan" />
          <span style={{ display: "flex", flexDirection: "column" }}>
            <span>Publish your plan to a “Friday” calendar</span>
            <span className="fr-kicker">{owned ? "Set in friday.toml." : `One way only. Edit blocks in Friday, not in Google.${accounts.length > 1 ? ` It goes in ${accounts[0].email || "your first account"}.` : ""}`}</span>
          </span>
        </div>
      )}
      {connected && wanted && (
        <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 12, color: "var(--color-neutral-500)" }}>
          <span>{last ? `Last read ${when(last, today)}` : "Not read yet"}</span>
          <button className="btn btn-ghost" onClick={() => sync({})} style={{ fontSize: 12, padding: "2px 8px" }}>
            <Icon name="arrows-clockwise" />
            Sync now
          </button>
        </div>
      )}
    </Card>
  )
}

function Gmail() {
  const ai = useAi()
  const gmail = usePart<{ enabled: boolean }>("gmail")
  const access = useGoogleAccess()
  const granted = !!access?.gmail
  const gmailRead = useGmailRead()
  const allowed = (access?.accounts ?? []).filter((a) => a.gmail)
  const expired = !access?.justNow && allowed.some((a) => wantsSignIn(a.mail_error))
  const trouble = allowed.some((a) => a.mail_error && !offline(a.mail_error))
  const away = allowed.some((a) => offline(a.mail_error))
  const asked = useMailAsked(access?.accounts ?? [])
  const notAllowed: [string, string] | undefined = asked === undefined ? undefined : asked ? ["Needs Google's OK", "var(--fr-warn)"] : ["Not used", "var(--color-neutral-500)"]
  const state: [string, string] | undefined = !gmail?.enabled ? ["Off", "var(--color-neutral-500)"] : !granted ? notAllowed : expired ? ["Connect again", "var(--fr-warn)"] : trouble ? ["Trouble reading", "var(--fr-due)"] : away ? ["Offline", "var(--fr-warn)"] : ai.none ? ["Waits for an AI", "var(--color-neutral-500)"] : ["Reading", "var(--color-accent-300)"]
  return (
    <Card icon="envelope-simple" title="Gmail through Google's connection" status={state} note="Friday suggests due dates and events from new mail; it never sends or deletes. Works only for accounts Google allows; an app password works for any Gmail.">
      <GmailSwitch />
      {gmail?.enabled && <NoAi>No AI is chosen, so new mail waits unread.</NoAi>}
      {gmail?.enabled && <GmailConnect done={ai.none ? undefined : "Friday reads its new mail within the minute."} />}
      {gmail?.enabled && granted && <MailFilters last={gmailRead} />}
    </Card>
  )
}

/** The filters in the box of mail that isn't Gmail, once a mailbox is read there (23 Dec, the audit: with only iCloud or
 * Outlook its box sent you to Gmail's for them, which didn't show them). */
function BoxFilters({ provider }: { provider: string }) {
  const mine = (useMailAccounts().data ?? []).filter((a) => a.provider === provider)
  if (!mine.length) return null
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <MailFilters search={false} last={lastRead(mine)} />
    </div>
  )
}

/** When these mailboxes were last read: the newest time, null before the first, undefined when none could be, whose
 * time is of the try that failed (24 Dec, the audit: "Last read" was any mailbox's, an unread one's too). */
function lastRead(boxes: { last_sync?: string | null; last_error?: string | null }[]): string | null | undefined {
  const reads = boxes.filter((b) => !b.last_error)
  return reads.length || !boxes.length ? (reads.map((b) => b.last_sync).filter((t) => !!t).sort().at(-1) ?? null) : undefined
}

/** The same, of the Gmails read. */
function useGmailRead() {
  return lastRead((useInbox().data?.sources ?? []).filter((s) => s.kind === "gmail" && s.enabled))
}

/** Which mail the AI reads, and what it read lately, however the mail comes in; `search`, with the Gmail search it's
 * found by; `last`, when this box's mail was read (`lastRead`). */
function MailFilters({ search = true, last }: { search?: boolean; last: string | null | undefined }) {
  const status = useStatus().data
  const gmail = usePart<{ enabled: boolean; query: string; sender_domains: string[]; keywords: string[] }>("gmail")
  const owned = status?.config_keys ?? []
  const save = useCommand("settings_set", { label: () => "Saved" })
  const { today } = useShell()
  const sync = useCommand("sync_now", { label: (o) => o.result.message ?? "Syncing" })
  if (!gmail) return null
  return (
        <>
          {search && (
            <>
              <span className="fr-kicker">Mail it looks at</span>
              <span style={{ fontSize: 12 }}>
                <Command text={gmail.query} />
              </span>
            </>
          )}
          <span className="fr-kicker" style={{ textWrap: "pretty" }}>
            The AI reads mail with these words, from these senders, or from a person asking for something by a date. Bulk mail only when its subject has one of the words.
          </span>
          <ListField label="Words" value={gmail.keywords} locked={owned.includes("gmail")} onSave={(keywords) => save({ key: "gmail", value: { ...gmail, keywords } })} />
          <ListField label="Always read mail from" placeholder="cornell.edu" value={gmail.sender_domains} locked={owned.includes("gmail")} onSave={(sender_domains) => save({ key: "gmail", value: { ...gmail, sender_domains } })} />
          <MailLog />
          <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 12, color: "var(--color-neutral-500)" }}>
            {last !== undefined && <span>{last ? `Last read ${when(last, today)}` : "Not read yet"}</span>}
            <button className="btn btn-ghost" onClick={() => sync({})} style={{ fontSize: 12, padding: "2px 8px" }}>
              <Icon name="arrows-clockwise" />
              Sync now
            </button>
          </div>
        </>
  )
}

/** Gmail with an app password (8 Nov: users "can add their own gmails - right now it just errors out for them"): any
 * Gmail with 2-Step Verification on, no Google Cloud project. The password goes to secrets.toml and never comes back. */
function GmailApp({ onOpen }: { onOpen: (id: string) => void }) {
  const accounts = useGmailAppAccounts()
  const ai = useAi()
  const sources = (useInbox().data?.sources ?? []).filter((s) => s.kind === "gmail")
  const connect = useCommand("gmail_app_set", { label: (o) => o.result.message ?? "Connected" })
  const list = accounts.data ?? []
  // its own source, by its account (23 Dec, the audit: by its name, the first of two, called plain "Gmail", said
  // nothing, and ann@ got joann@'s trouble); one from before accounts were kept is the only mailbox's
  const mine = sources.filter((s) => s.enabled)
  const errorOf = (a: string) => (mine.find((s) => s.account?.toLowerCase() === a) ?? (list.length === 1 ? mine.find((s) => !s.account) : undefined))?.last_error
  const gmailRead = useGmailRead()
  const through = useThroughGoogle(list)
  const trouble = list.some((a) => errorOf(a))
  const state: [string, string] = !list.length ? ["Off", "var(--color-neutral-500)"] : trouble ? ["Trouble reading", "var(--fr-due)"] : ["Reading", "var(--color-accent-300)"]
  // until both are read, no word on it: "Off" flashed over one being read
  const says = !accounts.data || !through ? undefined : list.length || !through.length ? state : throughSays(through)
  return (
    <Card icon="envelope-simple" title="Gmail" status={says} note="Friday suggests assignments, due dates and events from new mail. It never sends, moves, deletes or marks anything read.">
      {list.map((a) => (
        <div key={a} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
          <Icon name="google-logo" size={14} />
          <span style={{ flex: 1, display: "flex", flexDirection: "column" }}>
            <span>{a}</span>
            <Trouble error={errorOf(a)} />
          </span>
          <AskRemove
            className="btn btn-ghost"
            style={{ color: "var(--fr-due)" }}
            says={`Remove ${a}? Friday stops reading its mail and deletes its app password: to read it again you'd make a new one. What it already brought in stays.`}
            onYes={async () => (await connect({ address: a, password: "" })) && accounts.refetch()}
          />
        </div>
      ))}
      {through?.map((a) => (
        <div key={a.email} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
          <Icon name="google-logo" size={14} />
          <span style={{ flex: 1, display: "flex", flexDirection: "column" }}>
            <span>{accountName(a.email)}</span>
            <Trouble error={wantsSignIn(a.mail_error) ? "Google stopped letting Friday read its mail" : a.mail_error} />
          </span>
          <button className="fr-link" onClick={() => onOpen("google")} style={{ fontSize: 12 }}>
            Read through Google’s connection
          </button>
        </div>
      ))}
      <span className="fr-kicker" style={{ textWrap: "pretty" }}>
        {list.length ? "Another Gmail: " : ""}Make an app password at{" "}
        <a className="fr-link" href={APP_PASSWORDS} target="_blank" rel="noreferrer">
          myaccount.google.com/apppasswords
        </a>{" "}
        (name it Friday; it needs 2-Step Verification), then paste its 16 letters here. Your usual password won't work; you can revoke this one there any time.
      </span>
      <GmailAppForm />
      {!ai.ready && !ai.none && (
        // Mail is read by the AI: without one it waits, unread (9 Nov: what a new user lacks that you have)
        <span className="fr-kicker" style={{ color: "var(--fr-warn)", textWrap: "pretty" }}>
          Friday reads mail with an AI, and none is set up yet: until then, mail waits unread.{" "}
          <button className="fr-link" onClick={() => onOpen("ai")}>
            Choose one in the AI box
          </button>
        </span>
      )}
      {list.length > 0 && <MailFilters last={gmailRead} />}
    </Card>
  )
}

/** Why a mailbox can't be read, in words: no internet as that, not the program's error (23 Dec, the audit). */
function Trouble({ error }: { error?: string | null }) {
  if (!error) return null
  return <span className="fr-kicker" style={{ color: offline(error) ? "var(--fr-warn)" : "var(--fr-due)", textWrap: "pretty" }}>{readable(error)}</span>
}

/** The Gmails read through Google's own connection, not by one of these app passwords (23 Dec, the audit: with one, the
 * gallery said Connected and the box Off); undefined until Google's accounts are read. */
function useThroughGoogle(byPassword: string[]) {
  const access = useGoogleAccess()
  const on = usePart<{ enabled: boolean }>("gmail")?.enabled
  return !access ? undefined : on ? (access.accounts ?? []).filter((a) => a.gmail && !byPassword.includes((a.email ?? "").toLowerCase())) : []
}

const throughSays = (through: { mail_error?: string | null }[]): [string, string] =>
  through.some((a) => a.mail_error && !offline(a.mail_error)) ? ["Trouble reading", "var(--fr-due)"] : through.some((a) => a.mail_error) ? ["Offline", "var(--fr-warn)"] : ["Reading", "var(--color-accent-300)"]

/** The AI Friday reads with (28 Oct): which, its key and model, a check, and the day's limit. */
function Ai() {
  const [held, setHeld] = useState<number | null>(null)
  const ai = useAi()
  const llm = useInbox().data?.llm as { calls: number; daily_calls: number; tokens: number } | undefined
  const llmSettings = usePart<{ daily_calls: number }>("llm")
  const owned = (useStatus().data?.config_keys ?? []) as string[]
  const save = useCommand("settings_set", { label: () => "Saved" })
  return (
    <Card icon="sparkle" title="AI" status={ai.none ? ["None", "var(--color-neutral-500)"] : ai.ready ? ["Ready", "var(--color-accent-300)"] : ["Not set up", "var(--fr-warn)"]} note="Reads your syllabi, mail and requests into Friday. Choose which AI.">
      {owned.includes("llm") ? <span className="fr-kicker">Set in friday.toml: change it there.</span> : <AiConnect />}
      {llm && llmSettings && !ai.none && (
        <>
          <span className="fr-kicker" style={{ paddingTop: 6 }}>
            Daily limit
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <HeldRange min={5} max={200} step={5} value={llmSettings.daily_calls} disabled={owned.includes("llm")} onSave={(daily_calls) => save({ key: "llm", value: { daily_calls } })} onHold={setHeld} aria-label="Daily reads" style={{ flex: 1, maxWidth: 300, accentColor: "var(--color-accent)" }} />
            <span className="fr-h tnum" style={{ fontSize: 20 }}>
              {held ?? llmSettings.daily_calls} reads
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10, maxWidth: 420 }}>
            <div style={{ flex: 1, height: 6, borderRadius: 3, background: "color-mix(in srgb, var(--color-text) 8%, transparent)", overflow: "hidden" }}>
              <div style={{ height: "100%", width: `${Math.min(100, (llm.calls / Math.max(1, llm.daily_calls)) * 100)}%`, background: "var(--color-accent)" }} />
            </div>
            <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)", whiteSpace: "nowrap" }}>
              {llm.calls} used today, {Math.round(llm.tokens / 1000)}k tokens
            </span>
          </div>
          <span className="fr-kicker">At the limit, Friday stops reading until tomorrow and tells you.</span>
        </>
      )}
    </Card>
  )
}

function Feeds() {
  const { today } = useShell()
  const sources = (useInbox().data?.sources ?? []).filter((s) => s.kind === "ics" && !s.service) // a service's own links are in its box (C96)
  const [pasting, setPasting] = useState<number | null>(null) // the broken link whose new one is asked for
  const remove = useCommand("source_remove", { label: () => "Removed" })
  return (
    <Card icon="rss" title="Calendar links" note="From Canvas or your school. New dates go to your Inbox.">
      {sources.map((f) => (
        <div key={f.id} className="fr-row" style={{ display: "grid", gridTemplateColumns: "10px minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: "10px 0" }}>
          <span style={{ width: 10, height: 10, borderRadius: 3, background: "var(--color-neutral-400)" }} />
          <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
            <span style={{ fontWeight: 500 }}>{f.name}</span>
            <span style={{ fontSize: 12, color: f.last_error ? (offline(f.last_error) ? "var(--fr-warn)" : "var(--fr-due)") : "var(--color-neutral-500)" }}>{f.last_error ? readable(f.last_error) : (f.last_sync ? `Read ${when(f.last_sync, today)}` : "Not read yet")}</span>
          </span>
          <span style={{ display: "flex", gap: 6 }}>
            {f.last_error && !offline(f.last_error) && pasting !== f.id && (
              <button className="btn btn-secondary" onClick={() => setPasting(f.id)} style={{ fontSize: 12 }}>
                Paste new link
              </button>
            )}
            <button className="btn btn-ghost" onClick={() => remove({ id: f.id, forget: true })} style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
              Remove
            </button>
          </span>
          {pasting === f.id && <NewLink id={f.id} name={f.name} onDone={() => setPasting(null)} />}
        </div>
      ))}
      <div className="fr-row" style={{ paddingTop: 10 }}>
        <AddFeed />
      </div>
    </Card>
  )
}

/** The new link of one that stopped working, asked for in its row (23 Dec, the audit: the browser's own prompt, which the
 * Mac app's window doesn't have, so nothing happened there). */
function NewLink({ id, name, onDone }: { id: number; name: string; onDone: () => void }) {
  const edit = useCommand("source_edit", { label: () => "Saved" })
  const [busy, once] = useOnce()
  const [url, setUrl] = useState("")
  const save = () => once(async () => isFeedLink(url) && (await edit({ id, url: feedUrl(url) })) && onDone())
  return (
    <span style={{ gridColumn: "2 / -1", display: "flex", gap: 6 }}>
      <input
        className="input"
        autoFocus
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") save()
          if (e.key !== "Escape") return
          e.preventDefault() // closes this box, not the popup it's in
          onDone()
        }}
        placeholder="New calendar link"
        aria-label={`New link for ${name}`}
        spellCheck={false}
        style={{ flex: 1, maxWidth: 380, padding: "5px 8px", minHeight: 0 }}
      />
      <button className="btn btn-secondary" disabled={!isFeedLink(url) || busy} onClick={save} style={{ fontSize: 12 }}>
        Save
      </button>
      <button className="btn btn-ghost" onClick={onDone} style={{ fontSize: 12 }}>
        Cancel
      </button>
    </span>
  )
}

/** Whether a box holds a link at all. */
const isFeedLink = (link: string) => /^(https?|webcal):\/\//i.test(link.trim())

/** A calendar link as Friday fetches it: a webcal:// link (Canvas's, Outlook's) is the same address over https. */
export function feedUrl(link: string): string {
  return link.trim().replace(/^webcal:\/\//i, "https://")
}

/** A feed's name from its link: Google's and Outlook's by name, else the site's ("canvas"). */
export function feedName(link: string): string {
  try {
    const host = new URL(feedUrl(link)).hostname.replace(/^www\./, "")
    if (host === "calendar.google.com") return "Google Calendar"
    if (/(^|\.)outlook\.(live|office365|office)\.com$/.test(host)) return "Outlook"
    return host.split(".")[0]
  } catch {
    return "Feed"
  }
}

/** A calendar link added; `trusted`, its events go straight on the calendar (your own calendar's), else they're
 * suggested in the Inbox first (a course feed's). */
export function AddFeed({ trusted = false }: { trusted?: boolean }) {
  const add = useCommand("source_add", { label: (o) => o.result.message ?? "Added" })
  const links = useLinkSources()
  const [busy, once] = useOnce()
  const [url, setUrl] = useState("")
  useUnsaved(url.trim() ? "Add the calendar link first, or clear the box." : null)
  // Return as the button (24 Dec, the audit: it did nothing here, and does in every other box that takes a link)
  const submit = () => once(async () => isFeedLink(url) && (await add({ kind: "ics", name: freeName(feedName(url), links.map((s) => s.name)), url: feedUrl(url), trusted })) && setUrl(""))
  return (
    <div style={{ display: "flex", gap: 6 }}>
      <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} placeholder="Calendar link" aria-label="Calendar link" style={{ flex: 1, maxWidth: 380, padding: "5px 8px", minHeight: 0 }} />
      <button className="btn btn-secondary" disabled={!isFeedLink(url) || busy} onClick={submit} style={{ fontSize: 12 }}>
        Add feed
      </button>
    </div>
  )
}

/** Upload PDF: a syllabus or handout, read into the Inbox. */
export function Upload() {
  const add = useCommand("document_add", { label: (o) => o.result.message ?? "Reading it" })
  const file = useRef<HTMLInputElement>(null)
  const send = async (picked: File) => {
    const isText = picked.type.startsWith("text/") || picked.type === "" || /\.html?$/i.test(picked.name)
    const content = isText ? await picked.text() : toBase64(new Uint8Array(await picked.arrayBuffer()))
    // A web page goes as HTML: Friday reads it as the text a reader sees.
    await add({ name: picked.name, media_type: isText ? (picked.type === "text/html" || /\.html?$/i.test(picked.name) ? "text/html" : "text/plain") : picked.type, content })
  }
  return (
    <>
      <input ref={file} type="file" accept="application/pdf,image/png,image/jpeg,text/plain,text/html,.html,.htm" style={{ display: "none" }} onChange={(e) => {
          const picked = e.target.files?.[0]
          e.target.value = "" // the same file picked again is read again (audit, 12 Nov: nothing happened)
          if (picked) send(picked)
        }} />
      <button className="btn btn-secondary" onClick={() => file.current?.click()} style={{ fontSize: 12 }}>
        <Icon name="upload-simple" />
        Upload PDF or page
      </button>
    </>
  )
}

/** What an upload came to, in a line: being read, couldn't be read and why, or what it found and where that went
 * (some may be what you have already, or what's waiting from a calendar: 29 Oct, a syllabus whose five assignments
 * were all on the Mac's calendar looked as if it had failed). */
export function documentSays(d: Schemas["DocumentOut"]): string {
  if (d.status === "reading") return d.error ? `waits to be read. ${d.error}` : "being read…"
  if (d.status === "failed") return `couldn't be read: ${d.error ?? "unknown error"}`
  if (d.status === "skipped") return "skipped"
  if (!d.found) return "read; nothing to plan in it"
  const parts = [d.waiting && `${d.waiting} waiting in your Inbox`, d.accepted && `${d.accepted} added`, d.aside && `${d.aside} you have already`, d.elsewhere && `${d.elsewhere} in your Inbox from a calendar`].filter(Boolean)
  return `found ${d.found}${parts.length ? ` · ${parts.join(" · ")}` : ""}`
}

/** What you've uploaded: each syllabus read or not, what it found and what's still in the Inbox; one that failed can
 * be read again (a PDF's text is read out for the claude command now, so no API key is needed). `compact` for setup:
 * the lines only, no way off to the Inbox. */
export function Documents({ compact }: { compact?: boolean }) {
  const { today } = useShell()
  const navigate = useNavigate()
  const docs = useQuery({ queryKey: ["documents"], queryFn: () => query("documents"), refetchInterval: (q) => (q.state.data?.some((d) => d.status === "reading" && !d.error) ? 5000 : false) }).data ?? []
  const retry = useCommand("document_retry", { label: (o) => o.result.message ?? "Reading it again" })
  if (!docs.length) return null
  return (
    <div style={{ display: "flex", flexDirection: "column", paddingLeft: compact ? 0 : 50 }}>
      <span className="fr-kicker" style={{ paddingBottom: 4 }}>
        Uploaded ({docs.length})
      </span>
      {docs.map((d) => (
        <div key={d.id} className="fr-row" style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr) auto", gap: 10, alignItems: "center", padding: "7px 0", fontSize: 12 }}>
          <Icon name={d.kind === "pdf" ? "file-pdf" : d.kind === "image" ? "image" : "file-text"} size={15} style={{ color: "var(--color-neutral-400)" }} />
          <span style={{ display: "flex", flexDirection: "column", gap: 1, minWidth: 0 }}>
            <span style={{ fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={d.name}>
              {d.name}
            </span>
            <span style={{ color: d.status === "failed" ? "var(--fr-warn)" : "var(--color-neutral-500)", textWrap: "pretty" }}>
              {when(d.received, today)} · {documentSays(d)}
            </span>
          </span>
          {d.status === "failed" ? (
            <button className="btn btn-secondary" onClick={() => retry({ id: d.id })} style={{ fontSize: 12, padding: "2px 10px" }}>
              Read again
            </button>
          ) : d.waiting && !compact ? (
            <button className="fr-link" onClick={() => navigate("/inbox")} style={{ fontSize: 12 }}>
              Review
            </button>
          ) : (
            <span />
          )}
        </div>
      ))}
    </div>
  )
}

function toBase64(bytes: Uint8Array): string {
  let binary = ""
  for (let i = 0; i < bytes.length; i += 32_768) binary += String.fromCharCode(...bytes.subarray(i, i + 32_768))
  return btoa(binary)
}

/** One tiny call to each model, the way Friday asks, and what came back. */
/** A comma-separated list, saved when you leave the field. */
function ListField(props: { label: string; value: string[]; placeholder?: string; locked: boolean; onSave: (v: string[]) => void }) {
  const shown = props.value.join(", ")
  const [text, setText] = useState(shown)
  useEffect(() => setText(shown), [shown])
  const commit = () => {
    const next = text.split(",").map((w) => w.trim()).filter(Boolean)
    if (next.join(", ") !== shown) props.onSave(next)
  }
  return (
    <label style={{ display: "grid", gridTemplateColumns: "140px minmax(0,1fr)", gap: 10, alignItems: "center", fontSize: 12 }}>
      <span style={{ color: "var(--color-neutral-400)" }}>{props.label}</span>
      <input className="input" value={text} disabled={props.locked} placeholder={props.placeholder} onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} style={{ padding: "5px 8px", minHeight: 0, fontSize: 12 }} />
    </label>
  )
}
