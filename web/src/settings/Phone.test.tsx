// @vitest-environment happy-dom
import { render } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { QrCode } from "./Phone"

// The server's QR codes as segno draws them (commands/phones.py qr_svg): a viewBox, no size of its own. 14 Dec: with
// segno's own width and height (222px), the pairing code's 180px box showed its top-left corner, two of its three
// corner squares cut, so no camera could read it.
const SEGNO = '<svg viewBox="0 0 198 198" class="segno"><g transform="scale(6)"><path fill="#fff" d="M0 0h33v33h-33z"/><path class="qrline" stroke="#111" d="M2 2.5h7m1 0h1"/></g></svg>'

describe("a QR code from the server", () => {
  it("is drawn whole at the size the page gives it: the box's size, its viewBox kept", () => {
    const { getByRole } = render(<QrCode svg={SEGNO} label="Code to scan" size={132} />)
    const box = getByRole("img", { name: "Code to scan" })
    const svg = box.querySelector("svg")!
    expect([svg.getAttribute("width"), svg.getAttribute("height")]).toEqual(["132", "132"])
    expect(svg.getAttribute("viewBox")).toBe("0 0 198 198")
    expect([box.style.width, box.style.height]).toEqual(["132px", "132px"])
  })
})
