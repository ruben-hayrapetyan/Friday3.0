// @vitest-environment happy-dom
// The AI box says what Friday reads with now (24 Dec, the audit): a download that finishes with the box open switches it,
// a key saved before is known when its service is chosen again, and a check's answer goes with the key it was of.
import { cleanup, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { AiConnect } from "./AiConnect"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const ok = (message = "Saved") => ({ result: { message }, command_id: 1, generation: 0 })
const LLM = { provider: "claude", model: "", small_model: "", base_url: null, daily_calls: 50, daily_tokens: 0, via: "key" }

/** Friday's server, with the AI it reads with (`llm`), the keys it has, and the local models. */
function server(first: Partial<typeof LLM>, keys: string[]) {
  const s = {
    llm: { ...LLM, ...first } as typeof LLM,
    keys: new Set(keys),
    download: null as null | Record<string, unknown>,
    slow: null as null | Promise<unknown>, // the Inbox's answer, held
    check: "works" as string,
  }
  const NAMES: Record<string, string> = { claude: "Claude", openai: "GPT", local: "AI" }
  const answers = {
    settings: () => ({ llm: s.llm }),
    status: { demo: false, config_keys: [] },
    inbox: async () => {
      const llm = { provider: s.llm.provider, name: NAMES[s.llm.provider], ready: s.llm.provider === "local" || s.keys.has(s.llm.provider), key: s.keys.has(s.llm.provider), cli: false, command: null, via: "key", why: "Needs a key" }
      await s.slow
      return { suggestions: [], sources: [], llm }
    },
    areas: [],
    local_models: () => ({ running: true, warning: "Slow", catalog: [{ name: "gemma3:4b", label: "Gemma", size_gb: 3.3, note: "", here: s.llm.provider === "local", friday: s.llm.provider === "local" }], others: [], download: s.download, active: s.llm.provider === "local" ? s.llm.model : null }),
    ai_models: { models: [], error: null },
    ai_check: () => [{ model: "m", job: "Reading", ok: s.check === "works", said: s.check }],
    ai_key_set: ({ body }: { body: Record<string, unknown> }) => (body.key ? s.keys.add(String(body.provider)) : s.keys.delete(String(body.provider)), ok("Key saved")),
    settings_set: ({ body }: { body: Record<string, unknown> }) => ((s.llm = { ...s.llm, ...(body.value as object) }), ok()),
  }
  const page = onePage("2026-11-12", <AiConnect />, answers)
  const sent = (name: string) => page.asked.filter((a) => a.name === name).map((a) => a.body)
  return { s, sent, ...page, user: userEvent.setup() }
}
const card = (name: RegExp) => screen.getByRole("radio", { name })

describe("a local model that finishes downloading while the box is open", () => {
  for (const outcome of ["done", "failed"] as const) {
    it(`${outcome}: the box asks again what Friday reads with`, async () => {
      const { s, sent, user } = server({}, ["claude"])
      s.download = { name: "gemma3:4b", status: "downloading", completed: 1, total: 10, said: "", error: null }
      await user.click(await screen.findByRole("radio", { name: /^On this Mac/ }))
      await screen.findByText(/^Downloading/, { selector: "span" })
      if (outcome === "done") s.llm = { ...s.llm, provider: "local", model: "gemma3:4b", small_model: "gemma3:4b" } // the download's own thread
      s.download = { ...s.download, status: outcome, error: outcome === "failed" ? "no space" : null }
      if (outcome === "failed") {
        await screen.findByText(/no space/, {}, { timeout: 4000 })
        await user.click(card(/^Claude/))
        expect(sent("settings_set")).toEqual([]) // it's Claude still: nothing to change
        return
      }
      await screen.findByText("Friday reads with it.", {}, { timeout: 4000 })
      // and leaving it asks first, as the server then removes what it downloaded
      await user.click(card(/^OpenAI/))
      expect(await screen.findByRole("alertdialog")).toBeTruthy()
      expect(screen.getByRole("alertdialog").textContent).toContain("Friday will remove gemma3:4b")
      expect(sent("settings_set")).toEqual([])
    })
  }
})

describe("a service whose key is saved", () => {
  it("says so when it's chosen again, once the server has said, not an empty box", async () => {
    const { s, user } = server({}, ["openai"]) // Claude with no key; OpenAI's saved long ago
    await screen.findByRole("radio", { name: /^OpenAI/ })
    let go!: (x: unknown) => void
    s.slow = new Promise((r) => (go = r))
    await user.click(card(/^OpenAI/))
    await screen.findByText(/OpenAI API key/) // drawn at once, before the server says there's a key
    go(null)
    s.slow = null
    expect(await screen.findByText(/A key is saved/)).toBeTruthy()
    expect(screen.getByRole("button", { name: "Replace" })).toBeTruthy()
    expect(screen.queryByPlaceholderText("Paste the key")).toBeNull()
  })

  it("asks for one where there's none, and after one is removed", async () => {
    const { user } = server({ provider: "openai" }, ["openai"])
    await user.click(await screen.findByRole("button", { name: "Remove" }))
    await user.click(within((await screen.findByText(/^Remove this key\?/)).parentElement as HTMLElement).getAllByRole("button")[0])
    expect(await screen.findByPlaceholderText("Paste the key")).toBeTruthy()
  })
})

it("a check's answer goes once the key is another", async () => {
  const { s, user } = server({ provider: "openai", model: "gpt" }, ["openai"])
  s.check = "That key was refused"
  await user.click(await screen.findByRole("button", { name: /^Check/ }))
  await screen.findByText(/That key was refused/)
  await user.click(screen.getByRole("button", { name: "Replace" }))
  await user.type(screen.getByPlaceholderText("Paste the key"), "sk-new{Enter}")
  await screen.findByText(/A key is saved/)
  expect(screen.queryByText(/That key was refused/)).toBeNull()
})

// 24 Dec, the user's answer: Google's agy has what it's asked on its command line, where other programs see it, so it's
// never given mail. The card says so where it says what Friday reads with, and what to choose.
describe("Gemini through Google's agy command", () => {
  const why = "Google's agy command isn't given your mail, because other programs on this computer could see its text: ask Gemini through “An API key”, or choose another AI, in Settings → Integrations → AI"
  const gemini = (over: Record<string, unknown>) =>
    onePage("2026-12-24", <AiConnect />, {
      settings: { llm: { ...LLM, provider: "gemini", via: "command" } },
      status: { demo: false, config_keys: [] },
      inbox: { suggestions: [], sources: [], llm: { provider: "gemini", name: "Gemini", ready: true, key: false, cli: true, command: "agy", via: "command", why: null, mail: why, ...over } },
      areas: [],
    })

  it("says your mail isn't read with it, why, and what to choose there", async () => {
    gemini({})
    const said = await screen.findByText(/^Friday reads with Gemini\./)
    expect(said.textContent).toBe("Friday reads with Gemini. Google's agy command isn't given your mail, because other programs on this computer could see its text: ask Gemini through “An API key”, or choose another AI.")
    expect(screen.getByRole("radio", { name: "An API key" })).toBeTruthy() // what it says to choose, by the name it has
    expect(screen.getByText(/^Uses the agy command/).textContent).toContain("no key needed, except for your mail")
  })
  it("says only what it reads with once the key behind it reads the mail", async () => {
    gemini({ key: true, mail: null })
    expect((await screen.findByText(/^Friday reads with Gemini\./)).textContent).toBe("Friday reads with Gemini.")
  })
  it("the older gemini command reads everything: nothing of mail is said", async () => {
    gemini({ command: "gemini", mail: null })
    expect((await screen.findByText(/^Uses the gemini command/)).textContent).toMatch(/no key needed\.$/)
  })
  it("with neither, agy is offered for everything but mail", async () => {
    gemini({ command: null, cli: false, ready: false, mail: null, why: "No Gemini API key" })
    expect(await screen.findByText(/install Google’s agy command.*then only your mail needs a key/)).toBeTruthy()
  })
})
