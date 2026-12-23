// What setup's last card counts with (Setup.tsx): numbers counting up. The questions' own pictures are the walk now
// (walk/World.ts).

import { useEffect, useState } from "react"

/** A number counting up to `to` when it appears, by the half on the way, and then exactly it (23 Dec, the audit: 7¾
 * hours of sleep ended on 8h); `say` words where it ends, "7h 45m". */
export function Count({ to, ms = 1100, suffix = "", say }: { to: number; ms?: number; suffix?: string; say?: (to: number) => string }) {
  const [now, setNow] = useState(0)
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return setNow(to)
    const start = performance.now()
    let raf = 0
    const tick = (t: number) => {
      const s = Math.min(1, (t - start) / ms)
      setNow(s < 1 ? to * (1 - Math.pow(1 - s, 3)) : to)
      if (s < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [to, ms])
  if (now === to && say) return <>{say(to)}</>
  return (
    <>
      {now === to ? to : Number.isInteger(to) ? Math.round(now) : Math.round(now * 2) / 2}
      {suffix}
    </>
  )
}
