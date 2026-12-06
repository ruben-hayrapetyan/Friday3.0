// A sample is started the same on any machine (scripts/sample-env.mjs). 6 Dec: on a Linux server with no Claude Code the
// sample's AI box wasn't "Ready" and 14 tests failed: the sample had looked for the machine's own `claude`.
import { accessSync, constants, readFileSync } from "node:fs"
import path from "node:path"
import { describe, expect, it } from "vitest"
import { CLAUDE, sampleEnv } from "../../scripts/sample-env.mjs"

describe("a sample's environment", () => {
  it("names a stand-in claude that can be run, whatever this machine has or says", () => {
    for (const from of [{}, { FRIDAY_CLAUDE: "none" }, { FRIDAY_CLAUDE: "/somewhere/else/claude" }, { PATH: "" }]) {
      const env = sampleEnv(from)
      expect(env.FRIDAY_CLAUDE).toBe(CLAUDE)
    }
    expect(path.basename(CLAUDE)).toBe("claude") // the AI box names the command it found
    expect(() => accessSync(CLAUDE, constants.X_OK)).not.toThrow() // Friday takes only one it could run (llm.named_cli)
  })

  it("has no other AI of this machine's: no codex, agy or gemini, no Ollama, none of its keys", () => {
    const mine = { ANTHROPIC_API_KEY: "a", OPENAI_API_KEY: "b", FRIDAY_AI_KEY: "c", GEMINI_API_KEY: "d", XAI_API_KEY: "e", META_API_KEY: "f", FRIDAY_CODEX: "/opt/codex", FRIDAY_GEMINI: "/opt/agy", OLLAMA_HOST: "127.0.0.1:11434" }
    const env = sampleEnv(mine)
    for (const key of ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FRIDAY_AI_KEY", "GEMINI_API_KEY", "XAI_API_KEY", "META_API_KEY"]) expect(env[key], key).toBeUndefined()
    expect([env.FRIDAY_CODEX, env.FRIDAY_GEMINI, env.OLLAMA_HOST]).toEqual(["none", "none", "127.0.0.1:9"])
  })

  it("plans the same way however busy the machine, with made-up keys for the services, and keeps the rest", () => {
    const env = sampleEnv({ PATH: "/usr/bin", HOME: "/home/me", VIRTUAL_ENV: "/elsewhere/.venv", FRIDAY_CHAINS: "9" })
    expect([env.FRIDAY_CHAINS, env.FRIDAY_FIXED_EFFORT]).toEqual(["3", "1"])
    expect([env.FRIDAY_TRELLO_CLIENT_ID, env.FRIDAY_SLACK_CLIENT_SECRET]).toEqual(["test-trello-id", "test-slack-secret"])
    expect([env.PATH, env.HOME, env.VIRTUAL_ENV]).toEqual(["/usr/bin", "/home/me", undefined])
  })

  it("doesn't change the environment it was given", () => {
    const mine = { ANTHROPIC_API_KEY: "a", VIRTUAL_ENV: "v" }
    sampleEnv(mine)
    expect(mine).toEqual({ ANTHROPIC_API_KEY: "a", VIRTUAL_ENV: "v" })
  })

  it("is what every sample is started with: the screen tests' server and the browser checks'", () => {
    // each builds its server's environment from sampleEnv() and nowhere reads the machine's own
    for (const file of ["server.ts", "../../scripts/browser.mjs"]) {
      const source = readFileSync(path.join(__dirname, file), "utf8")
      const spawned = source.slice(source.indexOf("const env = "), source.indexOf('spawn("uv"'))
      expect(spawned, file).toContain("sampleEnv()")
      expect(spawned, file).not.toContain("...process.env")
    }
  })
})
