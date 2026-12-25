// Settings → Inbox notifications (21 Dec, approved: UI/goals-4-2/notifications.html): the one switch notifications
// have, for all your devices. An event alerts as its own Alert says (set on the event); a device is quieted in its own
// Notifications settings, as every other app is: nothing of that is set here.
import { Seg } from "@/components/fr/controls"
import { useSettings } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { useHere, useOnLinux } from "@/host"
import { Field, SectionHead } from "./SettingsPage"

export function InboxNotifications() {
  const notify = (useSettings().data as Record<string, unknown> | undefined)?.notify as { inbox?: boolean } | undefined
  const linux = useOnLinux()
  const here = useHere()
  const where = !linux
    ? "on your Mac and your iPhone."
    : here
      ? "on this computer, from Friday’s own window or the top bar."
      : "from Friday’s own app on this computer. A browser alone doesn’t tell you: look at the Inbox’s count."
  const save = useCommand("settings_set", { label: () => "Saved" })
  return (
    <>
      <SectionHead title="Inbox notifications" note={`Each new thing in your Inbox that needs you tells you once, ${where}`} />
      <Field name="Tell me about new things in my Inbox" note="Several at once are told together.">
        <Seg
          options={[
            { value: "off", label: "Off" },
            { value: "on", label: "On" },
          ]}
          value={notify?.inbox === false ? "off" : "on"}
          onPick={(v) => save({ key: "notify", value: { ...notify, inbox: v === "on" } })}
          size="big"
        />
      </Field>
      <p style={{ marginTop: 18, color: "var(--color-neutral-500)", fontSize: 13, textWrap: "pretty" }}>
        Events alert as each one’s Alert says, set on the event. To quiet a device, use its own Notifications settings.
      </p>
    </>
  )
}
