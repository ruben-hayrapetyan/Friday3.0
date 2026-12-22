// The page's way to the app around it: the same one the Mac app gives it (webkit.messageHandlers.friday), so the page
// has one bridge, and what this desktop has (`fridayHere`), for Settings. Only Friday's own page and the starting page
// are ever shown, and main.js checks who's asking.
const { contextBridge, ipcRenderer } = require("electron")

contextBridge.exposeInMainWorld("webkit", {
  messageHandlers: { friday: { postMessage: (message) => ipcRenderer.send("friday", message) } },
})
contextBridge.exposeInMainWorld("fridayHere", () => ipcRenderer.invoke("friday:here"))
