// The Rules page's order (23 Nov: "organize rules based on either importance or alphabetically"; your choice:
// strongest first, A–Z within each strength): Always, then Strongly, then Prefer, each A–Z by what the rule says;
// rules switched off last, as they don't count while off.

const RANK: Record<string, number> = { Always: 0, Strongly: 1, Prefer: 2 }

export function inOrder<T extends { sentence: string; strength: string; enabled: boolean }>(rules: T[]): T[] {
  return [...rules].sort(
    (a, b) =>
      Number(!a.enabled) - Number(!b.enabled) ||
      (RANK[a.strength] ?? 3) - (RANK[b.strength] ?? 3) ||
      a.sentence.localeCompare(b.sentence, undefined, { sensitivity: "base" }),
  )
}

/** Whether a rule's row says which days this plan doesn't keep it: any rule of yours, at Always too, as a limit or a
 * lighter day gives way to a deadline (24 Dec, the user's answer); never the built-in ones about work being late. */
export function showsViolated(rule: { enabled: boolean; strength: string; source: string; violated?: string[] }): boolean {
  return rule.enabled && (rule.strength !== "Always" || rule.source === "you") && (rule.violated ?? []).length > 0
}
