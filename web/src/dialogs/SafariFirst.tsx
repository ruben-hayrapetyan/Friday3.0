// Safari forgets what a site keeps once you haven't opened it for 7 days, and an app on the Home Screen starts empty
// rather than with what you typed in Safari (drawn 26 Dec). So Friday says it first, before you type anything; on a Mac,
// Friday for Mac keeps your week for good, so that's what it offers.
import { H, Icon } from "@/components/fr/controls"
import { thisDevice } from "@/devices/thisDevice"

const SITE = "https://friday-scheduler.com/"

/** Which of the two is to be said here: none in another browser, nor from the Home Screen or the Dock. */
export function safariHere(): "phone" | "mac" | null {
  const agent = navigator.userAgent
  const own = (navigator as { standalone?: boolean }).standalone || globalThis.matchMedia?.("(display-mode: standalone)").matches
  if (own || !/Version\/\S+ .*Safari\//.test(agent) || /Chrome|Android/.test(agent)) return null
  const { name } = thisDevice()
  return name === "Mac" ? "mac" : /^iP/.test(name) ? "phone" : null
}

/** In place of the box. `joining`: a code was scanned, which opens Safari, so its words are for the Home Screen's. */
export function HomeScreenFirst({ joining, onGoOn }: { joining: boolean; onGoOn: () => void }) {
  return (
    <div className="fm-in fm-join">
      <H size={26} id="fm-title">
        Put Friday on your Home Screen first
      </H>
      <span>Safari forgets a page you haven't opened for 7 days. On the Home Screen, your week stays.</span>
      <ol className="fm-steps">
        <li>
          <Icon name="export" size={20} />
          Press Share
        </li>
        <li>
          <Icon name="plus-square" size={20} />
          Then Add to Home Screen
        </li>
        {joining && (
          <li>
            <Icon name="devices" size={20} />
            Open it there, and type the nine words
          </li>
        )}
      </ol>
      <button type="button" className="btn btn-ghost" onClick={onGoOn}>
        Go on in Safari
      </button>
    </div>
  )
}

/** Over the box. */
export const ForMac = ({ onGoOn }: { onGoOn: () => void }) => (
  <div className="fm-mac">
    <span>
      <b>Safari forgets a page you haven't opened for 7 days.</b> Friday for Mac keeps your week, and shows your calendars and reminders too.
    </span>
    <span className="fm-mac-go">
      <a className="btn btn-secondary" href={SITE} target="_blank" rel="noreferrer">
        Get Friday for Mac
      </a>
      <button type="button" className="btn btn-ghost" onClick={onGoOn}>
        Go on in Safari
      </button>
    </span>
  </div>
)
