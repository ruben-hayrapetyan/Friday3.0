// What a test's sample server is started with, the screen tests' (src/test/server.ts) and the browser checks'
// (browser.mjs) alike, so a sample is the same on any machine (6 Dec: run on a Linux server with no Claude Code, the
// sample's AI box wasn't "Ready": it looked for this machine's own `claude`, and 14 tests of the AI box failed).

import path from "node:path"
import { fileURLToPath } from "node:url"

const HERE = path.dirname(fileURLToPath(import.meta.url))

/** The `claude` command a sample finds: a stand-in, never run (the sample's AI answers itself: server/demo.py). */
export const CLAUDE = path.join(HERE, "stand-in", "claude")

// Made-up app keys (integrations/keys.py reads FRIDAY_<NAME> first): the services' boxes are ready whether or not
// this checkout has the gitignored Mac/app_keys.json, as on a contributor's fork or GitHub's checks
const KEYS = { MICROSOFT_CLIENT_ID: "test-microsoft-id", SLACK_CLIENT_ID: "test-slack-id", SLACK_CLIENT_SECRET: "test-slack-secret", TICKTICK_CLIENT_ID: "test-ticktick-id", TICKTICK_CLIENT_SECRET: "test-ticktick-secret", TRELLO_CLIENT_ID: "test-trello-id" }

// This machine's own AI keys: a sample has none until a test saves one
const OWN_KEYS = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FRIDAY_AI_KEY", "GEMINI_API_KEY", "XAI_API_KEY", "META_API_KEY"]

/** `from` (this process's environment) made a sample's: nothing in it that differs from one machine to the next. */
export function sampleEnv(from = process.env) {
  const env = {
    ...from,
    // planned the same way however busy the machine is: a fixed number of search chains (as the Python tests), and the
    // deadline fallback on one thread with a fixed effort rather than seconds (engine/cpsat_deadlines.py, 13 Nov)
    FRIDAY_CHAINS: "3",
    FRIDAY_FIXED_EFFORT: "1",
    ...Object.fromEntries(Object.entries(KEYS).map(([k, v]) => [`FRIDAY_${k}`, v])),
    // the AI as on a Mac with Claude Code and nothing else, whatever is installed here (as tests/conftest.py does
    // for the Python tests): the stand-in `claude`, no codex, agy or gemini, and no Ollama (a closed port)
    FRIDAY_CLAUDE: CLAUDE,
    FRIDAY_CODEX: "none",
    FRIDAY_GEMINI: "none",
    OLLAMA_HOST: "127.0.0.1:9",
  }
  delete env.VIRTUAL_ENV
  for (const name of OWN_KEYS) delete env[name]
  return env
}
