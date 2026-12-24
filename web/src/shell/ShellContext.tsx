// What the shell's overlays share: the open pop-up, the selected block, the to-do drawer and the dialogs. Pages
// open them; the shell draws them.

import { createContext, type Dispatch, type ReactNode, type SetStateAction, useCallback, useContext, useMemo, useState } from "react"
import type { Block, Schemas } from "@/api/client"
import { unsaved } from "./eventDraft"
import { drawerOver, type Layout, layoutFor, useWindowWidth } from "./layout"

export type Pop = "shove" | "pace" | null
export type Dialog = "brief" | "changes" | "search" | "triage" | "ways" | "ask" | "setup" | "update" | null
export type View = 1 | 3 | 7 | "month"

/** An event open in the drawer: a new one being drafted (no id) or one being edited. */
export interface EventDraft {
  opened: number // which opening this is (eventDraft.ts): what comes back late is for the one it was asked from
  id: number | null
  title: string
  start: string // local "YYYY-MM-DDTHH:MM"; an all-day event runs from midnight to midnight
  end: string
  allDay: boolean
  color: string | null
  notes: string
  location: string // where it is; "" for nowhere in particular
  every: string | null // a new event's repeat, as `rrule:…`
  seriesId: number | null
  calendar: string | null // the calendar it came from
  saveTo?: string // a new event's calendar (its id, Google's or the Mac's), "" for only Friday; Settings' "New events go to" when unset
  savesToCalendar: boolean // changes here are saved back to it
  calendarRepeat?: boolean // one of a calendar's own repeats: Delete asks whether it goes there too
  auto?: { color: string | null; from: string } // the color it wears with no pigment of its own, and why
  was?: Pick<EventDraft, "title" | "start" | "end" | "allDay" | "alert" | "color" | "notes" | "location"> // a saved event as it's saved: what differs is what you changed
  timed?: { start: string; end: string } // the times it had before All day was switched on, for when it's switched off
  alert?: number | null // minutes before it starts, null for none; a new one's unset is Friday's own (10, or the day before at 9am)
}

/** A break open in its popup (breaks/BreakDialog.tsx): one of yours by id, or a new one, maybe with its days. */
export type BreakEdit = { id: number } | { id?: undefined; start?: string; end?: string; name?: string; pickDays?: boolean } // pickDays: opens on its dates

/** What the calendar shows: the view, and its first day (null follows today). The sidebar's mini month moves it. */
export interface CalendarPlace {
  view: View
  first: string | null
}

/** What Shove asks before it clears a time that holds work: which time, and what would be late. */
export type ShoveAsk = { range: string; list: Schemas["MustDo"][] }

interface Shell {
  today: string
  pop: Pop
  setPop: (pop: Pop) => void
  shoveAsk: ShoveAsk | null // the question Shove opens on, when it was closed before Friday asked it
  setShoveAsk: (ask: ShoveAsk | null) => void
  selected: Block | null
  select: Dispatch<SetStateAction<Block | null>>
  drawer: boolean // the to-do list is showing: an event open takes its place
  setDrawer: (open: boolean) => void
  dialog: Dialog
  setDialog: (dialog: Dialog) => void
  place: CalendarPlace
  setPlace: (place: CalendarPlace) => void
  agendaDay: string | null // the day the sidebar's agenda shows; null is today
  setAgendaDay: (date: string | null) => void
  event: EventDraft | null
  setEvent: Dispatch<SetStateAction<EventDraft | null>>
  closeEvent: (opened: number) => void // that one alone, open or set aside: what comes back late isn't about another
  drawerWidth: number
  setDrawerWidth: (width: number) => void
  way: Schemas["OtherWay"] | null // another way being previewed on the calendar
  setWay: (way: Schemas["OtherWay"] | null) => void
  ask: { text: string; purpose: "anything" | "rule" } | null // what Ask Claude opens with
  askClaude: (text?: string, purpose?: "anything" | "rule") => void
  layout: Layout // for the window's width (shell/layout.ts)
  drawerOver: boolean // the drawer slides over the calendar rather than beside it
  navOpen: boolean // the sidebar, slid over the page in a narrow window
  setNavOpen: (open: boolean) => void
  tour: boolean // the tour of Friday is showing
  setTour: (on: boolean) => void
  help: boolean // the ?'s labels on the page (HelpOverlay.tsx)
  setHelp: (on: boolean) => void
  breakEdit: BreakEdit | null // a break open in its popup
  setBreakEdit: (edit: BreakEdit | null) => void
  setupStep: string | null // Setup opened at one question, to change that answer alone (8 Nov); null for all of it
  openSetup: (step?: string) => void
}

const Ctx = createContext<Shell | null>(null)

// The drawer's width, dragged by its left edge and kept for next time (personal's drawer: 320–760 px).
const WIDTH_KEY = "friday-drawer-width"
const MIN_WIDTH = 320
const MAX_WIDTH = 760

function loadWidth(): number {
  try {
    const saved = Number(localStorage.getItem(WIDTH_KEY))
    return saved >= MIN_WIDTH && saved <= MAX_WIDTH ? saved : 340
  } catch {
    return 340
  }
}

export function ShellProvider({ today, children }: { today: string; children: ReactNode }) {
  const [pop, setPop] = useState<Pop>(null)
  const [shoveAsk, setShoveAsk] = useState<ShoveAsk | null>(null)
  const [selected, select] = useState<Block | null>(null)
  const [dialog, showDialog] = useState<Dialog>(null)
  const [place, showPlace] = useState<CalendarPlace>({ view: 7, first: null })
  const [agendaDay, setAgendaDay] = useState<string | null>(null)
  // Back to today is the sidebar's list too (23 Dec, the audit: it stayed on the day picked before)
  const setPlace = useCallback((next: CalendarPlace) => {
    if (next.first === null) setAgendaDay(null)
    showPlace(next)
  }, [])
  // aside: those you were writing when you asked for the list, the last one last
  const [{ list, event }, setPane] = useState<{ list: boolean; event: EventDraft | null; aside: EventDraft[] }>({ list: false, event: null, aside: [] })
  const setEvent = useCallback<Shell["setEvent"]>((next) => setPane((p) => ({ ...p, event: typeof next === "function" ? next(p.event) : next })), [])
  // The drawer holds one thing: an event opened covers the list, and the list asked for takes the event's place (23
  // Dec, the audit: N, T and the button did nothing you could see). What you were writing is back when it closes, two of
  // them in turn (24 Dec, the audit: with a look at another event meanwhile, it was gone).
  const drawer = list && !event
  const setDrawer = useCallback(
    (open: boolean) =>
      setPane((p) => {
        if (!open) return p.event ? { ...p, list: false } : { list: false, event: p.aside.at(-1) ?? null, aside: p.aside.slice(0, -1) }
        return { list: true, event: null, aside: p.event && unsaved(p.event) ? [...p.aside, p.event] : p.aside }
      }),
    [],
  )
  const closeEvent = useCallback(
    (opened: number) =>
      setPane((p) => {
        const aside = p.aside.filter((e) => e.opened !== opened)
        if (p.event?.opened !== opened) return { ...p, aside }
        return p.list ? { ...p, event: null, aside } : { ...p, event: aside.at(-1) ?? null, aside: aside.slice(0, -1) }
      }),
    [],
  )
  const [way, setWay] = useState<Schemas["OtherWay"] | null>(null)
  const [ask, setAsk] = useState<{ text: string; purpose: "anything" | "rule" } | null>(null)
  const askClaude = useCallback((text = "", purpose: "anything" | "rule" = "anything") => {
    setAsk({ text, purpose })
    showDialog("ask")
  }, [])
  const [drawerWidth, setWidth] = useState(loadWidth)
  const setDrawerWidth = useCallback((width: number) => {
    const kept = Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, width)))
    setWidth(kept)
    try {
      localStorage.setItem(WIDTH_KEY, String(kept))
    } catch {
      // private mode: the width lasts this visit
    }
  }, [])
  const width = useWindowWidth()
  const layout = useMemo(() => layoutFor(width), [width])
  const [navOpen, setNavOpen] = useState(false)
  const [tour, setTour] = useState(false)
  const [help, setHelp] = useState(false)
  const [setupStep, setSetupStep] = useState<string | null>(null)
  const [breakEdit, setBreakEdit] = useState<BreakEdit | null>(null)
  const openSetup = useCallback((step?: string) => {
    setSetupStep(step ?? null)
    showDialog("setup")
  }, [])
  // Setup opened any other way is all of it
  const setDialog = useCallback((next: Dialog) => {
    if (next === "setup") setSetupStep(null)
    showDialog(next)
  }, [])
  const over = drawerOver(layout, drawerWidth)
  const value = useMemo(
    () => ({ today, pop, setPop, shoveAsk, setShoveAsk, selected, select, drawer, setDrawer, dialog, setDialog, place, setPlace, agendaDay, setAgendaDay, event, setEvent, closeEvent, drawerWidth, setDrawerWidth, way, setWay, ask, askClaude, layout, drawerOver: over, navOpen, setNavOpen, tour, setTour, help, setHelp, setupStep, openSetup, breakEdit, setBreakEdit }),
    [today, pop, shoveAsk, selected, drawer, dialog, place, agendaDay, event, drawerWidth, setDrawerWidth, way, ask, askClaude, layout, over, navOpen, tour, help, setupStep, openSetup, breakEdit, setPlace],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useShell(): Shell {
  const value = useContext(Ctx)
  if (!value) throw new Error("useShell outside ShellProvider")
  return value
}
