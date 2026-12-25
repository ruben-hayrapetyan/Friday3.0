// One Friday for all the tabs: only one can have the week's files open, so the first tab's worker runs Friday and the
// others' ask it, over the browser's channel between tabs. When that tab closes, the next in line starts it, and what
// was left unanswered is asked again (a change sent twice is made once: each has a key of its own, api/client.ts).
import type { FromFriday, ToFriday } from "./messages"

export type Answer = Extract<FromFriday, { id: number }>
export type Told = Exclude<FromFriday, Answer>
type Passed =
  | { from: string; asked: ToFriday }
  | { to: string; said: Answer }
  | { to?: string; told: Told } // to one tab, or to all
  | { who: string } // a tab just opened: is Friday running?

/** The channel between tabs (a BroadcastChannel). */
export type Between = { postMessage: (passed: Passed) => void; onmessage: ((e: { data: Passed }) => void) | null }

export type Tab = {
  page: (said: FromFriday) => void
  others: Between
  turn: () => Promise<void> // once it's this tab's turn to run Friday; its own from then until it closes
  start: (tell: (told: Told) => void) => Promise<(asked: ToFriday) => Answer>
}

/** What was thrown, in words: the browser's Python throws plain objects too. */
export const wordsOf = (e: unknown): string => (e as Error)?.message || JSON.stringify(e)

/** This tab's part; gives back where its page's questions go. */
export function oneForAll({ page, others, turn, start }: Tab): (asked: ToFriday) => void {
  const me = crypto.randomUUID()
  const waiting = new Map<number, ToFriday>()
  let friday: ((asked: ToFriday) => Answer) | null = null
  let answered = false // some tab's Friday is ready
  let begun: Told | null = null // how it went, when this tab runs it

  const pass = (asked: ToFriday) => others.postMessage({ from: me, asked })
  const tell = (told: Told) => (page(told), others.postMessage({ told }))

  function ask(asked: ToFriday): void {
    if (friday) return page(friday(asked))
    waiting.set(asked.id, asked)
    if (answered) pass(asked)
  }

  others.onmessage = ({ data }) => {
    if ("asked" in data) {
      if (friday) others.postMessage({ to: data.from, said: friday(data.asked) })
    } else if ("said" in data) {
      if (data.to === me && waiting.delete(data.said.id)) page(data.said)
    } else if ("who" in data) {
      if (begun) others.postMessage({ to: data.who, told: begun })
    } else if ((data.to ?? me) !== me) return
    else if (!("ready" in data.told)) page(data.told)
    else {
      answered = true
      page(data.told)
      waiting.forEach(pass)
    }
  }

  async function run(): Promise<void> {
    await turn()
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

  others.postMessage({ who: me })
  void run()
  return ask
}
