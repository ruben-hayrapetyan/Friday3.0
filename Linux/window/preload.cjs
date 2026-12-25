// The page's way to the app around it: the same one the Mac app gives it (webkit.messageHandlers.friday), so the page
// has one bridge, and what this desktop has (`fridayHere`), for Settings. Only Friday's own page and the starting page
// are ever shown, and main.js checks who's asking.
const { contextBridge, ipcRenderer } = require("electron")

contextBridge.exposeInMainWorld("webkit", {
  messageHandlers: { friday: { postMessage: (message) => ipcRenderer.send("friday", message) } },
})
contextBridge.exposeInMainWorld("fridayHere", () => ipcRenderer.invoke("friday:here"))

// Friday on another port than last time: how this window looked goes back before the page starts (keeps.js)
if (location.protocol === "http:") {
  try {
    const back = ipcRenderer.sendSync("friday:window")
    if (back) {
      const mine = new RegExp(back.mine)
      for (const name of Object.keys(localStorage)) if (mine.test(name) && !(name in back.kept)) localStorage.removeItem(name)
      for (const [name, value] of Object.entries(back.kept)) localStorage.setItem(name, value)
    }
  } catch {
    // no storage, or a window that's ending: the page opens as it comes
  }
}
