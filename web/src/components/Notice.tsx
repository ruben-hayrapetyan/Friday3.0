/** A few words where the page would be, while there is none to show. */
export function Notice({ children }: { children: React.ReactNode }) {
  return <main style={{ display: "grid", placeItems: "center", height: "100vh", color: "var(--color-neutral-400)" }}>{children}</main>
}
