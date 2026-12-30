// Friday's search for a plan (search/, in Rust) as WebAssembly, for the page's planner. Its memory is its own, which
// Python can't see, so what a call works on comes in one block, is put there, and goes back changed (the other side:
// src/friday/engine/native.py InAPage).

/** What Python hands over of its own: a list, and an array of bytes. */
type List = { toJs: () => (number | bigint)[] }
type Block = { getBuffer: (as: "u8") => { data: Uint8Array; release: () => void } }

const A_PAGE = 65_536 // what WebAssembly's memory grows by

export type Search = {
  /** Where in the search's memory a block of that size will be. */
  room: (size: number) => number
  /** A call: `kinds` says of each value whether it's in the block ("p"), a whole number ("i") or one with a fraction ("f"). */
  run: (name: string, kinds: string, values: List, block: Block) => number
}

export function searchIn(exports: WebAssembly.Exports): Search {
  const memory = exports.memory as WebAssembly.Memory
  let begins = 0
  let holds = 0
  return {
    room(size) {
      if (size > holds) {
        const pages = Math.ceil(size / A_PAGE)
        begins = memory.grow(pages) * A_PAGE // past all it has of its own
        holds = pages * A_PAGE
      }
      return begins
    },
    run(name, kinds, values, block) {
      const buffer = block.getBuffer("u8")
      const { data } = buffer
      try {
        new Uint8Array(memory.buffer, begins, data.length).set(data)
        const given = values.toJs().map((value, n) => (kinds[n] === "p" ? begins + Number(value) : kinds[n] === "i" ? BigInt(value) : value))
        const said = (exports[name] as (...given: unknown[]) => number | bigint)(...given)
        data.set(new Uint8Array(memory.buffer, begins, data.length)) // looked up again: it may have grown in the call
        return Number(said)
      } finally {
        buffer.release()
      }
    },
  }
}
