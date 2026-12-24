// Connecting Google from Friday itself, or from Terminal if you'd rather: Connect opens Google's page in your browser
// (the server runs on this Mac) and the button waits, spinning, until you've allowed Friday there. Before the first
// time, it says what the key file from Google Cloud is and takes it. Once an account is connected the same button adds
// another (your school's beside your own, say), and an account's own button signs just that one in again, to allow
// Gmail or when Google asks. Gmail's switch is here too. The Google Calendar and Gmail cards and setup's last step
// share these; the accounts' list is in GoogleAccounts.

import { thisComputer, useOnLinux } from "@/host"
import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useEffect, useRef, useState } from "react"
import { command, errorWords, query, type Schemas } from "@/api/client"
import { Icon, Switch } from "@/components/fr/controls"
import { useSettings, useStatus } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { useGmailAppAccounts } from "./GmailAppForm"
import { useMailAccounts } from "./MailIntegration"

export type GoogleAccess = Schemas["GoogleConnectOut"]
export type GoogleAccount = Schemas["GoogleAccountOut"]
type Need = "calendar" | "gmail"

export const KEY = ["google_connect_status"]

/** How Google comes in (C77, 9 Nov: everyone but your Cloud project's test users who pressed Google's own Connect was
 * told "Access blocked"). Only your own Friday carries Google's client, so only it offers Google's own connection
 * as an everyday option; a download brings Google in through the Mac and Gmail with an app password, and keeps
 * Google's connection for someone with a Google Cloud key of their own, under Advanced. */
export function googleWay(clientFile: boolean): { direct: boolean; setupMore: string; settingsMore: string } {
  return clientFile
    ? { direct: true, setupMore: "More: Gmail, and connecting to Google directly", settingsMore: "More: Gmail, and connecting to Google directly" }
    : { direct: false, setupMore: "", settingsMore: "Advanced: Google with a Google Cloud key of your own" } // Setup lists Gmail itself (C81)
}
const AFTER = ["status", "google_calendars", "inbox", "settings", "mail_log"] // what a sign-in or a removal changes

/** Ask again for what connecting or removing an account changes. */
export const refreshAfterGoogle = (client: QueryClient) => client.invalidateQueries({ predicate: (q) => AFTER.includes(String(q.queryKey[0])) })

/** What Google lets Friday do and how a sign-in is going, asked every second and a half while Google's page is open.
 * `justNow`: a sign-in this page was watching has just finished. */
export function useGoogleAccess(): (GoogleAccess & { justNow: boolean }) | undefined {
  const client = useQueryClient()
  const access = useQuery({ queryKey: KEY, queryFn: () => query("google_connect_status"), refetchInterval: (q) => (q.state.data?.state === "waiting" ? 1500 : false) }).data
  const [justNow, setJustNow] = useState(false)
  const was = useRef(access?.state)
  useEffect(() => {
    if (was.current === "waiting" && access?.state === "connected") {
      setJustNow(true)
      refreshAfterGoogle(client)
    }
    was.current = access?.state
  }, [access?.state, client])
  return access && { ...access, justNow }
}

/** An account as said: its address, or, for the one signed in before Friday kept several, words until the next sync
 * finds its address. */
export const accountName = (email: string | null | undefined) => email || "Your Google account"

/** Whether a sign-in is this button's: the one for its account, or (no account) the one adding an account. */
const isFor = (access: GoogleAccess, account: string | undefined) => (access.account || undefined) === account

/** The button's words: what pressing it does now. */
export function connectLabel(access: GoogleAccess, need: Need, again: boolean, account?: string): string {
  if (access.state === "waiting" && isFor(access, account)) return "Waiting for Google…"
  if (again) return "Connect again"
  if (need === "gmail") return access.calendar ? "Allow Gmail" : "Connect Google"
  return access.calendar ? "Add another Google account" : "Connect Google"
}

/** A reading error that means Google wants you to sign in again (the token expired, was removed, or is short of a
 * permission), rather than Google being down. */
export function wantsSignIn(error: string | null | undefined): boolean {
  return /RefreshError|invalid_grant|insufficient authentication/i.test(error ?? "")
}

/** A reading error from having no internet (a name that can't be looked up, no network), not from the source: the
 * server's `OFFLINE` in commands/fetching.py, kept the same by a test there. */
export function offline(error: string | null | undefined): boolean {
  return /NameResolutionError|nodename nor servname|name resolution|Name or service not known|getaddrinfo failed|Network is unreachable|No route to host|Errno (?:8|51|65|101)\b|couldn't reach .+: check the internet connection|Unable to find the server/i.test(error ?? "") && !wantsSignIn(error)
}

/** A source's reading error as it should read beside it: no internet in words (8 Nov: "TransportError:
 * HTTPSConnectionPool(host='oauth2.googleapis.com' …"), anything else as the source said it. */
export function readable(error: string): string {
  return offline(error) ? "Couldn't reach the internet; reads again once you're online" : error
}

/** A refusal as a sentence: "file: file: that isn't Google's key file" (the field named by the server and again by
 * the client) reads "That isn't Google's key file." */
export function sentence(message: string): string {
  const text = message.replace(/^((file|google|account): )+/, "")
  const said = text.charAt(0).toUpperCase() + text.slice(1)
  return /[.!?]$/.test(said) ? said : `${said}.`
}

export const said = (error: unknown) => sentence(errorWords(error))

const WAITING = "Google's page is open in your browser: choose the account and click Allow (if it says the app isn't verified, click Advanced, then Go to Friday). This updates by itself."

/** Connect (Add another Google account, once one is), or for `account` Allow Gmail or, with `again`, Connect again; and
 * what it says while Google's page is open, if it failed, and once it worked (`done` adds what's next). `why` says
 * what it's for; `small` is the quiet button beside an account, which speaks only while it waits or if it failed. */
export function ConnectGoogle(props: { need?: Need; account?: string; again?: boolean; why?: ReactNode; done?: string; small?: boolean }) {
  const { need = "calendar", again = false, why, done, small = false } = props
  const account = props.account || undefined // the account from before, address unknown, signs in like a new one
  const access = useGoogleAccess()
  const client = useQueryClient()
  const [pressed, setPressed] = useState(false)
  const [started, setStarted] = useState(false) // this button began the latest sign-in
  const [problem, setProblem] = useState<string | null>(null)
  if (!access) return null
  // only where `fridayd` is a command here (24 Dec, the audit: the Mac app doesn't put one, and Terminal said "command
  // not found")
  const terminal = !!access.terminal
  if (!access.client_file)
    return (
      <>
        <KeyFile />
        {terminal && <TerminalWay />}
      </>
    )
  const first = !access.calendar
  const waiting = access.state === "waiting"
  const mine = isFor(access, account)
  const start = async () => {
    setPressed(true)
    setStarted(true)
    setProblem(null)
    try {
      client.setQueryData(KEY, (await command("google_connect", account ? { account } : {})).result)
    } catch (error) {
      setProblem(said(error))
    }
    setPressed(false)
  }
  // Stops a sign-in waiting on Google's page (Google's page, if still open, connects nothing after it).
  const cancel = async () => {
    setProblem(null)
    try {
      client.setQueryData(KEY, (await command("google_connect_cancel", {})).result)
    } catch (error) {
      setProblem(said(error))
    }
  }
  const failed = problem ?? (access.state === "failed" && mine ? access.message : null)
  const cancelled = started && access.state === "idle" ? access.message : null
  const worked = started && access.justNow && access.state === "connected" && !small
  const note = failed ?? cancelled ?? (waiting && mine ? WAITING : worked ? `Connected ${accountName(access.account)}.${done ? ` ${done}` : ""}` : small ? null : (why ?? "Opens Google's page in your browser. Allow Friday there, then come back."))
  const look = first ? "btn btn-primary" : "btn btn-secondary"
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-start" }}>
      <span style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <button className={look} onClick={start} disabled={waiting || pressed} aria-busy={(waiting && mine) || pressed} style={{ fontSize: 12, ...(small ? { padding: "2px 10px" } : {}) }}>
          {(waiting && mine) || pressed ? <span className="fr-spinner" /> : <Icon name={!first && need === "calendar" && !again ? "plus" : "google-logo"} />}
          {pressed && !waiting ? "Opening Google…" : connectLabel(access, need, again, account)}
        </button>
        {waiting && mine && access.url && (
          <a className="fr-link" href={access.url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
            Didn't see it? Open Google's page
          </a>
        )}
        {waiting && (mine || !small) && (
          <button className="btn btn-secondary fr-press" onClick={cancel} style={{ fontSize: 12, ...(small ? { padding: "2px 10px" } : {}) }}>
            Cancel sign-in
          </button>
        )}
      </span>
      {note && <span style={{ fontSize: 12, color: failed ? "var(--fr-due)" : worked ? "var(--color-accent-300)" : "var(--color-neutral-300)", textWrap: "pretty" }}>{note}</span>}
      {!first && ((!again && need === "calendar" && !small) || (waiting && mine)) && <Blocked open={waiting && mine && !again} />}
      {first && !small && terminal && <TerminalWay />}
    </div>
  )
}

// What to do when Google turns another account away ("Access blocked: Friday has not completed the Google
// verification process"): the project you made the key in lets in only the addresses listed as its test users.
const BLOCKED_STEPS: { what: string; how: string; link?: [string, string] }[] = [
  { what: "Open your Friday project's Audience page in Google Cloud", how: "Sign in there with the account you made the key file with: the first one you connected, not the one you're adding. It's the email Google's blocked page gives under “contact the developer”.", link: ["Audience", "https://console.cloud.google.com/auth/audience"] },
  { what: "Put the new account's email on the list", how: "Scroll to Test users, click Add users, type the email address of the account Google just blocked (the one you're trying to connect, like you@gmail.com), and click Save." },
  { what: "Connect again", how: "Back here, click Add another Google account. When Google says it hasn't verified the app, click Continue (or Advanced, then Go to Friday): it's your own." },
]

/** "Access blocked"? The three steps, folded until they're wanted (open while Google's page is up). */
function Blocked({ open }: { open: boolean }) {
  return (
    <details open={open || undefined} style={{ alignSelf: "stretch" }}>
      <summary className="fr-link" style={{ cursor: "pointer", fontSize: 12 }}>
        Google says “Access blocked: Friday has not completed the Google verification process”?
      </summary>
      <div style={{ display: "flex", flexDirection: "column", gap: 8, padding: "8px 0 2px" }}>
        <span style={{ fontSize: 12, color: "var(--color-neutral-400)", textWrap: "pretty" }}>
          Google lets an account into Friday only if its email is on your Friday project's list of test users, a list you keep in Google Cloud. The account you just tried isn't on it yet:
        </span>
        <ol style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 6, fontSize: 12 }}>
          {BLOCKED_STEPS.map((step) => (
            <li key={step.what} style={{ textWrap: "pretty" }}>
              <span style={{ fontWeight: 500 }}>{step.what}.</span> <span style={{ color: "var(--color-neutral-300)" }}>{step.how}</span>{" "}
              {step.link && (
                <a className="fr-link" href={step.link[1]} target="_blank" rel="noreferrer">
                  {step.link[0]} ↗
                </a>
              )}
            </li>
          ))}
        </ol>
        <span style={{ fontSize: 11, color: "var(--color-neutral-500)", textWrap: "pretty" }}>
          A school account can still be refused by the school itself; then it has to be the account the project was made with.
        </span>
      </div>
    </details>
  )
}

export const TERMINAL = "fridayd google-login --client-file ~/Downloads/client_secret.json"

/** The same sign-in from Terminal, for those who'd rather: the command, a copy button, and that this page follows. */
export function TerminalWay() {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(TERMINAL)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false) // no clipboard here: the command is on screen to select
    }
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 6, paddingTop: 10, boxShadow: "inset 0 1px 0 var(--fr-hairline)", alignSelf: "stretch" }}>
      <span className="fr-kicker">Or use Terminal</span>
      <span style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <code style={{ padding: "3px 8px", borderRadius: 4, background: "var(--color-surface)", fontSize: 12, userSelect: "all" }}>{TERMINAL}</code>
        <button className="btn btn-ghost fr-press" onClick={copy} style={{ fontSize: 12, padding: "2px 8px" }}>
          <Icon name={copied ? "check" : "copy"} />
          {copied ? "Copied" : "Copy"}
        </button>
      </span>
      <span style={{ fontSize: 12, color: "var(--color-neutral-400)", textWrap: "pretty" }}>
        Put the name of the key file you downloaded in place of client_secret.json (leave out --client-file once Friday has it). It opens Google's page the same way; when you've allowed Friday, this card shows the account by itself. Run it again to add another account.
      </span>
    </div>
  )
}

// Getting the key file, step by step, each with the Google Cloud page it happens on (about five minutes, once).
const CLOUD = "https://console.cloud.google.com"
const STEPS: { what: string; how: string; link?: [string, string] }[] = [
  { what: "Make a project", how: "Sign in with the Google account whose calendar you want, name the project “Friday” and click Create.", link: ["New project", `${CLOUD}/projectcreate`] },
  { what: "Turn on the Calendar API", how: "Click Enable. (For mail too, turn on the Gmail API the same way.)", link: ["Calendar API", `${CLOUD}/apis/library/calendar-json.googleapis.com`] },
  { what: "Say who may sign in", how: "Click Get started: app name “Friday”, your email, audience External. Then under Audience, add your own Gmail address as a test user.", link: ["Consent screen", `${CLOUD}/apis/credentials/consent`] },
  { what: "Make the key file", how: "Create credentials → OAuth client ID → application type “Desktop app” → Create → Download JSON. It lands in Downloads as client_secret_….json.", link: ["Credentials", `${CLOUD}/apis/credentials`] },
  { what: "Give it to Friday", how: "Click Choose the key file below and pick that file. Then Connect, and on Google's page click Allow. If Google says it hasn't verified the app, that's expected for your own: click Advanced, then Go to Friday." },
]

/** Before the first sign-in: what the key file is, how to get one, and a way to choose it. */
function KeyFile() {
  const linux = useOnLinux()
  const client = useQueryClient()
  const file = useRef<HTMLInputElement>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const send = async (picked: File) => {
    setProblem(null)
    try {
      client.setQueryData(KEY, (await command("google_client_save", { content: await picked.text() })).result)
    } catch (error) {
      setProblem(said(error))
    }
    if (file.current) file.current.value = "" // so the same file can be chosen again
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, alignItems: "flex-start" }}>
      <span style={{ fontSize: 12, color: "var(--color-neutral-300)", textWrap: "pretty" }}>
        Google only lets apps it knows read your calendar. Friday is your own app, so you introduce it to Google once, for free: Google gives you a small <b style={{ fontWeight: 500 }}>key file</b> (client_secret_….json). It's Friday's ID card, not your password, and it stays on {thisComputer(linux)}. About five minutes:
      </span>
      <ol style={{ margin: 0, paddingLeft: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 8, alignSelf: "stretch" }}>
        {STEPS.map((step, n) => (
          <li key={step.what} style={{ display: "grid", gridTemplateColumns: "22px minmax(0,1fr) auto", gap: 10, alignItems: "start" }}>
            <span className="tnum" style={{ width: 20, height: 20, borderRadius: "50%", display: "grid", placeItems: "center", fontSize: 11, background: "color-mix(in srgb, var(--color-accent) 18%, transparent)", color: "var(--color-accent-200)" }}>
              {n + 1}
            </span>
            <span style={{ display: "flex", flexDirection: "column", gap: 1, fontSize: 12 }}>
              <span style={{ fontWeight: 500 }}>{step.what}</span>
              <span style={{ color: "var(--color-neutral-400)", textWrap: "pretty" }}>{step.how}</span>
            </span>
            {step.link ? (
              <a className="btn btn-ghost" href={step.link[1]} target="_blank" rel="noreferrer" style={{ fontSize: 12, padding: "2px 8px", whiteSpace: "nowrap" }}>
                {step.link[0]}
                <Icon name="arrow-square-out" size={12} />
              </a>
            ) : (
              <span />
            )}
          </li>
        ))}
      </ol>
      <input ref={file} type="file" accept=".json,application/json" style={{ display: "none" }} onChange={(e) => e.target.files?.[0] && send(e.target.files[0])} />
      <button className="btn btn-primary" onClick={() => file.current?.click()} style={{ fontSize: 12 }}>
        <Icon name="key" />
        Choose the key file
      </button>
      {problem && <span style={{ fontSize: 12, color: "var(--fr-due)", textWrap: "pretty" }}>{problem}</span>}
    </div>
  )
}

type GmailPart = { enabled: boolean } & Record<string, unknown>

const useGmail = () => (useSettings().data as Record<string, unknown> | undefined)?.gmail as GmailPart | undefined

/** Gmail on or off, said beside the switch; read-only when friday.toml sets it. */
export function GmailSwitch({ text = "Read my Gmail", note }: { text?: string; note?: string }) {
  const gmail = useGmail()
  const owned = (useStatus().data?.config_keys ?? []).includes("gmail")
  const save = useCommand("settings_set", { label: () => (gmail?.enabled ? "Gmail is off" : "Gmail is on") })
  if (!gmail) return null
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
      <span style={{ opacity: owned ? 0.5 : 1, display: "flex" }}>
        <Switch on={gmail.enabled} onToggle={() => !owned && save({ key: "gmail", value: { ...gmail, enabled: !gmail.enabled } })} label={text} />
      </span>
      <span style={{ display: "flex", flexDirection: "column" }}>
        <span>{text}</span>
        {(owned || note) && <span className="fr-kicker">{owned ? "Set in friday.toml." : note}</span>}
      </span>
    </div>
  )
}

/** Whether mail is Google's to allow: an account of its is read already, or no other mailbox is. The mail setting is
 * every mailbox's, so one read by app password, or Outlook, needs nothing of Google, as server/jobs.py google_problem
 * has it (23 Dec, the audit: with iCloud read, an account connected for its calendars "Needs Google's OK"). Undefined
 * until it's known. */
export function useMailAsked(accounts: GoogleAccount[]): boolean | undefined {
  const [gmail, others] = [useGmailAppAccounts().data, useMailAccounts().data]
  if (accounts.some((a) => a.gmail)) return true
  return gmail && others && !gmail.length && !others.length
}

/** With Gmail on: before any account is connected, that connecting asks about mail too; after, each account's mail,
 * with Allow Gmail beside one that hasn't allowed it yet. */
export function GmailConnect({ done }: { done?: string }) {
  const gmail = useGmail()
  const access = useGoogleAccess()
  if (!gmail?.enabled || !access) return null
  if (!access.calendar) return <span className="fr-kicker">Connect Google Calendar first; Google asks about your mail at the same time.</span>
  return <MailAccounts accounts={access.accounts ?? []} done={done} />
}

/** Each account's mail: read, waiting for your OK (Allow Gmail), or turned away by Google (Connect again). */
export function MailAccounts({ accounts, done }: { accounts: GoogleAccount[]; done?: string }) {
  const byPassword = useGmailAppAccounts().data ?? [] // these need nothing from Google
  const asked = useMailAsked(accounts)
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {accounts.map((a) => {
        const expired = a.gmail && wantsSignIn(a.mail_error)
        const already = !a.gmail && byPassword.includes((a.email ?? "").toLowerCase())
        const [text, tone] = already ? ["Its mail is read with an app password", "var(--color-accent-300)"] : !a.gmail ? (asked ? ["Its mail isn't allowed yet", "var(--fr-warn)"] : ["Its mail isn't read", "var(--color-neutral-400)"]) : expired ? ["Google stopped letting Friday read its mail", "var(--fr-warn)"] : a.mail_error ? [readable(a.mail_error), offline(a.mail_error) ? "var(--fr-warn)" : "var(--fr-due)"] : ["Its mail is read", "var(--color-accent-300)"]
        return (
          <div key={a.email} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 12px" }}>
            <span style={{ display: "flex", flexDirection: "column", gap: 1, minWidth: 0, flex: "1 1 200px" }}>
              <span style={{ fontWeight: 500, overflowWrap: "anywhere" }}>{accountName(a.email)}</span>
              <span style={{ fontSize: 12, color: tone, textWrap: "pretty" }}>{text}</span>
            </span>
            {((!a.gmail && !already) || expired) && <ConnectGoogle need="gmail" account={a.email} again={expired} small done={done} />}
          </div>
        )
      })}
    </div>
  )
}
