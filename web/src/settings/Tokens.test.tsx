// @vitest-environment happy-dom
// A new token's Copy (24 Dec, the audit): on a phone the browser gives no clipboard, and the button did nothing and said
// nothing, beside "it isn't shown again".
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Tokens } from "./Assistants"

afterEach(() => (cleanup(), vi.restoreAllMocks(), vi.unstubAllGlobals()))

async function made() {
  const user = userEvent.setup()
  onePage("2026-11-12", <Tokens />, { tokens: [], settings: {}, areas: [], token_add: { result: { token: "fri_abc123" }, command_id: null, generation: 0 } })
  await user.type(await screen.findByRole("textbox", { name: "Token name" }), "claude")
  await user.click(screen.getByRole("button", { name: "Make token" }))
  await screen.findByText("fri_abc123")
  return user
}

describe("Copy for a new token", () => {
  it("copies it", async () => {
    const user = await made()
    await user.click(screen.getByRole("button", { name: "Copy" }))
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy()
    expect(await navigator.clipboard.readText()).toBe("fri_abc123")
  })

  it.each(["there's no clipboard", "it's refused"])("selects it and says so when %s", async (how) => {
    const user = await made()
    const clipboard = how === "it's refused" ? { writeText: () => Promise.reject(new Error("NotAllowedError")) } : undefined
    vi.spyOn(navigator, "clipboard", "get").mockReturnValue(clipboard as unknown as Clipboard)
    await user.click(screen.getByRole("button", { name: "Copy" }))
    expect(await screen.findByText(/^It’s selected: copy it yourself/)).toBeTruthy()
    expect(String(window.getSelection())).toBe("fri_abc123")
    expect(screen.queryByRole("button", { name: "Copied" })).toBeNull()
  })
})
