/** Where in the app a link of these pages goes: its page, and the to-do or the day it's about. `day`: the one the page
 * set the calendar to, or an event's it opened (local "YYYY-MM-DD…"), for the calendar. */
export function placeIn(to: { pathname: string; search: string }, day: string | null | undefined): string {
  const item = new URLSearchParams(to.search).get("item")
  if (to.pathname === "/todo") return item ? `/todo?item=${item}` : "/todo"
  if (to.pathname === "/") return day ? `/?day=${day.slice(0, 10)}` : "/"
  return to.pathname
}
