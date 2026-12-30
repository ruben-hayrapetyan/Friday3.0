// What this device is, in words: to call it by on your others, and to speak of here (change 1, Settings → Devices).
export type Kind = "phone" | "tablet" | "computer"

/** From what the browser says it runs on. An iPad says it's a Mac, but one you can touch. */
export function deviceOf(agent: string, touch: number): { name: string; kind: Kind } {
  if (/iPhone|iPod/.test(agent)) return { name: "iPhone", kind: "phone" }
  if (/iPad/.test(agent) || (/Macintosh/.test(agent) && touch > 1)) return { name: "iPad", kind: "tablet" }
  if (/Android/.test(agent)) return /Mobile/.test(agent) ? { name: "Android phone", kind: "phone" } : { name: "Android tablet", kind: "tablet" }
  if (/CrOS/.test(agent)) return { name: "Chromebook", kind: "computer" }
  if (/Macintosh/.test(agent)) return { name: "Mac", kind: "computer" }
  if (/Windows/.test(agent)) return { name: "Windows computer", kind: "computer" }
  return { name: /Linux/.test(agent) ? "Linux computer" : "Computer", kind: "computer" }
}
export const thisDevice = () => deviceOf(navigator.userAgent, navigator.maxTouchPoints)

/** The picture for one of your devices, by what it's called. */
export const iconOf = (name: string): string => (/phone/i.test(name) ? "device-mobile" : /pad|tablet/i.test(name) ? "device-tablet" : "laptop")
