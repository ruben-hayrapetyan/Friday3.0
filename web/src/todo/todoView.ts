// The To-do page's grouping, sort and Show done, kept with your settings (`todo_view`) rather than in one browser, so
// the iPhone app can list things the same way (11 Dec, the user: "Follow my Mac's choice"). Saved quietly, as a view
// is: no toast (⌘Z still undoes it, as any change), and the plan isn't asked to change. A choice this browser kept
// before moves over once.
import { useEffect } from "react"
import { useSettings } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { GROUPS, type GroupBy, SORTS, type SortBy } from "./groups"

export type TodoView = { group: GroupBy; sort: SortBy; show_done: boolean }
export const DEFAULT_VIEW: TodoView = { group: "Kind", sort: "Next up", show_done: false }
export const KEPT_HERE = { group: "friday-todo-group", sort: "friday-todo-sort" } as const

/** What this browser kept before, if anything: the grouping and the sort, each only if it's one there is. */
export function keptHere(): Partial<TodoView> | null {
  try {
    const group = localStorage.getItem(KEPT_HERE.group) as GroupBy | null
    const sort = localStorage.getItem(KEPT_HERE.sort) as SortBy | null
    const kept = { ...(group && GROUPS.includes(group) ? { group } : {}), ...(sort && SORTS.includes(sort) ? { sort } : {}) }
    return group || sort ? kept : null
  } catch {
    return null // private mode: nothing kept
  }
}

export function useTodoView(): [TodoView, (change: Partial<TodoView>) => void] {
  const settings = useSettings().data as { todo_view?: Partial<TodoView> } | undefined
  const view: TodoView = { ...DEFAULT_VIEW, ...settings?.todo_view }
  const save = useCommand("settings_set", {
    quiet: true,
    optimistic: (client, input) => client.setQueryData(["settings"], (was: Record<string, unknown> | undefined) => (was ? { ...was, [input.key]: input.value } : was)),
  })
  const set = (change: Partial<TodoView>) => save({ key: "todo_view", value: { ...view, ...change } })
  const loaded = !!settings
  useEffect(() => {
    const kept = loaded ? keptHere() : null
    if (!kept) return
    for (const key of Object.values(KEPT_HERE)) localStorage.removeItem(key)
    if (Object.keys(kept).length) save({ key: "todo_view", value: { ...view, ...kept } })
  }, [loaded]) // once, when your settings have come
  return [view, set]
}
