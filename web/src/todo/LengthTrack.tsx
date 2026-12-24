// The track under a to-do's estimate (24 Dec, change 7: UI/lengths): how long Friday says it takes, two times in three,
// as a bar, and the length itself as a mark on it. A log scale, 30 minutes to 10 hours: twice as long is as far on as
// half as long is back, which is how lengths are off. The words under it say the same, so it's hidden from a reader.

const FROM = 30
const TO = 600
const LEAST = 1.5 // percent: a range of one quarter hour is still seen

export function LengthTrack({ low, mark, high }: { low: number; mark: number; high: number }) {
  const from = Math.min(FROM, low, mark)
  const to = Math.max(TO, high, mark)
  const place = (minutes: number) => (Math.log(minutes / from) / Math.log(to / from)) * 100
  const wide = Math.max(LEAST, place(high) - place(low))
  const left = Math.min(place(low), 100 - wide)
  return (
    <div data-track aria-hidden style={{ position: "relative", height: 6, margin: "5px 0", borderRadius: 3, background: "color-mix(in srgb, var(--color-text) 9%, transparent)" }}>
      <i style={{ position: "absolute", top: 0, bottom: 0, borderRadius: 3, left: `${left}%`, width: `${wide}%`, background: "color-mix(in srgb, var(--color-accent) 45%, transparent)" }} />
      <b style={{ position: "absolute", top: -4, width: 3, height: 14, borderRadius: 2, left: `${place(mark)}%`, transform: "translateX(-1px)", background: "var(--color-accent)" }} />
    </div>
  )
}
