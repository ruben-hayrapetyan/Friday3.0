// @vitest-environment happy-dom
// The checks' steps in a real Chrome (scripts/browser.mjs), against a page made up here. 25 Dec: with debian busy, a check
// pressed D before Friday was drawn, so nothing heard it, and "Reading your day…" never came.
import { afterEach, describe, expect, it, vi } from "vitest"
import { DRAWN, go, type Page } from "../../scripts/browser.mjs"

/** A page whose app is drawn at the `drawnAt`th look for it; `steps` is what was asked of it, in order. */
function slowly(drawnAt: number) {
  const steps: string[] = []
  let looks = 0
  const page: Page = async (method, params) => {
    const said = String(params?.expression ?? params?.url ?? "")
    if (method === "Page.navigate") steps.push(`open ${said.replace(/\?look=\d+/, "")}`)
    if (method !== "Runtime.evaluate") return {}
    if (said === DRAWN) steps.push(++looks >= drawnAt ? "drawn" : "not yet")
    else if (said.includes("MutationObserver")) steps.push("settled")
    return { result: { value: said === DRAWN ? looks >= drawnAt : true } }
  }
  return { page, steps }
}

afterEach(() => void vi.useRealTimers())

describe("a check opening a page of Friday's", () => {
  it("waits until Friday is drawn before anything is pressed", async () => {
    const { page, steps } = slowly(3)
    await go(page, "http://friday", "/todo")
    expect(steps).toEqual(["open about:blank", "open http://friday/#/todo", "not yet", "not yet", "drawn", "settled"])
  })

  it("says so when Friday is never drawn", async () => {
    vi.useFakeTimers()
    const { page, steps } = slowly(Infinity)
    const opened = expect(go(page, "http://friday", "/")).rejects.toThrow("http://friday/ was never drawn")
    await vi.advanceTimersByTimeAsync(30_000)
    await opened
    expect(steps.at(-1)).toBe("not yet") // and nothing is looked at or pressed
  })

  it("counts Friday as drawn once it says something, not while its first answer is on the way", () => {
    const drawn = () => new Function(`return ${DRAWN}`).call(null) as boolean
    document.body.innerHTML = '<div id="root"></div>'
    expect(drawn()).toBe(false)
    document.body.innerHTML = '<div id="root"><main style="display: grid"></main><div role="status"></div></div>' // App's Notice
    expect(drawn()).toBe(false)
    document.body.innerHTML = '<div id="root"><nav>Plan</nav></div>'
    expect(drawn()).toBe(true)
    document.body.innerHTML = ""
    expect(drawn()).toBe(false)
  })
})
