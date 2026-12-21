// Accept all from a source answers every one at once (20 Dec, goal 3, "every action shows at once"): each was shown
// answered only as Friday answered it, one after another, while a single Accept showed at once (12 Nov: "the
// acceptances and rejections for the inbox are very very slow"). Over Alex's sample, in a file of its own: its mail
// has one suggestion waiting from a source, so the Inbox is given a twin of it from the same source, one Friday
// doesn't have and refuses: it's back as waiting, as a refused answer is.
import { screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, holdCommand, openFriday } from "@/test/friday"

type Suggestion = { id: number; source: string; batch?: string | null; input: Record<string, unknown> }
type Inbox = { suggestions: Suggestion[]; set_aside: { id: number }[] }

const TWIN = "Twin of a suggestion, from the same source"
const list = () => screen.getByRole("list", { name: "Waiting for you" })
const rowOf = (title: string) => within(list()).getAllByRole("listitem").find((r) => r.textContent?.includes(title))

/** The Inbox as Friday says it, with a twin of suggestion `of`: from its source, not in a batch, not Friday's. */
function withTwin(of: number) {
  const real = globalThis.fetch
  const twinned = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const answer = await real(input, init)
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    if (!/\/api\/q\/inbox(\?|$)/.test(url) || !answer.ok) return answer
    // read once and answered anew (a clone's body came empty now and then here)
    const body = JSON.parse(await answer.text()) as Inbox
    const first = body.suggestions.find((x) => x.id === of)
    if (first) body.suggestions = [...body.suggestions, { ...first, id: first.id + 100_000, batch: null, input: { ...first.input, title: TWIN } }]
    return new Response(JSON.stringify(body), { status: answer.status, headers: { "content-type": "application/json" } })
  }) as typeof fetch
  globalThis.fetch = twinned
  window.fetch = twinned
  return () => {
    globalThis.fetch = real
    window.fetch = real
  }
}

describe("Accept all", () => {
  it("answers every waiting one from the source at once, before Friday answers; one refused is back", { timeout: 90_000 }, async () => {
    // one from mail, set aside as one you have and asked after all: a calendar's change can be taken by Friday's own
    // jobs from a calendar it trusts while the test runs
    const aside = (await friday.q<Inbox>("inbox")).set_aside[0]
    expect(aside).toBeTruthy()
    await friday.c("suggestion_restore", { id: aside.id })
    const first = (await friday.q<Inbox>("inbox")).suggestions.find((x) => x.id === aside.id) as Suggestion
    expect(first).toBeTruthy()
    const title = String(first.input.title)
    const restore = withTwin(first.id)
    try {
      const view = await openFriday("/")
      await waitFor(() => expect(view.client.getQueryData(["status"])).toBeTruthy(), { timeout: 20_000 })
      const link = screen.queryAllByRole("link", { name: /^Inbox/ })[0]
      if (link) await view.user.click(link)
      else window.location.hash = "#/inbox" // a narrow window keeps the sidebar folded away
      await screen.findByRole("list", { name: "Waiting for you" }, { timeout: 10_000 })
      // opened (the list's first refresh can open the most pressing one again: clicked until it's this one)
      const all = await waitFor(async () => {
        await view.user.click(rowOf(title) as HTMLElement)
        return screen.getByRole("button", { name: /^Accept all \d+$/ })
      }, { timeout: 15_000, interval: 500 })
      const one = holdCommand("suggestion_accept")
      const batch = holdCommand("batch_accept")
      try {
        await view.user.click(all)
        await waitFor(() => {
          expect(rowOf(title)?.textContent).toContain("Accepted")
          expect(rowOf(TWIN)?.textContent).toContain("Accepted")
        }, { timeout: 1500 })
      } finally {
        one.release()
        batch.release()
        batch.restore()
        one.restore()
      }
      // Friday accepts its own and refuses the twin, which is waiting again
      await waitFor(async () => expect((await friday.q<Inbox>("inbox")).suggestions.some((s) => s.id === first.id)).toBe(false), { timeout: 30_000 })
      await waitFor(() => expect(rowOf(TWIN)?.textContent).not.toContain("Accepted"), { timeout: 10_000 })
    } finally {
      restore()
    }
  })
})
