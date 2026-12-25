// The AI Friday reads with (28 Oct: connect it "during the initial setup or through settings later"): Claude, OpenAI,
// Gemini, Grok, Muse, another service that speaks OpenAI's API, or an open model run on this Mac by Ollama. Shown in
// Settings → Integrations and as a step of the first setup. A key is kept in secrets.toml beside friday.toml and never
// shown again; a model is chosen from the service's own list once its key is in. An open model says what it costs
// first (downloaded here, slow), downloads with its progress shown, and the one it replaces is removed only if Friday
// downloaded it: one you had is never.
//
// 29 Oct, "friday should use the cli whenever it can to not use the API... pasting in the api key seems pointless
// for some things": Claude, OpenAI and Gemini are asked through their command when it's on this Mac (claude, codex,
// agy or gemini), signed in as you, and then no key is asked for. Claude Code reads photos and scans itself; OpenAI's
// and Google's commands can't be handed those, so a key for them is offered, quietly, for that alone.

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { errorWords, query, type Schemas } from "@/api/client"
import { Icon, Menu } from "@/components/fr/controls"
import { Card } from "@/dialogs/SetupParts"
import { useUnsaved } from "@/dialogs/unsaved"
import { useCommand } from "@/hooks/useCommand"
import { useSettings, useStatus } from "@/hooks/queries"
import { useInbox } from "@/inbox/InboxPage"
import { AskRemove } from "./AskRemove"
import { computerWords, thisComputer, useOnLinux } from "@/host"

export type Provider = "none" | "claude" | "openai" | "gemini" | "grok" | "muse" | "compatible" | "local"

export interface AiState {
  provider: Provider
  none: boolean // you chose none (24 Dec): nothing is sent to an AI, and what needs one says where to choose it
  name: string // what the app calls it: "Claude", "GPT", "Gemini", "Grok", "Muse", "AI"
  ready: boolean
  key: boolean
  cli: boolean
  command: string | null // its command ("claude", "codex", "agy", "gemini"), when installed on this Mac
  via: "command" | "key" // asked through the command or the API key: your choice when both could (C95)
  why: string | null
  mail?: string | null // why it reads everything but your mail (Google's agy, 24 Dec), and what to choose
  note: string | null
  base_url: string | null
  model?: string
}

/** The AI as the server describes it, with its name for labels ("Ask Claude", "Ask Gemini"). */
export function useAi(): AiState {
  const llm = useInbox().data?.llm as Partial<AiState> | undefined
  return {
    provider: (llm?.provider as Provider) ?? "none",
    none: llm?.provider === "none",
    name: llm?.name ?? "AI", // until it's known, no AI is named that you may not have chosen
    ready: !!llm?.ready,
    key: !!llm?.key,
    cli: !!llm?.cli,
    command: llm?.command ?? null,
    via: llm?.via === "key" ? "key" : "command",
    why: llm?.why ?? null,
    mail: llm?.mail ?? null,
    note: llm?.note ?? null,
    base_url: llm?.base_url ?? null,
    model: llm?.model,
  }
}

export const CHOICES: { id: Provider; title: string; note: string; keyFrom?: string }[] = [
  { id: "claude", title: "Claude", note: "Anthropic's. Through Claude Code on this Mac (no key needed) or an API key: your choice.", keyFrom: "console.anthropic.com" },
  { id: "openai", title: "OpenAI", note: "GPT. Through the codex command (signed in with ChatGPT) or an API key: your choice.", keyFrom: "platform.openai.com" },
  { id: "gemini", title: "Gemini", note: "Google's. Through Google's agy (your mail aside) or gemini command (signed in with Google) or an API key: your choice.", keyFrom: "aistudio.google.com" },
  { id: "grok", title: "Grok", note: "xAI's, with an API key.", keyFrom: "console.x.ai" },
  { id: "muse", title: "Muse", note: "Meta's, in preview, with an API key from Meta." },
  { id: "compatible", title: "Another service", note: "Anything that speaks OpenAI's API: OpenRouter, Groq, Together, LM Studio…" },
  { id: "local", title: "On this Mac", note: "An open model, downloaded here and run by Ollama: free and private, but slow." },
  { id: "none", title: "None", note: "Friday plans and times as always. Nothing is sent to an AI." },
]

/** Settings → Integrations with the AI's box open. */
export const CHOOSE_AI = "/settings/integrations?open=ai"

/** What needs an AI, with none chosen: why it waits, and the way to choose one (24 Dec, the user's answer: the buttons
 * that need one say where, instead of failing). Nothing while there is one. */
export function NoAi({ children, onChoose }: { children: ReactNode; onChoose?: () => void }) {
  const navigate = useNavigate()
  if (!useAi().none) return null
  return (
    <span className="fr-kicker" style={{ textWrap: "pretty" }}>
      {children}{" "}
      <button type="button" className="fr-link" onClick={onChoose ?? (() => navigate(CHOOSE_AI))}>
        Choose an AI
      </button>
    </span>
  )
}

/** Each service's mark and color, on its card in setup. */
const MARKS: Record<Provider, [string, string]> = {
  claude: ["asterisk", "#e8a07a"],
  openai: ["open-ai-logo", "var(--st-paper)"],
  gemini: ["star-four", "var(--st-class)"],
  grok: ["x-logo", "var(--st-paper)"],
  muse: ["meta-logo", "var(--st-class)"],
  compatible: ["plugs-connected", "var(--st-free)"],
  local: ["laptop", "var(--st-work)"],
  none: ["prohibit", "var(--st-free)"],
}

type Llm = { provider: Provider; model: string; small_model: string; base_url: string | null; daily_calls: number; daily_tokens: number; via?: "command" | "key" }
type Local = Schemas["LocalModelsOut"]

function useRefresh() {
  const client = useQueryClient()
  return () => ["inbox", "settings", "local_models", "ai_models"].forEach((key) => client.invalidateQueries({ queryKey: [key] }))
}

/** Choose the AI, give its key, choose its model, check it. */
export function AiConnect({ compact = false }: { compact?: boolean }) {
  const linux = useOnLinux()
  const ai = useAi()
  const llm = (useSettings().data as { llm?: Llm } | undefined)?.llm
  const demo = !!useStatus().data?.demo
  const save = useCommand("settings_set", { label: () => "Saved" })
  const stop = useCommand("local_model_cancel", { label: (o) => o.result.message ?? "Stopped" })
  const refresh = useRefresh()
  // On this Mac only opens its models: choosing one switches Friday to it once it's here, and until then the AI you had
  // stays (23 Dec, the audit: the click alone saved it, with no model yet, so mail waited unread)
  const [looking, setLooking] = useState(false)
  const picking = looking && !!llm && llm.provider !== "local"
  const local = useLocal(picking || ai.provider === "local")
  // a download that ends with this box open: the server switched to it by itself, so what Friday reads with is asked
  // again (24 Dec, the audit: the box still showed the AI before it, and leaving the new one didn't ask first)
  const download = local.data?.download?.status
  const was = useRef(download)
  useEffect(() => {
    if (was.current === "downloading" && download !== "downloading") refresh()
    was.current = download
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [download])
  const [keys, setKeys] = useState(0) // how many keys were saved or removed here: a check is of the key it was made with
  const onKey = () => setKeys((n) => n + 1)
  const [leaving, setLeaving] = useState<Provider | null>(null) // asked first: Friday's own download goes
  if (!llm) return null
  const shown = picking ? "local" : llm.provider
  const choose = async (provider: Provider) => {
    setLooking(provider === "local")
    // None already, and an open model on its way here: it would become your AI once it came
    if (provider === "none" && download === "downloading") await stop({})
    if (provider === llm.provider || provider === "local") return
    const going = friday(local.data, llm)
    if (going) return setLeaving(provider)
    await save({ key: "llm", value: { provider } })
    refresh()
  }
  const leave = async () => {
    if (leaving) await save({ key: "llm", value: { provider: leaving } })
    setLeaving(null)
    refresh()
  }
  const chosen = CHOICES.find((c) => c.id === llm.provider) ?? CHOICES[0]
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {demo && <span className="fr-kicker">The demo uses a stand-in AI; nothing you choose here is asked.</span>}
      {compact ? (
        // In setup (29 Oct): its cards, each service's mark on it
        <div className="st-cards" role="radiogroup" aria-label="Which AI">
          {CHOICES.map((c, i) => (
            <Card key={c.id} on={c.id === shown} glyph={<Icon name={MARKS[c.id][0]} fill size={22} />} hue={MARKS[c.id][1]} title={computerWords(c.title, linux)} badge={c.id === "muse" ? "preview" : undefined} note={computerWords(c.note, linux)} onPick={() => choose(c.id)} i={i} />
          ))}
        </div>
      ) : (
        <div role="radiogroup" aria-label="Which AI" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))", gap: 8 }}>
          {CHOICES.map((c) => {
            const on = c.id === shown
            return (
              <button
                key={c.id}
                role="radio"
                aria-checked={on}
                className="fr-plain"
                onClick={() => choose(c.id)}
                style={{
                  textAlign: "left",
                  display: "flex",
                  flexDirection: "column",
                  gap: 3,
                  padding: "10px 12px",
                  borderRadius: "var(--radius-md)",
                  background: on ? "color-mix(in srgb, var(--color-accent) 14%, var(--color-surface))" : "var(--color-surface)",
                  boxShadow: on ? "inset 0 0 0 1.5px var(--color-accent)" : "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 8%, transparent)",
                }}
              >
                <span style={{ fontWeight: 500, display: "flex", gap: 6, alignItems: "center" }}>
                  {computerWords(c.title, linux)}
                  {c.id === "muse" && <span className="fr-kicker">preview</span>}
                </span>
                <span className="fr-kicker" style={{ textWrap: "pretty", lineHeight: 1.35 }}>
                  {computerWords(c.note, linux)}
                </span>
              </button>
            )
          })}
        </div>
      )}
      {leaving && (
        <Confirm
          text={`Friday will remove ${llm.model}, which it downloaded to ${thisComputer(linux)}, and ${leaving === "none" ? "ask no AI" : `read with ${computerWords(CHOICES.find((c) => c.id === leaving)?.title ?? "", linux)}`}. Models you had before are kept. Downloading it again later takes a while.`}
          yes="Switch and remove it"
          onYes={leave}
          onNo={() => setLeaving(null)}
        />
      )}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {shown === "claude" && <ClaudeSetup ai={ai} onKey={onKey} />}
        {["openai", "gemini", "grok", "muse"].includes(shown) && <ServiceSetup key={shown} llm={llm} ai={ai} keyFrom={chosen.keyFrom} onKey={onKey} />}
        {shown === "compatible" && <OtherSetup llm={llm} ai={ai} onKey={onKey} />}
        {shown === "local" && <LocalSetup llm={llm} local={local.data} />}
        {shown === "none" && <span className="fr-kicker">Mail, documents, Slack and Ask wait until you choose one.</span>}
        {/* while you look at the models, that the AI you have still reads; what it lacks is said under it, not here */}
        {shown !== "none" && !ai.none && !(shown === "local" && local.data?.download?.status === "downloading") && !(picking && !ai.ready) && <Status ai={ai} />}
        {/* a check is of one AI, model and key: another of any, the last one's "works" goes (23 Dec, and its key 24 Dec,
            the audit: "That key was refused" stood under the new one) */}
        {ai.ready && !picking && shown !== "none" && <AiCheck key={[llm.provider, llm.model, llm.small_model, llm.base_url, ai.via, keys].join(" ")} />}
      </div>
    </div>
  )
}

/** Whether the local model in use is one Friday downloaded (so it would be removed on leaving it). */
function friday(local: Local | undefined, llm: Llm): Schemas["LocalModel"] | undefined {
  if (llm.provider !== "local" || !local) return undefined
  return [...local.catalog, ...local.others].find((m) => m.friday && full(m.name) === full(llm.model))
}

const full = (name: string) => {
  const n = name.trim().toLowerCase()
  return n.split("/").pop()?.includes(":") ? n : `${n}:latest`
}

function Status({ ai }: { ai: AiState }) {
  const here = (why?: string | null) => why?.replace(/,? (in|to) Settings → Integrations → AI\.?$/, "") // you're there
  const all = ai.ready && !ai.mail
  return (
    <span style={{ display: "flex", gap: 6, alignItems: "baseline", fontSize: 12, color: all ? "var(--color-accent-300)" : "var(--fr-warn)" }}>
      <Icon name={all ? "check-circle" : "warning-circle"} size={13} style={{ flex: "none", position: "relative", top: 2 }} />
      {ai.ready ? `Friday reads with ${ai.name === "AI" ? "it" : ai.name}.${ai.mail ? ` ${here(ai.mail)}.` : ""}` : here(ai.why)}
    </span>
  )
}

export function ClaudeSetup({ ai, onKey }: { ai: AiState; onKey?: () => void }) {
  const linux = useOnLinux()
  if (ai.cli && ai.via === "command")
    return (
      <>
        <Via ai={ai} />
        <span style={{ fontSize: 13 }}>Uses Claude Code on {thisComputer(linux)}, signed in as you: no key needed, photos and scanned PDFs included.</span>
        <KeyField provider="claude" label="Anthropic API key" has={ai.key} onKey={onKey} optional from="console.anthropic.com" note="A backup, used only if Claude Code fails." />
      </>
    )
  return (
    <>
      {ai.cli ? <Via ai={ai} /> : <span style={{ fontSize: 13 }}>Claude Code isn’t installed here: install it (then no key is needed), or add an Anthropic API key.</span>}
      <KeyField provider="claude" label="Anthropic API key" has={ai.key} onKey={onKey} from="console.anthropic.com" />
    </>
  )
}

/** What the command is called in the choice. */
const COMMAND_NAME: Record<string, string> = { claude: "Claude Code on this Mac", codex: "The codex command", agy: "Google’s agy command", gemini: "The gemini command" }

/** Ask through the command or through an API key, when both could (C95, 10 Nov: "the user should have the choice between
 * cli commands or api key for ai's that have both"). With the key chosen, only the key is used. */
function Via({ ai }: { ai: AiState }) {
  const linux = useOnLinux()
  const save = useCommand("settings_set", { label: () => "Saved" })
  const refresh = useRefresh()
  const pick = async (via: "command" | "key") => {
    if (via === ai.via) return
    await save({ key: "llm", value: { via } })
    refresh()
  }
  const options: ["command" | "key", string][] = [["command", computerWords(COMMAND_NAME[ai.command ?? ""] ?? `The ${ai.command} command`, linux)], ["key", "An API key"]]
  return (
    <div role="radiogroup" aria-label={`Ask ${ai.name} through`} style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", fontSize: 13 }}>
      <span>Ask {ai.name === "AI" ? "it" : ai.name} through</span>
      {options.map(([id, label]) => (
        <button
          key={id}
          role="radio"
          aria-checked={ai.via === id}
          className="fr-plain"
          onClick={() => pick(id)}
          style={{
            padding: "3px 10px",
            borderRadius: "var(--radius-md)",
            background: ai.via === id ? "color-mix(in srgb, var(--color-accent) 14%, var(--color-surface))" : "var(--color-surface)",
            boxShadow: ai.via === id ? "inset 0 0 0 1.5px var(--color-accent)" : "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 8%, transparent)",
          }}
        >
          {label}
        </button>
      ))}
    </div>
  )
}

/** What each command is signed in with, said plainly. */
const SIGNED_IN: Record<string, string> = { codex: "signed in with ChatGPT", agy: "signed in with your Google account", gemini: "signed in with your Google account" }
const TO_INSTALL: Partial<Record<Provider, string>> = {
  openai: "Or install OpenAI’s codex command and sign in with ChatGPT: then no key is needed.",
  gemini: "Or install Google’s agy command and sign in with your Google account: then only your mail needs a key.",
}

function ServiceSetup({ llm, ai, keyFrom, onKey }: { llm: Llm; ai: AiState; keyFrom?: string; onKey: () => void }) {
  const linux = useOnLinux()
  const [moved, setMoved] = useState(!!llm.base_url)
  const label = `${CHOICES.find((c) => c.id === llm.provider)?.title} API key`
  // Its command on this Mac, as you chose: no key, and no model to choose (the command picks its own). Photos and scanned
  // PDFs are what it can't be handed, so the key for those alone is offered, in plain sight (C95).
  if (ai.command && ai.via === "command")
    return (
      <>
        <Via ai={ai} />
        <span style={{ fontSize: 13 }}>
          Uses the {ai.command} command on {thisComputer(linux)}{SIGNED_IN[ai.command] ? `, ${SIGNED_IN[ai.command]}` : ""}: no key needed{ai.command === "agy" ? ", except for your mail" : ""}.
        </span>
        <KeyField provider={llm.provider} label={label} has={ai.key} onKey={onKey} optional from={keyFrom} note="For photos and scanned PDFs (a syllabus scan), which the command can’t be handed." />
      </>
    )
  return (
    <>
      {ai.command && <Via ai={ai} />}
      {ai.note && <span className="fr-kicker">{ai.note}.</span>}
      <KeyField provider={llm.provider} label={label} has={ai.key} onKey={onKey} from={keyFrom} />
      {!ai.command && TO_INSTALL[llm.provider] && <span className="fr-kicker">{TO_INSTALL[llm.provider]}</span>}
      {ai.key && <ModelPicker llm={llm} />}
      {llm.provider === "muse" &&
        (moved ? <AddressField llm={llm} label="Meta's API address, if it moved" /> : (
          <button className="fr-link" onClick={() => setMoved(true)} style={{ alignSelf: "flex-start", fontSize: 12 }}>
            Use another address
          </button>
        ))}
    </>
  )
}

function OtherSetup({ llm, ai, onKey }: { llm: Llm; ai: AiState; onKey: () => void }) {
  return (
    <>
      <AddressField llm={llm} label="Its address" />
      <span className="fr-kicker">
        For example https://openrouter.ai/api/v1, https://api.groq.com/openai/v1, or http://localhost:1234/v1 for LM Studio.
      </span>
      <KeyField provider="compatible" label="Its API key" has={ai.key} onKey={onKey} optional note="Leave it empty if the service needs none." />
      {llm.base_url && <ModelPicker llm={llm} free />}
    </>
  )
}

function KeyField(props: { provider: Provider; label: string; has: boolean; onKey?: () => void; optional?: boolean; from?: string; note?: string }) {
  const [key, setKey] = useState("")
  // Replace pressed; with none saved the box is there anyway (24 Dec, the audit: it opened as it was drawn, before the
  // server had said a key was saved, and asked for that one again)
  const [editing, setEditing] = useState(false)
  useUnsaved(key.trim() ? "Save the key first, or clear the box." : null)
  const saveKey = useCommand("ai_key_set", { label: (o) => o.result.message })
  const refresh = useRefresh()
  const submit = async () => {
    if (!key.trim()) return
    if (await saveKey({ provider: props.provider as Schemas["AiKeyInput"]["provider"], key })) {
      setKey("")
      setEditing(false)
      props.onKey?.()
      refresh()
    }
  }
  const forget = async () => {
    const out = await saveKey({ provider: props.provider as Schemas["AiKeyInput"]["provider"], key: "" })
    if (out) {
      props.onKey?.()
      refresh()
    }
    return out
  }
  const cancel = () => {
    setKey("")
    setEditing(false)
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span className="fr-kicker">
        {props.label}
        {props.optional ? " (optional)" : ""}
        {props.from ? ` · from ${props.from}` : ""}
      </span>
      {props.has && !editing ? (
        <span style={{ display: "flex", flexWrap: "wrap", gap: "6px 10px", alignItems: "center", fontSize: 13 }}>
          <Icon name="key" size={14} />
          A key is saved (kept in secrets.toml, never shown again).
          <button className="fr-link" onClick={() => setEditing(true)} style={{ fontSize: 12 }}>
            Replace
          </button>
          <AskRemove
            className="fr-link"
            style={{ color: "var(--fr-due)" }}
            says={computerWords("Remove this key? It's deleted from this Mac, and Friday can't bring it back: to use it again you'd paste it, or make a new one.")}
            onYes={forget}
          />
        </span>
      ) : (
        <span style={{ display: "flex", gap: 8, alignItems: "center", maxWidth: 520 }}>
          <input
            id={`ai-key-${props.provider}`}
            className="input"
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={key}
            onChange={(e) => setKey(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit()}
            placeholder="Paste the key"
            aria-label={props.label}
            style={{ flex: 1, minWidth: 0, padding: "5px 8px", minHeight: 0, fontSize: 13 }}
          />
          <button className="btn btn-primary" onClick={submit} disabled={!key.trim()} style={{ fontSize: 12 }}>
            Save key
          </button>
          {props.has && (
            <button className="fr-link" onClick={cancel} style={{ fontSize: 12 }}>
              Cancel
            </button>
          )}
        </span>
      )}
      {props.note && <span className="fr-kicker">{props.note}</span>}
    </div>
  )
}

function AddressField({ llm, label }: { llm: Llm; label: string }) {
  const [text, setText] = useState(llm.base_url ?? "")
  // the address saved, as Undo or another window changes it: shown, unless you're typing one (audit, 12 Nov: the box
  // kept the old one, and leaving it saved that again)
  const typing = useRef(false)
  useEffect(() => {
    if (!typing.current) setText(llm.base_url ?? "")
  }, [llm.base_url])
  const save = useCommand("settings_set", { label: () => "Address saved" })
  const refresh = useRefresh()
  const submit = async () => {
    if (text.trim() === (llm.base_url ?? "")) return
    if (await save({ key: "llm", value: { base_url: text.trim() || null } })) refresh()
  }
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span className="fr-kicker">{label}</span>
      <input id="ai-address" className="input" value={text} onFocus={() => (typing.current = true)} onChange={(e) => setText(e.target.value)} onBlur={() => ((typing.current = false), submit())} onKeyDown={(e) => e.key === "Enter" && submit()} placeholder="https://…/v1" spellCheck={false} style={{ maxWidth: 520, padding: "5px 8px", minHeight: 0, fontSize: 13 }} />
    </label>
  )
}

/** The service's own models to choose from (names change too often to guess), or a name typed in. */
function ModelPicker({ llm, free = false }: { llm: Llm; free?: boolean }) {
  const listed = useQuery({
    queryKey: ["ai_models", llm.provider, llm.base_url],
    queryFn: () => query("ai_models", { provider: llm.provider as Exclude<Provider, "none">, base_url: llm.base_url }),
    staleTime: 60_000,
  })
  const [typed, setTyped] = useState("")
  const save = useCommand("settings_set", { label: () => "Model saved" })
  const refresh = useRefresh()
  const pick = async (model: string) => {
    if (model && (await save({ key: "llm", value: { model, small_model: model } }))) refresh()
  }
  const models = listed.data?.models ?? []
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span className="fr-kicker">Model{llm.model ? `: ${llm.model}` : " (choose one)"}</span>
      {listed.isLoading && <span className="fr-kicker">Asking the service for its models…</span>}
      {listed.data?.error && <span style={{ fontSize: 12, color: "var(--fr-due)" }}>Couldn't list its models: {listed.data.error}</span>}
      {models.length > 0 && (
        <span style={{ alignSelf: "flex-start", maxWidth: "100%" }}>
          <Menu
            label="Model"
            value={models.includes(llm.model) ? llm.model : ""}
            onPick={pick}
            options={[...(models.includes(llm.model) ? [] : [{ value: "", label: "Choose a model…" }]), ...models.map((m) => ({ value: m, label: m }))]}
          />
        </span>
      )}
      {(free || models.length === 0) && (
        <span style={{ display: "flex", gap: 8, maxWidth: 520 }}>
          <input id="ai-model-name" className="input" value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => e.key === "Enter" && pick(typed.trim())} placeholder="Or type its name" spellCheck={false} style={{ flex: 1, minWidth: 0, padding: "5px 8px", minHeight: 0, fontSize: 13 }} />
          <button className="btn btn-secondary" onClick={() => pick(typed.trim())} disabled={!typed.trim()} style={{ fontSize: 12 }}>
            Use
          </button>
        </span>
      )}
    </div>
  )
}

/** The open models on this Mac and the download, read often while it's going, whether or not this page asked (`on`):
 * a first model comes while Friday still reads with the AI you had. */
export function useLocal(on: boolean) {
  const going = (data: Schemas["LocalModelsOut"] | undefined) => data?.download?.status === "downloading"
  const [fast, setFast] = useState(false)
  const out = useQuery({
    queryKey: ["local_models"],
    queryFn: async () => {
      const found = await query("local_models")
      setFast(found.download?.status === "downloading" || !found.running)
      return found
    },
    enabled: (q) => on || going(q.state.data),
    refetchInterval: (q) => (on || going(q.state.data) ? (fast ? 1000 : 10_000) : false),
  })
  return out
}

/** Open models on this Mac: what each costs, which are here, the download, and the switch. */
function LocalSetup({ llm, local }: { llm: Llm; local: Local | undefined }) {
  const use = useCommand("local_model_use", { label: (o) => o.result.message })
  const stop = useCommand("local_model_cancel", { label: (o) => o.result.message })
  const refresh = useRefresh()
  const [typed, setTyped] = useState("")
  const [asking, setAsking] = useState<string | null>(null) // the model to change to, while Friday's own is asked about
  if (!local) return <span className="fr-kicker">Looking for Ollama…</span>
  const going = friday(local, llm)
  const choose = async (name: string) => {
    if (going && full(going.name) !== full(name) && asking !== name) return setAsking(name)
    setAsking(null)
    await use({ name })
    refresh()
  }
  const download = local.download
  const share = download && download.total ? Math.round((100 * download.completed) / download.total) : 0
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div role="note" style={{ display: "flex", gap: 10, padding: "10px 12px", borderRadius: "var(--radius-md)", background: "color-mix(in srgb, var(--fr-warn) 10%, var(--color-surface))", fontSize: 13, textWrap: "pretty" }}>
        <Icon name="hard-drives" size={16} style={{ flex: "none", position: "relative", top: 2 }} />
        <span>{local.warning}</span>
      </div>
      {!local.running ? (
        <span style={{ fontSize: 13, textWrap: "pretty" }}>
          Ollama runs the models. It isn't running here: install it from <b>ollama.com</b> (free), open it, and Friday finds it within a few seconds.
        </span>
      ) : (
        <>
          <span className="fr-kicker">Choose the model to run. You can change it any time; one Friday downloaded is removed when you do, and one you had is kept.</span>
          <div style={{ display: "flex", flexDirection: "column" }}>
            {[...local.catalog, ...local.others].map((m) => (
              <ModelRow key={m.name} m={m} active={!!local.active && full(local.active) === full(m.name)} busy={download?.status === "downloading"} onUse={() => choose(m.name)} />
            ))}
          </div>
          <span style={{ display: "flex", gap: 8, maxWidth: 520 }}>
            <input id="local-model-name" className="input" value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => e.key === "Enter" && typed.trim() && choose(typed.trim())} placeholder="Another model Ollama has, e.g. llama3.1:8b" spellCheck={false} style={{ flex: 1, minWidth: 0, padding: "5px 8px", minHeight: 0, fontSize: 13 }} />
            <button className="btn btn-secondary" onClick={() => choose(typed.trim())} disabled={!typed.trim() || download?.status === "downloading"} style={{ fontSize: 12 }}>
              Use
            </button>
          </span>
        </>
      )}
      {asking && going && (
        <Confirm
          text={`When ${asking} is ready, Friday will remove ${going.name}${going.size_gb ? ` (${going.size_gb} GB)` : ""}, which it downloaded. Models you had before are kept.`}
          yes="Change and remove it"
          onYes={() => choose(asking)}
          onNo={() => setAsking(null)}
        />
      )}
      {download && download.status !== "done" && (
        <div aria-live="polite" style={{ display: "flex", flexDirection: "column", gap: 6, maxWidth: 520 }}>
          {download.status === "downloading" && (
            <>
              <span style={{ fontSize: 13 }}>
                Downloading <b>{download.name}</b>
                {download.total ? ` · ${share}% of ${(download.total / 1e9).toFixed(1)} GB` : ""}. Friday switches to it when it's done; until then the AI you had stays.
              </span>
              <div style={{ height: 6, borderRadius: 3, background: "color-mix(in srgb, var(--color-text) 8%, transparent)", overflow: "hidden" }}>
                <div style={{ height: "100%", width: `${share}%`, background: "var(--color-accent)", transition: "width 0.4s" }} />
              </div>
              <button className="btn btn-ghost" onClick={async () => (await stop({}), refresh())} style={{ alignSelf: "flex-start", fontSize: 12 }}>
                Stop the download
              </button>
            </>
          )}
          {download.status === "failed" && <span style={{ fontSize: 13, color: "var(--fr-due)" }}>Downloading {download.name} failed: {download.error}. The AI you had stays.</span>}
          {download.status === "cancelled" && <span className="fr-kicker">The download of {download.name} was stopped. The AI you had stays.</span>}
        </div>
      )}
    </div>
  )
}

function ModelRow({ m, active, busy, onUse }: { m: Schemas["LocalModel"]; active: boolean; busy: boolean; onUse: () => void }) {
  const linux = useOnLinux()
  const size = m.size_gb ? `${m.here ? "" : "about "}${m.size_gb} GB` : ""
  return (
    <div className="fr-row" style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) auto", gap: 12, alignItems: "center", padding: "8px 0" }}>
      <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
        <span style={{ display: "flex", gap: 8, alignItems: "baseline", flexWrap: "wrap" }}>
          <span style={{ fontWeight: 500 }}>{m.label}</span>
          <span className="fr-kicker mono">{m.name}</span>
          {size && <span className="fr-kicker">{size}</span>}
          {m.here && <span className="fr-kicker" style={{ color: "var(--color-accent-300)" }}>{computerWords(m.friday ? "on this Mac, downloaded by Friday" : "on this Mac, yours: never removed", linux)}</span>}
        </span>
        {m.note && <span className="fr-kicker">{m.note}</span>}
      </span>
      {active ? (
        <span style={{ fontSize: 12, color: "var(--color-accent-300)", display: "flex", gap: 4, alignItems: "center" }}>
          <Icon name="check" size={12} />
          In use
        </span>
      ) : (
        <button className="btn btn-secondary" onClick={onUse} disabled={busy} style={{ fontSize: 12 }}>
          {m.here ? "Use" : `Download${m.size_gb ? ` · ${m.size_gb} GB` : ""}`}
        </button>
      )}
    </div>
  )
}

function Confirm({ text, yes, onYes, onNo }: { text: string; yes: string; onYes: () => void; onNo: () => void }) {
  return (
    <div role="alertdialog" aria-label="Before you change" style={{ display: "flex", flexDirection: "column", gap: 8, padding: "10px 12px", borderRadius: "var(--radius-md)", background: "var(--color-surface)", boxShadow: "inset 0 0 0 1px color-mix(in srgb, var(--fr-warn) 50%, transparent)" }}>
      <span style={{ fontSize: 13, textWrap: "pretty" }}>{text}</span>
      <span style={{ display: "flex", gap: 8 }}>
        <button className="btn btn-primary" onClick={onYes} style={{ fontSize: 12 }}>
          {yes}
        </button>
        <button className="btn btn-ghost" onClick={onNo} style={{ fontSize: 12 }}>
          Cancel
        </button>
      </span>
    </div>
  )
}

/** One tiny question to each model Friday uses, the way Friday asks: a refused key or a retired model shows here. */
export function AiCheck() {
  const [checks, setChecks] = useState<Schemas["ModelCheck"][] | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async () => {
    setBusy(true)
    setChecks(await query("ai_check").catch((e) => [{ model: "", job: "", ok: false, said: errorWords(e) }]))
    setBusy(false)
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {checks?.map((c) => (
        <span key={c.model + c.job} style={{ display: "flex", gap: 8, fontSize: 12, alignItems: "baseline" }}>
          <Icon name={c.ok ? "check-circle" : "x-circle"} size={14} style={{ color: c.ok ? "var(--color-accent-300)" : "var(--fr-now)", flex: "none" }} />
          <span>
            <b style={{ fontWeight: 500 }}>{c.model}</b> <span className="fr-kicker">({c.job.toLowerCase()})</span>: {c.ok ? "works" : c.said}
          </span>
        </span>
      ))}
      <button className="btn btn-secondary" onClick={run} disabled={busy} style={{ alignSelf: "flex-start", fontSize: 12 }}>
        <Icon name="plugs-connected" />
        {busy ? "Asking…" : "Check it works"}
      </button>
    </div>
  )
}
