// Several changes made as one (23 Dec, the audit: Auto-assign colors gave a toast for each tag, only three of them stayed,
// and Undo or ⌘Z took back one; Hide saved twice, and its Undo left a calendar hidden and still kept clear): sent quietly
// and at once, so all of it shows at once, then one toast whose Undo, and ⌘Z, take back all of it. One that's refused has
// said so itself, and gets no "done" from here.

import { useQueryClient } from "@tanstack/react-query"
import { useToast } from "@/components/Toasts"
import { rememberTogether, undoAll } from "@/hooks/useCommand"

export function useTogether(): (changes: Promise<{ command_id: number | null } | undefined>[], said: string) => Promise<void> {
  const client = useQueryClient()
  const toast = useToast()
  return async (changes, said) => {
    const made = await Promise.all(changes)
    const ids = made.flatMap((out) => out?.command_id ?? [])
    rememberTogether(ids)
    if (made.includes(undefined)) return
    toast({ message: said, action: ids.length ? { label: "Undo", run: () => void undoAll(client, toast, ids) } : undefined })
  }
}
