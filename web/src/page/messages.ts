// What passes between the app and the Friday inside its page: a question, by number, and its answer; what happens, as the
// server's events are told; and whether Friday began. A backup goes as the file it is.
export type Body = string | Uint8Array<ArrayBuffer>
export type ToFriday = { id: number; method: string; url: string; headers: Record<string, string>; body: Body | null }
export type FromFriday =
  | { id: number; status: number; body: Body }
  | { event: string; data: string }
  | { ready: true }
  | { failed: string }
