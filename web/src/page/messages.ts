// What passes between the app and the Friday inside its page: a question, by number, and its answer; what happens, as the
// server's events are told; whether Friday began; and that a newer version of it was opened in another tab. A backup
// goes as the file it is.
export type Body = string | Uint8Array<ArrayBuffer>
export type ToFriday = { id: number; method: string; url: string; headers: Record<string, string>; body: Body | null }
export type FromFriday =
  | { id: number; status: number; body: Body }
  | { event: string; data: string }
  | { ready: true }
  | { failed: string }
  | { newer: true }

/** Whether it changes your week, rather than reads it (some readings are sent with a body too). */
export const changes = ({ method, url }: Pick<ToFriday, "method" | "url">): boolean => method !== "GET" && !url.startsWith("/api/q/")
