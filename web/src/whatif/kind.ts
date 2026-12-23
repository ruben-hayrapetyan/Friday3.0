// Whether what you typed in What if is a rule or something to do (23 Dec, the audit: any words starting "finish",
// "keep", "only", "avoid" or "prefer" were tried as a rule, so "finish essay by thu 5pm" became the rule "Essay before
// 5pm on Thu", and "Don’t work after 10pm" with a curly apostrophe an event). A few openings settle it at once, as
// most words with nothing of a rule in them do; the rest is Friday's to read, as a to-do and as a rule.

import { query, type Schemas } from "@/api/client"

export type Kind = "rule" | "todo"

const RULE = /^(no|never|don['’]?t|do not|always|at most)\s/i
const EITHER = /^(i\s+)?(finish|keep|only|avoid|prefer)\s|\b(before|after|between|by)\s+(noon|midnight|\d)/i

/** Friday's readings of the words, both asked at once. */
export const asked = (text: string) => ({ queryKey: ["whatif_kind", text], queryFn: async () => kindOf(text), staleTime: Infinity, retry: false })

/** By the words alone; null, ask Friday. */
export function kindSaid(text: string): Kind | null {
  const said = text.trim()
  if (RULE.test(said)) return "rule"
  return EITHER.test(said) ? null : "todo"
}

/** From how the words read as a to-do (`parse`) and as a rule (`rule_read`; null, they don't): a due or a length is
 * something to do, and so is a time, unless it's something you do every day ("lunch before 1pm"). A rule about all your
 * work ("finish work by 6pm") is a rule. */
export function kindRead(parsed: Pick<Schemas["ParseOutput"], "fields" | "spans">, rule: { subject?: unknown } | null): Kind {
  const spans = new Set(parsed.spans.map((s) => s.kind))
  if (rule?.subject === "work" && !spans.has("length")) return "rule"
  if (spans.has("due_local") || spans.has("length")) return "todo"
  if (spans.has("at") && parsed.fields.preset !== "Routine") return "todo"
  return rule ? "rule" : "todo"
}

async function kindOf(text: string): Promise<Kind> {
  const [parsed, rule] = await Promise.all([query("parse", { text }), query("rule_read", { text })])
  return kindRead(parsed, rule.reading)
}
