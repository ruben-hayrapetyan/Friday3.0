// "Add a to-do" (N, the app's New to-do…, friday://new) puts the cursor in the add box, so what you type next is the
// to-do (22 Dec, on a real Ubuntu: the list opened, and the words ran as shortcuts).

export const ADD_BOX = "data-add-todo"
const WAIT_MS = 2000 // for the list or the To-do page to be drawn

let asked = 0

/** The cursor in the page's add box, as soon as it's there: the one for anything, where each kind or tag has its own.
 * With `text`, those words in it, unless you're typing something of your own there. */
export function focusAdd(text?: string): void {
  const mine = ++asked
  const until = performance.now() + WAIT_MS
  const look = () => {
    if (mine !== asked) return // asked again since
    const box = document.querySelector<HTMLInputElement>(`[${ADD_BOX}]`)
    if (box) {
      box.focus()
      if (text && !box.value) typeIn(box, text)
    } else if (performance.now() < until) requestAnimationFrame(look)
  }
  requestAnimationFrame(look) // after what's opening it is drawn
}

/** Words put in a box as if typed: React keeps a box's text itself and hears only its input event. */
function typeIn(box: HTMLInputElement, text: string): void {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(box, text)
  box.dispatchEvent(new Event("input", { bubbles: true }))
}
