// Electron, as much of it as main.js asks for, so main.js itself runs in plain Node (desktop.js puts it in place). What
// it would do on the desktop is kept in `did`; the real one is tests/linux/window.sh's, on debian.
import { EventEmitter } from "node:events"

export const did = { menu: [], bar: [], icon: null, notifications: [], dialogs: [], heard: [], loads: [], ended: null, handlers: {}, window: null, tray: null }

class Page extends EventEmitter {
  #url = ""
  getURL = () => this.#url
  setWindowOpenHandler() {}
  async go(url) {
    did.loads.push(url)
    this.emit("did-start-navigation", { isMainFrame: true, isSameDocument: false })
    this.#url = url
    this.emit("did-finish-load")
  }
  reload = () => this.go(this.#url)
  async executeJavaScript(script) {
    const asked = /"friday:host", \{ detail: (.*) \}\)\)$/.exec(script)
    if (asked) did.heard.push(JSON.parse(asked[1]))
    return true // the page has drawn itself
  }
}

export class BrowserWindow extends EventEmitter {
  webContents = new Page()
  shown = false
  constructor() {
    super()
    did.window = this
  }
  maximize() {}
  isMaximized = () => false
  isMinimized = () => false
  isVisible = () => this.shown
  isFocused = () => this.shown
  getNormalBounds = () => ({ x: 0, y: 0, width: 1280, height: 840 })
  show = () => void (this.shown = true)
  hide = () => void (this.shown = false)
  focus() {}
  loadURL = (url) => this.webContents.go(url)
  loadFile = (file, { query } = {}) => this.webContents.go(`file://${file}${query ? `?${new URLSearchParams(query)}` : ""}`)
}

export const app = Object.assign(new EventEmitter(), {
  setName() {},
  setPath() {},
  setDesktopName() {},
  getPath: (what) => `/home/ana/${what}`,
  commandLine: { appendSwitch() {} },
  requestSingleInstanceLock: () => true,
  releaseSingleInstanceLock() {},
  whenReady: async () => {},
  quit: () => void (did.ended = "quit"),
  exit: () => void (did.ended = "exit"),
})

export class Notification extends EventEmitter {
  constructor({ title, body }) {
    super()
    Object.assign(this, { title, body })
  }
  show = () => void did.notifications.push(this)
}

export class Tray extends EventEmitter {
  constructor() {
    super()
    did.tray = this
  }
  setImage() {}
  setToolTip() {}
  setContextMenu = (menu) => void (did.menu = menu)
}

export const Menu = { buildFromTemplate: (items) => items, setApplicationMenu: (menu) => void (did.bar = menu) }
export const dialog = { showMessageBox: async (...asked) => (did.dialogs.push(asked.at(-1)), { response: 0 }) }
export const globalShortcut = { register: () => true, unregisterAll() {} }
export const ipcMain = Object.assign(new EventEmitter(), { handle: (name, answer) => void (did.handlers[name] = answer) })
export const nativeImage = {
  createEmpty: () => ({ addRepresentation() {} }),
  createFromPath: () => ({ resize: () => ({}) }),
  createFromBitmap: (pixels) => (did.icon = pixels.toString("base64"), { toPNG: () => pixels }),
}
export const nativeTheme = Object.assign(new EventEmitter(), { shouldUseDarkColors: false })
const SCREEN = { workArea: { x: 0, y: 0, width: 1920, height: 1080 } }
export const screen = { getAllDisplays: () => [SCREEN], getPrimaryDisplay: () => SCREEN }
export const session = {
  defaultSession: Object.assign(new EventEmitter(), { setPermissionRequestHandler() {}, setPermissionCheckHandler() {} }),
}
export const shell = { openExternal: async () => {} }
