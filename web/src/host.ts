// Friday for Linux (H251–H254): Friday's server in the person's own browser, no Mac app around it. The
// server says so in its status (`host: "linux"`, from FRIDAY_APP_HOST: Linux/run.sh); the page then offers nothing
// only the Mac app does, and names keys as a Linux keyboard has them. Read from the server, not the browser, so the
// same page reads the same on any machine (the screen tests' page says "X11" on a Mac and on Linux alike).

import { useEffect } from "react"
import { useQuery } from "@tanstack/react-query"
import { IN_PAGE, IN_THE_APP } from "@/api/wire"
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

/** A Friday inside this page (change 1), with no computer of its own to work with: what it can't do isn't offered. A
 * page may read only its own site, so nothing is connected and no AI asked; closed, it runs nothing and tells nothing. */
const NOT_IN_A_PAGE = new Set(["notifications", "phone", "tokens", "updates", "ai", "bring"])
/** On the iPhone, behind the eye (26 Dec), Settings is your Mac's: what connects your Mac to anything, and what's that
 * computer's own, is there alone. */
const ON_THE_MAC_ALONE = new Set(["integrations", "devices", "phone", "tokens", "shortcuts", "updates", "advanced"])
/** Whether that section of Settings, or question of Setup's, is here. */
export const isHere = (id: string): boolean => (IN_THE_APP ? !ON_THE_MAC_ALONE.has(id) : !IN_PAGE || !NOT_IN_A_PAGE.has(id))

/** Whether your other devices can be in step with this one: in a page always, and with a computer's own Friday once
 * Friday's page is online for them to open (src/friday/devices/where.py). Undefined until it's said. */
export const useCanHaveOthers = (): boolean | undefined => {
  const said = useStatus().data
  return IN_PAGE || (said && said.devices === true)
}

/** Whether an AI can be asked anything from here, once one is chosen. */
export const AI_HERE = !IN_PAGE && !IN_THE_APP

/** What a finger does and a mouse does, for a sentence that says to. */
export const PRESS = IN_THE_APP || globalThis.matchMedia?.("(pointer: coarse)").matches ? "Tap" : "Click"

/** A keyboard with ⌘. */
const APPLE = typeof navigator !== "undefined" && /^(Mac|iP)/.test(navigator.platform)

/** This page is Friday for Linux's: in its own window at once; in a browser, once the server has said so (before that
 * the Mac's, as before there was Linux). One inside a page says it of any device without ⌘, for its keys. */
export function useOnLinux(): boolean {
  const server = useStatus().data?.host === "linux" || (typeof window !== "undefined" && "fridayHere" in window)
  const said = IN_PAGE ? !APPLE : server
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

/** "this Mac" on a Mac; "this computer" on Linux; "this device" in a page, which may be a phone's; "your Mac" on the
 * iPhone, whose pages are your Mac's. */
export const thisComputer = (onLinux: boolean): string => (IN_THE_APP ? "your Mac" : IN_PAGE ? "this device" : onLinux ? "this computer" : "this Mac")

/** Words about the Mac as Friday for Linux says them: "this Mac" and "the Mac" are "this computer", "your Mac" "your
 * computer". */
export function computerWords(text: string, onLinux: boolean = linux): string {
  if (IN_THE_APP) return text.replace(/\bthis Mac\b/g, "your Mac").replace(/\bThis Mac\b/g, "Your Mac")
  if (!onLinux && !IN_PAGE) return text
  const here = IN_PAGE ? "device" : "computer"
  return text
    .replace(/\byour Mac's Calendar\b/g, "your Google Calendar") // Deputy's way round a link that needs a login
    .replace(/\b([Tt]his|[Yy]our) Mac\b/g, (_, which: string) => `${which} ${here}`)
    .replace(/\b([Tt])he Mac\b(?! app)/g, (_, t: string) => `${t}his ${here}`)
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
