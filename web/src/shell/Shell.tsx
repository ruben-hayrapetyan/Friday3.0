// The app's frame (v22): sidebar and page, the Now dock, and the overlays any page can open. Desktop only for now
// (your call, M11): it needs about 1100 px.

import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { Navigate, Route, Routes, useLocation, useNavigate, useParams, useSearchParams } from "react-router"
import { DragProvider } from "@/components/calendar/useDrag"
import { SelectionMenu } from "@/components/calendar/SelectionMenu"
import { AskClaudeDialog } from "@/dialogs/AskClaude"
import { BriefDialog, ChangesDialog, TriageDialog } from "@/dialogs/Dialogs"
import { useDecisionsTitle } from "@/inbox/Decisions"
import { FirstMinute } from "@/dialogs/FirstMinute"
import { SetupDialog } from "@/dialogs/Setup"
import { useToast } from "@/components/Toasts"
import { runUpdateAct } from "@/updates/updates"
import { AI_HERE } from "@/host"
import { useNow, useStatus } from "@/hooks/queries"
import { runCommand, undoLast } from "@/hooks/useCommand"
import { type Selection, useDrop } from "@/hooks/useDrop"
import { useKeys } from "@/hooks/useKeys"
import { Dock } from "@/now/Dock"
import { BlockPopover } from "@/plan/BlockPopover"
import { OtherWaysDialog, WayBanner } from "@/plan/OtherWays"
import { PlanPage } from "@/plan/PlanPage"
import { PacePop } from "@/pops/PacePop"
import { markShoved } from "@/pops/shoved"
import { ShovePop } from "@/pops/ShovePop"
import { MealsSleep } from "@/phone/MealsSleep"
import { MorePage } from "@/phone/MorePage"
import { Tabs } from "@/phone/Tabs"
import { InboxPage } from "@/inbox/InboxPage"
import { InsightsPage } from "@/insights/InsightsPage"
import { BodyPage } from "@/body/BodyPage"
import { ProjectsV2Page } from "@/projects-v2/ProjectsV2Page"
import { NapAsk } from "@/now/NapAsk"
import { ReplanStatus } from "@/shell/ReplanStatus"
import { RulesPage } from "@/rules/RulesPage"
import { SettingsPage } from "@/settings/SettingsPage"
import { Search } from "@/search/Search"
import { Drawer, DrawerFrame } from "@/todo/Drawer"
import { useWhatIf, whatIf } from "@/whatif/store"
import { WhatIfPanel } from "@/whatif/WhatIfPanel"
import { unsaved } from "./eventDraft"
import { draftAt, EventPane } from "./EventPane"
import { TodoPage } from "@/todo/TodoPage"
import { nextHour, placeAfter, useHost } from "./host"
import { SIDEBAR } from "./layout"
import { useOpening } from "./opening"
import { useShell } from "./ShellContext"
import { HelpOverlay } from "./HelpOverlay"
import { ProTip } from "./ProTip"
import { FirstTour, Tour } from "./Tour"
import { UpdateDialogs } from "@/updates/UpdateDialogs"
import { Icon } from "@/components/fr/controls"
import { nowMin } from "@/hooks/useClock"
import { Sidebar } from "./Sidebar"
import { SlidOut } from "./SlidOut"
import { closes, type Opener, wasInFront } from "./toggles"
import { ErrorBoundary } from "@/components/ErrorBoundary"
import { BreakDialog } from "@/breaks/BreakDialog"
import { focusAdd } from "@/todo/focusAdd"
import { SpanOffer } from "@/breaks/daySpan"

export function Shell() {
  const { today, pop, setPop, dialog, setDialog, drawer, event, layout, drawerOver, drawerWidth, navOpen, setNavOpen, tour, help, setupStep, breakEdit, setBreakEdit } = useShell()
  const client = useQueryClient()
  const toast = useToast()
  const shove = async (range: string) => {
    const out = await runCommand(client, toast, "shove", { range }, { label: (o) => o.result.message ?? "Shoved" })
    if (out?.result.created?.length) markShoved(out.result.created) // the time glows where it was taken back
  }
  const [selection, setSelection] = useState<Selection | null>(null)
  const onDrop = useDrop(setSelection)
  const location = useLocation()
  useShellKeys()
  useHostActions()
  useTriageLink()
  useDecisionsTitle()
  const { setupDone, toured, briefDecided, onUpdates } = useOpening()
  useEffect(() => setNavOpen(false), [location.pathname, setNavOpen]) // a page picked from the slid-out sidebar
  const narrow = layout.mode === "narrow"
  const { phone } = layout
  const inPage = import.meta.env.MODE === "page" // no server: Friday runs in the page itself (page/start.ts)
  const w = useWhatIf()
  const trying = w.on && w.panel // What if's changes, in the drawer's place (whatif/WhatIfPanel.tsx)
  const drawerSpace = (drawer || event || trying) && location.pathname === "/" && !drawerOver ? drawerWidth + 12 : 0
  const vars = { "--fr-side": `${layout.side}px`, "--fr-drawer": `${drawerSpace}px`, "--fr-head-inset": narrow && !phone ? "56px" : "12px" } as React.CSSProperties
  return (
    <DragProvider onDrop={onDrop}>
      <div data-layout={layout.mode} data-tight={layout.tight || undefined} data-phone={phone || undefined} style={{ ...vars, height: "100dvh", display: "grid", gridTemplateColumns: narrow ? "minmax(0,1fr)" : `${layout.side}px minmax(0,1fr)`, background: "var(--fr-backdrop)", color: "var(--color-text)", overflow: "hidden", position: "relative" }}>
        {!narrow && <Sidebar rail={layout.mode === "rail"} />}
        {narrow && !phone && (
          <button className="btn btn-icon btn-ghost" data-tour="menu" onClick={() => setNavOpen(true)} aria-label="Menu" style={{ position: "absolute", left: 10, top: 14, zIndex: 9, width: 34, height: 34 }}>
            <Icon name="list" size={20} />
          </button>
        )}
        {narrow && !phone && navOpen && (
          <SlidOut width={`min(${SIDEBAR + 32}px, 86vw)`} onClose={() => setNavOpen(false)}>
            <Sidebar onClose={() => setNavOpen(false)} />
          </SlidOut>
        )}
        <main style={{ display: "grid", gridTemplateRows: "minmax(60px, auto) minmax(0,1fr)", minHeight: 0, minWidth: 0 }}>
          <ErrorBoundary resetKey={location.pathname}>
          <Routes>
            <Route path="/" element={<PlanPage />} />
            <Route path="/todo" element={<TodoPage />} />
            <Route path="/projects" element={<ProjectsV2Page />} />
            {/* the layout tried beside the old page until 0.5.0, which it replaced: its links still open it */}
            <Route path="/projects-v2" element={<Navigate to={`/projects${location.search}`} replace />} />
            <Route path="/exams" element={<Navigate to="/projects" replace />} />
            {/* Review, Your day and Check your tasks are messages in the Inbox now (29 Oct): old links and the Mac
                app's menu still get there */}
            <Route path="/review" element={<Navigate to="/inbox" replace />} />
            <Route path="/inbox" element={<InboxPage />} />
            <Route path="/inbox/day" element={<Navigate to="/inbox" replace />} />
            <Route path="/inbox/check" element={<Navigate to="/inbox" replace />} />
            <Route path="/insights" element={<InsightsPage />} />
            <Route path="/body" element={phone ? <MealsSleep /> : <BodyPage />} />
            <Route path="/more" element={<MorePage />} />
            <Route path="/rules" element={<RulesPage />} />
            <Route path="/settings/:section?" element={<SettingsPage />} />
            <Route path="/join/:words" element={<Scanned />} />
            {/* the Rules lab is gone (15 Nov): an old link to it opens Rules */}
            <Route path="/lab/*" element={<Navigate to="/rules" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </ErrorBoundary>
        </main>
        {event && location.pathname === "/" ? (
          <DrawerFrame>
            <EventPane key={event.opened} draft={event} />
          </DrawerFrame>
        ) : drawer && location.pathname === "/" ? (
          <Drawer />
        ) : (
          trying &&
          location.pathname === "/" && (
            <DrawerFrame>
              <WhatIfPanel />
            </DrawerFrame>
          )
        )}
        {!location.pathname.startsWith("/settings") && !(drawerOver && (drawer || event || trying) && location.pathname === "/") && <Dock />}
        {phone && <Tabs />}
        <NapAsk />
        <ReplanStatus />
        <BlockPopover />
        {location.pathname === "/" && <WayBanner />}
        {pop && <div onClick={() => setPop(null)} style={{ position: "absolute", inset: 0, zIndex: 9 }} />}
        {pop === "shove" && <ShovePop />}
        {pop === "pace" && <PacePop />}
      </div>
      {selection && <SelectionMenu selection={selection} today={today} onShove={(range) => (setSelection(null), shove(range))} onClose={() => setSelection(null)} />}
      {dialog === "triage" && <TriageDialog onClose={() => setDialog(null)} />}
      {dialog === "brief" && <BriefDialog onClose={() => setDialog(null)} />}
      {dialog === "changes" && <ChangesDialog onClose={() => setDialog(null)} />}
      {dialog === "search" && <Search />}
      {dialog === "ways" && <OtherWaysDialog onClose={() => setDialog(null)} />}
      {dialog === "ask" && <AskClaudeDialog onClose={() => setDialog(null)} />}
      {/* one answer alone, unless Setup was never done (12 Nov: picked before Setup's state had loaded, the whole walk
          opened instead, and stayed) */}
      {/* where Friday runs in the page, the first time is one box in place of the walk (change 1) */}
      {dialog === "setup" && setupDone === false && inPage && <FirstMinute onClose={() => setDialog(null)} />}
      {dialog === "setup" && !(setupDone === false && inPage) && <SetupDialog only={setupDone === false ? null : setupStep} onClose={() => setDialog(null)} />}
      {breakEdit && <BreakDialog edit={breakEdit} onClose={() => setBreakEdit(null)} />}
      <SpanOffer />
      <UpdateDialogs onShown={onUpdates} />
      {tour && dialog !== "setup" && <Tour />}
      <ProTip />
      {help && !tour && <HelpOverlay />}
      <FirstTour ready={setupDone === true && dialog === null && briefDecided === today} toured={toured} />
    </DragProvider>
  )
}

/** Keys that work on every page: search, shove, pace, the timer, undo, a new to-do, Escape. */
/** A code scanned off another of your devices: its nine words, typed for you in Settings → Devices, or in the first
 * minute, which stands over it on a device that's new. They're in no address after that. */
const Scanned = () => <Navigate to="/settings/devices" state={{ words: useParams().words?.replaceAll("-", " ") }} replace />

function useShellKeys() {
  const { setPop, setDialog, select, setDrawer, drawer, pop, dialog, event } = useShell()
  const opened = { dialog, pop, newEvent: event?.id === null }
  const client = useQueryClient()
  const toast = useToast()
  const navigate = useNavigate()
  const location = useLocation()
  const now = useNow().data
  const running = useStatus().data?.timer
  useKeys({
    // Each again closes what it opened (shell/toggles.ts): the page has the key, so Friday is in front.
    palette: () => setDialog(closes("search", opened, true) ? null : "search"),
    shove: () => setPop(closes("shove", opened, true) ? null : "shove"),
    pace: () => setPop(closes("pace", opened, true) ? null : "pace"),
    // While trying, ⌘Z takes back the last change you tried, never one of your real ones.
    undo: () => (whatIf.get().on && location.pathname === "/" ? whatIf.undoLast() : undoLast(client, toast)),
    drawer: () => setDrawer(!drawer),
    quickAdd: () => (location.pathname === "/" ? setDrawer(true) : navigate("/todo"), focusAdd()),
    timer: () => {
      if (running) runCommand(client, toast, "stop", { id: running.item_id }) // the one the bar shows, not the newest (23 Dec, the audit)
      else if (now?.current && !now.current.fixed) runCommand(client, toast, "start", { id: now.current.item_id })
    },
  })
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPop(null)
        select(null)
      }
    }
    window.addEventListener("keydown", press)
    return () => window.removeEventListener("keydown", press)
  }, [setPop, select, setDrawer, drawer])
}

/** The Mac app's menus and hotkeys. The calendar's actions bring you to the calendar first. */
export function useHostActions() {
  const { today, place, setPlace, setPop, setDialog, setDrawer, drawer, setEvent, askClaude, setTour, pop, dialog, event, layout } = useShell()
  // A menu's shortcut or a hotkey again closes what it opened, when Friday was already in front (shell/toggles.ts).
  const again = (opener: Opener) => closes(opener, { dialog, pop, newEvent: event?.id === null }, wasInFront())
  const navigate = useNavigate()
  const client = useQueryClient()
  const toast = useToast()
  const location = useLocation()
  const toPlan = () => location.pathname !== "/" && navigate("/")
  const join = (invite = "") => runUpdateAct(client, toast, "update_test_invite", { invite }) // a refused one says why
  useHost((request) => {
    // Setup first: nothing takes its place (the audit, 31 Oct). What a link brought is still answered (24 Dec, the audit:
    // an invite's Join was dropped without a word, and a to-do Friday refused never said why).
    if (dialog === "setup" && request.action !== "setup") {
      if (request.action === "newTodo" && request.why) toast({ message: request.why, tone: "error" })
      if (request.action === "join") void join(request.argument).then((joined) => joined && toast({ message: "You’re a test user: Friday gets their versions from now on" }))
      return
    }
    const moved = placeAfter(request, place, today, layout.weekFits)
    if (moved) return (toPlan(), setPlace(moved))
    switch (request.action) {
      case "newEvent":
        // from another page it isn't on screen, so there's nothing to close; what you were writing there is kept (24
        // Dec, the audit: it was thrown away, and nothing showed)
        if (location.pathname === "/" && again("newEvent")) return setEvent(null)
        toPlan()
        return setEvent((now) => (now?.id === null && unsaved(now) ? now : draftAt(nextHour(nowMin()))))
      case "newTodo":
        if (request.why) toast({ message: request.why, tone: "error" })
        return location.pathname === "/" ? setDrawer(true) : navigate("/todo"), focusAdd(request.argument)
      case "search":
        return setDialog(again("search") ? null : "search")
      case "ask":
        if (!AI_HERE) return
        return again("ask") ? setDialog(null) : askClaude()
      case "drawer":
        toPlan()
        return setDrawer(request.argument === "open" || location.pathname !== "/" || !drawer) // from another page, to see it
      case "go":
        return navigate(request.argument ?? "/")
      case "ways":
        toPlan()
        return setDialog("ways")
      case "shove":
      case "pace":
        if (again(request.action)) return setPop(null)
        toPlan()
        return setPop(request.action)
      case "brief":
      case "triage":
        return setDialog(request.action)
      case "tour":
        return setTour(true)
      case "setup":
        return setDialog("setup")
      case "join":
        navigate("/settings/updates") // an invite opened from its link (H233): joined here, and shown there
        return void join(request.argument)
    }
  })
}

/** A link to the app at /?triage opens the options for late work. */
function useTriageLink() {
  const { setDialog } = useShell()
  const [params, setParams] = useSearchParams()
  useEffect(() => {
    if (params.has("triage")) {
      setDialog("triage")
      setParams({}, { replace: true })
    }
  }, [params, setParams, setDialog])
}

