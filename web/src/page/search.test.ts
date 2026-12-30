// The page's side of a call to the search (search.ts), with a search made up here; the real one plans a week in a real
// Chrome (e2e/in-page.mjs), and Python's side is held by tests/engine/test_search_in_a_page.py.
import { describe, expect, it, vi } from "vitest"
import { searchIn } from "./search"

function madeUp(does: (memory: WebAssembly.Memory, ...given: unknown[]) => number | bigint) {
  const memory = new WebAssembly.Memory({ initial: 2 })
  const release = vi.fn(function (this: unknown) {
    if (!(this as { data?: unknown } | undefined)?.data) throw new TypeError("released apart from its buffer") // as Python's own does
  })
  const search = searchIn({ memory, friday_x: (...given: unknown[]) => does(memory, ...given) } as unknown as WebAssembly.Exports)
  const run = (kinds: string, values: (number | bigint)[], data: Uint8Array) => search.run("friday_x", kinds, { toJs: () => values }, { getBuffer: () => ({ data, release }) })
  return { memory, search, run, release }
}

describe("a call to the search", () => {
  it("puts the block past what the search has of its own, and brings it back changed", () => {
    const { search, run, release } = madeUp((memory, at) => {
      const there = new Uint8Array(memory.buffer, at as number, 3)
      const sum = there.reduce((a, b) => a + b)
      there[1] = 99
      return BigInt(sum)
    })
    expect(search.room(16)).toBe(2 * 65_536)
    const block = new Uint8Array([1, 2, 3, 0, 0, 0, 0, 0])
    expect(run("p", [0], block)).toBe(6)
    expect([...block.slice(0, 3)]).toEqual([1, 99, 3])
    expect(release).toHaveBeenCalledTimes(1)
  })

  it("gives each value as what it is: a place, a whole number, one with a fraction", () => {
    let had: unknown[] = []
    const { search, run } = madeUp((_, ...given) => ((had = given), 2.5))
    const at = search.room(24)
    expect(run("pifp", [0, 7, 7, 16], new Uint8Array(24))).toBe(2.5)
    expect(had).toEqual([at, 7n, 7, at + 16])
    run("i", [12345678901234567890n], new Uint8Array(24))
    expect(had).toEqual([12345678901234567890n])
  })

  it("keeps its room for the next call, and takes more when that's larger", () => {
    const { memory, search } = madeUp(() => 0)
    const first = search.room(10)
    expect(search.room(65_536)).toBe(first)
    const pages = memory.buffer.byteLength / 65_536
    expect(search.room(65_537)).toBe(pages * 65_536)
    expect(memory.buffer.byteLength / 65_536).toBe(pages + 2)
  })

  it("finds the block again when the search took more memory during the call", () => {
    const { search, run } = madeUp((memory, at) => {
      memory.grow(1) // what was looked at before is gone
      new Uint8Array(memory.buffer)[at as number] = 5
      return 0
    })
    search.room(8)
    const block = new Uint8Array(8)
    run("p", [0], block)
    expect(block[0]).toBe(5)
  })

  it("lets the block go when the search stops with an error", () => {
    const { search, run, release } = madeUp(() => {
      throw new Error("unreachable")
    })
    search.room(8)
    expect(() => run("p", [0], new Uint8Array(8))).toThrow("unreachable")
    expect(release).toHaveBeenCalledTimes(1)
  })
})
