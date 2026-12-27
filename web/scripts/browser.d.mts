/** Chrome's DevTools protocol, one call. */
export type Page = (method: string, params?: Record<string, unknown>) => Promise<unknown>
export function go(page: Page, base: string, route: string): Promise<void>
export const DRAWN: string
