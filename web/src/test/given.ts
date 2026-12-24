// The style React gave an element, from React's own record of it: happy-dom drops a border or a fill whose color is a
// mix, so element.style can't say how a block is painted (24 Dec).
import type { CSSProperties } from "react"

export function given(el: Element | null | undefined): CSSProperties {
  const props = Object.entries(el ?? {}).find(([name]) => name.startsWith("__reactProps$"))?.[1] as { style?: CSSProperties } | undefined
  if (!props) throw new Error("not drawn by React")
  return props.style ?? {}
}
