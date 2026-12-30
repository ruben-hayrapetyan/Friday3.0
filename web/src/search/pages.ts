// The pages Search goes to: its words, where it is, its icon. Every settings page is here (23 Dec, the audit: Breaks,
// Inbox notifications, Tokens, Updates and Advanced weren't; a test holds this list against Settings' own).
import { IN_PAGE } from "@/api/wire"
import { isHere } from "@/host"

const ALL: [string, string, string][] = [
  ["Plan", "/", "calendar-dots"],
  ["To-do", "/todo", "check-square"],
  ["Projects & exams", "/projects", "tree-structure"],
  ["Inbox: what's waiting, how your day went", "/inbox", "tray"],
  ["Insights", "/insights", "chart-line"],
  ["Insights → Sleep", "/insights?tab=sleep", "moon-stars"],
  ["Insights → Meals", "/insights?tab=meals", "fork-knife"],
  ["Rules", "/rules", "sliders-horizontal"],
  ["Appearance", "/settings/appearance", "paint-brush"],
  ["Calendars and categories", "/settings/calendars", "calendar"],
  ["Tags and kinds", "/settings/tags", "tag"],
  ["Schedule", "/settings/schedule", "clock"],
  ["Repeating", "/settings/repeating", "repeat"],
  ["Breaks", "/settings/breaks", "calendar-x"],
  ["Inbox notifications", "/settings/notifications", "bell"],
  IN_PAGE ? ["Back up", "/settings/integrations", "download-simple"] : ["Integrations", "/settings/integrations", "plugs"],
  ["Devices", "/settings/devices", "devices"],
  ["Phone: Friday on your phone", "/settings/phone", "device-mobile"],
  ["Tokens", "/settings/tokens", "key"],
  ["Shortcuts", "/settings/shortcuts", "keyboard"],
  ["Updates", "/settings/updates", "arrow-circle-up"],
  ["Advanced", "/settings/advanced", "brackets-curly"],
]
export const PAGES = ALL.filter(([, to]) => isHere(to.replace("/settings/", "")))
