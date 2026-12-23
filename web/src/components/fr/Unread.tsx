// A page's read that failed, said where its list would be (23 Dec, the audit: "0 with a deadline", "Nothing with a
// deadline" and empty panels stood there, as if there were none).
import { errorWords } from "@/api/client"

export function Unread({ of, error }: { of: string; error: unknown }) {
  return (
    <span role="alert" className="fr-kicker" style={{ textWrap: "pretty" }}>
      Couldn’t read {of}: {errorWords(error)}
    </span>
  )
}
