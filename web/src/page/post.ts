// Your devices in step, in a page (change 1): does what Friday's steps ask for (src/friday/server/post.py), one at a
// time: asks the postbox, and seals and opens letters with the browser's own encryption. A computer's Friday has
// server/carrier.py do the same, and either opens what the other sealed.
type Bytes = Uint8Array<ArrayBuffer>
type Asked = ["fetch", method: string, path: string, address: string, body: Bytes | undefined, waitS: number] | ["seal", key: string, said: Bytes] | ["open", key: string, sealed: Bytes] | ["pair"] | ["between", mine: string, theirs: string] | ["done", what: unknown]

/** Steps under way, in Python: given the answer to what they asked last, what they ask next. */
export type Going = { next: (reply?: unknown) => { toJs: () => Asked; destroy: () => void } }
export type Devices = { joined: () => boolean; send: () => Going; hear: () => Going; asked: (method: string, url: string, body: string | undefined) => Going }

const SEALED = new Uint8Array([1]) // how: AES-GCM with 256 bits, a nonce of 12 bytes before what's sealed
const NONCE = 12
const SOON = 300 // ms: what you change in one go is told in one letter
const AT_MOST = 1000 // ms between two questions to a postbox that doesn't wait

const fromHex = (hex: string) => Uint8Array.from(hex.match(/../g) ?? [], (two) => Number.parseInt(two, 16))
const keyOf = (hex: string, use: KeyUsage) => crypto.subtle.importKey("raw", fromHex(hex), "AES-GCM", false, [use])

export async function seal(key: string, said: Bytes): Promise<Bytes> {
  const nonce = crypto.getRandomValues(new Uint8Array(NONCE))
  const sealed = await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: SEALED }, await keyOf(key, "encrypt"), said)
  return new Uint8Array(await new Blob([SEALED, nonce, sealed]).arrayBuffer())
}

/** Nothing when it isn't sealed with this key, or isn't as it was. */
export async function open(key: string, sealed: Bytes): Promise<Bytes | undefined> {
  if (sealed[0] !== SEALED[0]) return undefined
  const how = { name: "AES-GCM", iv: sealed.subarray(1, 1 + NONCE), additionalData: SEALED }
  return crypto.subtle.decrypt(how, await keyOf(key, "decrypt"), sealed.subarray(1 + NONCE)).then((said) => new Uint8Array(said), () => undefined)
}

const HALVES = { name: "ECDH", namedCurve: "P-256" } // of a key two devices have between them
const out = async (how: "pkcs8" | "raw", half: CryptoKey): Promise<Bytes> => new Uint8Array(await crypto.subtle.exportKey(how, half))

/** A new key's two halves: the private one, which stays here, and the public one. */
export async function pair(): Promise<[Bytes, Bytes]> {
  const made = await crypto.subtle.generateKey(HALVES, true, ["deriveBits"])
  return [await out("pkcs8", made.privateKey), await out("raw", made.publicKey)]
}

/** What this device, by its private half, and another, by its own, work out alike from each other's public one. */
export async function between(mine: string, theirs: string): Promise<Bytes> {
  const [half, other] = await Promise.all([crypto.subtle.importKey("pkcs8", fromHex(mine), HALVES, false, ["deriveBits"]), crypto.subtle.importKey("raw", fromHex(theirs), HALVES, false, [])])
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: other }, half, 256))
}

/** The status and what came; 0 when nothing did. */
async function fetched(method: string, path: string, address: string, body: Bytes | undefined, waitS: number): Promise<[number, Bytes]> {
  try {
    const said = await fetch(`/post/${path}`, { method, body, headers: { authorization: address }, cache: "no-store", signal: AbortSignal.timeout((waitS + 20) * 1000) })
    return [said.status, new Uint8Array(await said.arrayBuffer())]
  } catch {
    return [0, new Uint8Array()]
  }
}

function answered(asked: Exclude<Asked, ["done", unknown]>): Promise<unknown> {
  if (asked[0] === "fetch") return fetched(asked[1], asked[2], asked[3], asked[4], asked[5])
  if (asked[0] === "pair") return pair()
  if (asked[0] === "between") return between(asked[1], asked[2])
  return (asked[0] === "seal" ? seal : open)(asked[1], asked[2])
}

/** Steps to their end, and what came of them. `python`: a value of the browser's as Python has it. */
export async function run(going: Going, python: (of: object) => unknown): Promise<unknown> {
  for (let reply: unknown; ; ) {
    const said = going.next(reply && typeof reply === "object" ? python(reply) : reply)
    const asked = said.toJs()
    said.destroy()
    if (asked[0] === "done") return asked[1]
    reply = await answered(asked)
  }
}

/** Keeps this Friday in step with your others, once there are any. `after`: what's to do once any of it changed this
 * week, or may have. */
export function inStep(devices: Devices, python: (of: object) => unknown, after: () => void) {
  let last: Promise<unknown> = Promise.resolve() // one after the other: two letters at once would say the same twice
  let soon: ReturnType<typeof setTimeout> | undefined
  let listening = false
  let wake: () => void = () => undefined
  self.addEventListener("online", () => wake())
  const pause = (ms: number) => new Promise<void>((on) => ((wake = on), void setTimeout(on, ms)))

  function inTurn<T>(does: () => Promise<T>): Promise<T> {
    const mine = last.then(does)
    last = mine.catch(() => undefined)
    return mine
  }
  const tell = () => inTurn(() => run(devices.send(), python)).then(after, () => undefined)

  async function listen(): Promise<void> {
    if (listening) return
    listening = true
    for (;;) {
      const since = Date.now()
      const again = await run(devices.hear(), python).catch(() => 60)
      after()
      void tell() // what couldn't be told before, and a plan it made
      await pause(Math.max(Number(again) * 1000, AT_MOST - (Date.now() - since)))
    }
  }
  if (devices.joined()) void listen()

  return {
    /** Something here may be other than it was. */
    changed(): void {
      if (!listening) return
      clearTimeout(soon)
      soon = setTimeout(() => void tell(), SOON)
    },
    /** What Settings → Devices asks for: the status and the JSON. */
    async ask(method: string, url: string, body: string | undefined): Promise<[number, string]> {
      const said = (await inTurn(() => run(devices.asked(method, url, body), python))) as [number, string]
      after()
      if (devices.joined()) void listen()
      wake() // there may be others to listen to now, where there were none
      return said
    },
  }
}
