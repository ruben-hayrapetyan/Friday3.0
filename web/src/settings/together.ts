// Several changes of one kind made as one (23 Dec, the audit: Auto-assign colors gave a toast for each tag, only three of
// them stayed, and Undo or ⌘Z took back one; Hide saved twice, and its Undo left a calendar hidden and still kept clear):
// sent at once, so all of it shows at once, then one toast whose Undo, and ⌘Z, take back all of it. One that's refused
// has said so itself, and gets no "done" from here.

import { useQueryClient } from "@tanstack/react-query"
import type { CommandInput, CommandName } from "@/api/client"
import { useToast } from "@/components/Toasts"
import { asOne, runCommand, undoAll } from "@/hooks/useCommand"

export function useTogether<N extends CommandName>(name: N): (inputs: CommandInput<N>[], said: string) => Promise<void> {
  const client = useQueryClient()
  const toast = useToast()
  return async (inputs, said) => {
    let refused = false
    const ids = await asOne(async () => {
      const made = (await Promise.all(inputs.map((input) => runCommand(client, toast, name, input, { part: true })))) as ({ command_id: number | null } | undefined)[]
      refused = made.includes(undefined)
      return made.flatMap((out) => out?.command_id ?? [])
    })
    if (!refused) toast({ message: said, action: ids.length ? { label: "Undo", run: () => void undoAll(client, toast, ids) } : undefined })
  }
}
