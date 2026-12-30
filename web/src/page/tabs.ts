// One Friday for all the tabs: only one can have the week's files open, so the first tab's worker runs Friday and the
// others' ask it, over the browser's channel between tabs. When that tab closes, the next in line starts it, and what
// was left unanswered is asked again (a change sent twice is made once: each has a key of its own, api/client.ts).
//
// A tab left open from an older version gives way when a newer one opens, as a browser has its own databases do: its page
// opens again, as the newer version. An older Friday can't answer a newer page, nor open a week a newer one has changed.
import { changes, type FromFriday, type ToFriday } from "./messages"

export type Answer = Extract<FromFriday, { id: number }>
export type Told = Exclude<FromFriday, Answer>
type Passed =
  | { from: string; asked: ToFriday }
  | { to: string; said: Answer }
  | { to?: string; told: Told; built: number } // to one tab, or to all
  | { who: string; built: number } // a tab just opened: is Friday running?

/** The channel between tabs (a BroadcastChannel). */
export type Between = { postMessage: (passed: Passed) => void; onmessage: ((e: { data: Passed }) => void) | null }

/** The Friday a tab runs: its answer to each question, some once it has made a plan for it (other.ts). */
export type Friday = (asked: ToFriday) => Answer | Promise<Answer>

export type Tab = {
  built: number // when this version was made: a later one is newer
  page: (said: FromFriday) => void
  others: Between
  turn: () => Promise<void> // once it's this tab's turn to run Friday; its own from then until it closes
  start: (tell: (told: Told) => void) => Promise<Friday>
}

/** What was thrown, in words: the browser's Python throws plain objects too. */
export const wordsOf = (e: unknown): string => (e as Error)?.message || JSON.stringify(e)

function answer(friday: Friday, asked: ToFriday, to: (said: Answer) => void): void {
  const said = friday(asked)
  if (said instanceof Promise) void said.then(to)
  else to(said)
}

/** This tab's part; gives back where its page's questions go. */
export function oneForAll({ built, page, others, turn, start }: Tab): (asked: ToFriday) => void {
  const me = crypto.randomUUID()
  const waiting = new Map<number, ToFriday>()
  let friday: Friday | null = null
  let answered = false // some tab's Friday is ready
  let begun: Told | null = null // how it went, when this tab runs it
  let older = false // a newer version is open: this tab's page is about to go

  const pass = (asked: ToFriday) => others.postMessage({ from: me, asked })
  const tell = (told: Told) => (page(told), others.postMessage({ told, built }))

  function ask(asked: ToFriday): void {
    if (friday) return answer(friday, asked, page)
    waiting.set(asked.id, asked)
    if (answered) pass(asked)
  }

  others.onmessage = ({ data }) => {
    if ("asked" in data) {
      if (friday) answer(friday, data.asked, (said) => others.postMessage({ to: data.from, said }))
    } else if ("said" in data) {
      if (data.to === me && waiting.delete(data.said.id)) page(data.said)
    } else if ("who" in data) {
      if (data.built > built) {
        if (!older) page({ newer: true })
        older = true
      } else if (begun) others.postMessage({ to: data.who, told: begun, built })
    } else if ((data.to ?? me) !== me || data.built < built) return
    else if (!("ready" in data.told)) page(data.told)
    else {
      answered = true
      page(data.told)
      waiting.forEach(pass)
    }
  }

  async function run(): Promise<void> {
    await turn()
    if (older && ![...waiting.values()].some(changes)) return // nothing left to do but close, which its page is doing
    try {
      friday = await start(tell)
      begun = { ready: true }
    } catch (e) {
      begun = { failed: wordsOf(e) }
    }
    tell(begun)
    const left = [...waiting.values()]
    waiting.clear()
    if (friday) left.forEach(ask)
  }

  others.postMessage({ who: me, built })
  void run()
  return ask
}
