import { useCallback, useEffect, useRef } from "react"

/** Whether the card, menu or window this is in is still open: asked once an answer comes, before closing "it". Closed
 * meanwhile, whatever is open by then is another (24 Dec, the audit: a late answer closed the card, the menu or the
 * window opened since, with what was typed in it). */
export function useStillOpen(): () => boolean {
  const open = useRef(false)
  useEffect(() => {
    open.current = true
    return () => void (open.current = false)
  }, [])
  return useCallback(() => open.current, [])
}
