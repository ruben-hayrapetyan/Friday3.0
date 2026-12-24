// The messages in the Inbox's list, each the button that opens it, in its item of the list (24 Dec, the audit: the button
// was the item itself, so nothing said that it can be pressed).
import { screen, within } from "@testing-library/react"

export const inboxRows = (): HTMLElement[] =>
  within(screen.getByRole("list", { name: "Waiting for you" }))
    .queryAllByRole("listitem")
    .flatMap((item) => within(item).queryAllByRole("button"))
