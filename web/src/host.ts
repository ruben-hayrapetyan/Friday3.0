// Friday for Linux (H251–H254): Friday's server in the person's own browser, no Mac app around it. The
// server says so in its status (`host: "linux"`, from FRIDAY_APP_HOST: Linux/run.sh); the page then offers nothing
// only the Mac app does, and names keys as a Linux keyboard has them. Read from the server, not the browser, so the
// same page reads the same on any machine (the screen tests' page says "X11" on a Mac and on Linux alike).

import { useEffect } from "react"
import { useQuery } from "@tanstack/react-query"
import { useStatus } from "@/hooks/queries"

/** The app around this page, told things by it: Friday's Mac app (Mac/Sources/Updater.swift) or Friday for Linux's own
 * window (Linux/window/preload.cjs), which has the same bridge. None in a browser. */
export function theApp(): { postMessage: (message: unknown) => void } | undefined {
  return (window as unknown as { webkit?: { messageHandlers?: { friday?: { postMessage: (m: unknown) => void } } } }).webkit?.messageHandlers?.friday
}

/** What this Linux desktop has, as Friday's window finds it: keys from any app (`asks`: the desktop asks you first), a
 * place for Friday's icon; and whether Friday opens when you log in. */
export type Here = { keys: boolean; asks: boolean; tray: boolean; login: boolean }

export function useHere(): Here | undefined {
  const ask = (window as unknown as { fridayHere?: () => Promise<Here | null> }).fridayHere
  return useQuery({ queryKey: ["here"], queryFn: () => ask!(), enabled: !!ask }).data ?? undefined
}

/** When Friday for Linux next starts, for an update put in then: only its own window can quit it. */
export const nextStart = (inWindow: boolean): string => (inWindow ? "after you quit it, or when you next log in" : "when you next log in")

/** The gallery's boxes only the Mac app connects (Mac/Sources: CalendarBridge, PlanCalendar, RemindersBridge,
 * ThingsBridge): the Mac's calendars, the plan on the iPhone (a calendar on the Mac), Apple Reminders and Things. */
export const MAC_ONLY = new Set(["mac-calendars", "mac-plan", "reminders", "things"])

/** Whether this page leaves a box out: on Linux the Mac app's, but not the computer's own calendars once the desktop
 * has sent them (Linux/calendars.py: GNOME's and the like). */
export const leftOut = (id: string, onLinux: boolean, calendars: boolean): boolean => onLinux && MAC_ONLY.has(id) && !(id === "mac-calendars" && calendars)

let linux = false

/** This page is Friday for Linux's: in its own window at once; in a browser, once the server has said so (before that
 * the Mac's, as before there was Linux). */
export function useOnLinux(): boolean {
  const said = useStatus().data?.host === "linux" || (typeof window !== "undefined" && "fridayHere" in window)
  useEffect(() => {
    linux = said
  }, [said])
  return said
}

/** For words made outside a component (a toast's): what the last status said. */
export const onLinux = (): boolean => linux

/** For a test: as if the server had said so. */
export function setOnLinux(value: boolean): void {
  linux = value
}

/** "this Mac" on a Mac; "this computer" on Linux. */
export const thisComputer = (onLinux: boolean): string => (onLinux ? "this computer" : "this Mac")

/** Words about the Mac as Friday for Linux says them: "this Mac" and "the Mac" are "this computer", "your Mac" "your
 * computer". */
export function computerWords(text: string, onLinux: boolean = linux): string {
  if (!onLinux) return text
  return text
    .replace(/\byour Mac's Calendar\b/g, "your Google Calendar") // Deputy's way round a link that needs a login
    .replace(/\b([Tt]his|[Yy]our) Mac\b/g, (_, which: string) => `${which} computer`)
    .replace(/\b([Tt])he Mac\b(?! app)/g, (_, t: string) => `${t}his computer`)
}

/** A shortcut as this keyboard has it: ⌘ is Ctrl on Linux, ⌥ Alt, ↩ Enter ("⌥⌘1" → "Ctrl+Alt+1", "⌘-click" →
 * "Ctrl-click"); on a Mac, as written. Friday's keys already take Ctrl for ⌘ (hooks/useKeys.ts). */
export function keyWords(text: string, onLinux: boolean = linux): string {
  if (!onLinux) return text
  return text
    .replace(/⌥⌘/g, "Ctrl+Alt+")
    .replace(/⌘-/g, "Ctrl-")
    .replace(/⌘/g, "Ctrl+")
    .replace(/⌥/g, "Alt+")
    .replace(/⌃/g, "Ctrl+")
    .replace(/⇧/g, "Shift+")
    .replace(/↩/g, "Enter")
}
