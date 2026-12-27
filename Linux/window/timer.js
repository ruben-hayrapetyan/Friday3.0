// The icon in the top bar and its menu's first line, as the Mac's menu bar (Mac/Sources/MenuBarTimer.swift). Linux's
// top bars show an icon only, so the name and the time are the menu's first line (approved: UI/linux-app).

import { time, timeFrom } from "./telling.js"

/** "1h 2m"; whole minutes: a menu rebuilt each second would close under your pointer. */
export function long(seconds) {
  const minutes = Math.max(0, Math.floor(seconds / 60))
  const hours = Math.floor(minutes / 60)
  if (minutes === 0) return "just started"
  return [hours ? `${hours}h` : "", minutes % 60 ? `${minutes % 60}m` : ""].filter(Boolean).join(" ")
}

export const short = (title) => (title.length > 40 ? `${title.slice(0, 39)}…` : title)

/** Its estimate in minutes, done and left; null for open-ended work. */
export function estimate(item) {
  if (!item || item.amount === "open") return null
  const total = (item.done_min ?? 0) + (item.remaining_min ?? 0)
  return total > 0 ? total : null
}

/** What you're timing, for what Friday answered (`was`: before that), as the Mac's MenuBarTimer.look; null for nothing.
 * Its item not answered, its estimate is as before (24 Dec, the audit: the menu said "Timing", the ring fell to empty). */
export function timed(status, item, was) {
  const { timer, alongside = [] } = status
  if (!timer) return null
  const same = was?.id === timer.item_id ? was : null
  return {
    id: timer.item_id,
    title: timer.title ?? item?.title ?? same?.title ?? "Timing",
    seconds: timer.elapsed_s,
    others: alongside.map((t) => ({ id: t.item_id, title: t.title ?? "Timing", seconds: t.elapsed_s })).reverse(), // the one started last first
    done: item ? item.done_min ?? 0 : same?.done ?? 0,
    length: item ? estimate(item) : same?.length ?? null,
  }
}

/** How far along: what was done before and this sitting, over the estimate; past 1, over it. */
export const fraction = (before, seconds, length) => (length ? (before * 60 + Math.max(0, seconds)) / (length * 60) : null)

const named = ({ title, seconds }) => `${short(title)} · ${long(seconds)}`

/** The menu's first line: what you're timing, else what's on now, else what's next (`today` is the local date). */
export function firstLine({ timing, now, next, clock = "12h", today = "", off = false }) {
  if (off) return "Friday isn't running"
  if (timing) return named(timing)
  if (now) return `Now: ${short(now.title)} · until ${time(now.end, clock)}`
  if (!next) return "Nothing planned next"
  return `Next: ${short(next.title)} · ${timeFrom(today, next.start, clock)}`
}

/** All that's timed, the menu's first line first: what each is called there, what can be done to it, and what that asks of
 * the server. For the one it's under, not whichever was started last (23 Dec, the audit: one started on your phone moments
 * before was stopped and marked done instead; 27 Dec, a user, timing several at once: "you should be able to choose").
 * Their minutes turn as the first's does: the menu is built again then, which closes it under your pointer. */
export function timers(timing) {
  if (!timing) return []
  const into = Math.max(0, timing.seconds) % 60
  const others = (timing.others ?? []).map((t) => ({ ...t, seconds: t.seconds - into }))
  return [timing, ...others].map((t) => ({ name: named(t), acts: [{ label: "Pause", send: { id: t.id } }, { label: "Done", send: { id: t.id, done: true } }] }))
}

/** What waits in the Inbox, as the notifications tell it (the `notifications` query): so the dot is there whenever
 * something was told, and gone once it's answered. */
export const waitingCount = (told) => told?.waiting?.length ?? 0

const RED = [255, 69, 58]

/** The icon, as raw BGRA pixels (nativeImage.createFromBitmap; its color already times its opacity): the ring's track,
 * the way along in the bar's ink, the extra past the estimate red; a red dot while the Inbox waits for you. */
export function iconPixels({ size, fraction: part, ink, waiting = 0 }) {
  const out = new Uint8Array(size * size * 4)
  const middle = size / 2
  const width = size / 7
  const radius = middle - width / 2 - size / 32
  const dot = waiting > 0 ? { x: size * 0.78, y: size * 0.78, r: size * 0.2 } : null
  const share = (distance) => Math.min(1, Math.max(0, 0.5 - distance)) // how much of a pixel an edge that far covers
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const [dx, dy] = [x + 0.5 - middle, y + 0.5 - middle]
      const onRing = share(Math.abs(Math.hypot(dx, dy) - radius) - width / 2)
      const turn = (Math.atan2(dx, -dy) / (2 * Math.PI) + 1) % 1 // from the top, clockwise
      const over = turn < part - 1
      let color = over ? RED : ink
      let alpha = onRing * (over || turn < part ? 1 : 0.3)
      if (dot) {
        const away = Math.hypot(x + 0.5 - dot.x, y + 0.5 - dot.y) - dot.r
        const inside = share(away)
        alpha *= 1 - share(away - size / 16) // a gap round it, so it reads on the ring
        if (inside > 0) [color, alpha] = [RED, inside]
      }
      out.set([color[2] * alpha, color[1] * alpha, color[0] * alpha, alpha * 255].map(Math.round), (y * size + x) * 4)
    }
  }
  return out
}
