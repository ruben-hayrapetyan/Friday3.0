// What a box in one of Setup's steps holds that its own button hasn't saved: told to Setup, which stays on the step until
// it's saved or cleared (24 Dec, the audit: Next stop threw a pasted key, link or app password away without a word). In
// Settings nothing listens.

import { createContext, useContext, useEffect, useId } from "react"

/** A box's words for what to do first, or null once it holds nothing. */
export const Unsaved = createContext<((box: string, words: string | null) => void) | null>(null)

export function useUnsaved(words: string | null): void {
  const tell = useContext(Unsaved)
  const box = useId()
  useEffect(() => {
    tell?.(box, words)
    return () => tell?.(box, null)
  }, [tell, box, words])
}
