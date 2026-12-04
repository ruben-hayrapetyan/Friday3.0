"""The walk's machinery (tests/walk/): a sample person's Friday served from a folder of its own, a browser (headless
Chrome through Selenium, and headless WebKit, what the Mac app draws with, through Playwright), and the steps a person
takes on a page.

What the checks look for is in checks.js, run in the page; what to visit and press is in test_walk.py.
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.actions.action_builder import ActionBuilder
from selenium.webdriver.common.keys import Keys

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CHECKS = (HERE / "checks.js").read_text()
DETECT = (REPO / "web/scripts/overflow-detect.js").read_text()
SIZES = {1440: (1440, 900), 390: (390, 844)}

# In the page: until nothing has changed for a quarter second (data in, animations done), at most two and a half
# seconds; the same rule as the layout check's (web/scripts/browser.mjs SETTLE).
SETTLE = """
const done = arguments[arguments.length - 1]
let last = performance.now()
const seen = new MutationObserver(() => (last = performance.now()))
seen.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true })
const started = performance.now()
const check = () => {
  const now = performance.now()
  const quiet = now - last > 250 && document.fonts.status === "loaded"
  if (quiet || now - started > 2500) return seen.disconnect(), done(true)
  setTimeout(check, 60)
}
setTimeout(check, 120)
"""


UNREGISTER = """
const done = arguments[arguments.length - 1]
if (!navigator.serviceWorker) return done(0)
navigator.serviceWorker.getRegistrations().then((all) => Promise.all(all.map((r) => r.unregister()))).then(
  (gone) => done(gone.length),
  () => done(-1),
)
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def profiles() -> dict[str, tuple[str, str]]:
    """Every sample person (friday/sim/profiles.py): key -> (kind, "fresh" or "lived")."""
    cmd = ["uv", "run", "--quiet", "python", "-m", "friday.sim.profiles", "list"]
    out = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, check=True).stdout
    found = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            found[parts[0]] = (parts[1], parts[2])
    return found


@dataclass
class Sample:
    """One sample person's Friday, served on a port of its own from a folder that's deleted after."""

    case: str
    lived: bool
    base: str = ""
    folder: str = ""
    process: subprocess.Popen | None = None

    def start(self, timeout: float = 900) -> Sample:
        self.folder = tempfile.mkdtemp(prefix=f"friday-walk-{self.case}-")
        port = free_port()
        self.base = f"http://127.0.0.1:{port}"
        dist = os.environ.get("FRIDAY_WEB_DIST", str(REPO / "web/dist"))
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        env |= {"FRIDAY_CHAINS": "3", "FRIDAY_FIXED_EFFORT": "1", "FRIDAY_WEB_DIST": dist}
        cmd = ["uv", "run", "--quiet", "fridayd", "--data-dir", self.folder, "demo"]
        cmd += ["--case", self.case, "--port", str(port)]
        if self.lived:
            cmd.append("--ready")
        if shutil.which("taskpolicy"):
            # the Mac: at background priority, on the efficiency cores, so your own Friday keeps the machine (3 Dec: a
            # walk's sample solving beside your Friday's replan had the Mac at a load of 68)
            cmd = ["taskpolicy", "-b", *cmd]
        # a process group of its own, ended whole: uv runs Python, which runs solver workers
        self.process = subprocess.Popen(
            cmd, cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True
        )
        until = time.time() + timeout
        while True:
            if self.process.poll() is not None:
                said = self.process.stderr.read().decode()[-2000:]
                raise RuntimeError(f"fridayd demo --case {self.case} stopped: {said}")
            if time.time() > until:
                self.stop()
                raise RuntimeError(f"fridayd demo --case {self.case} didn't answer in {timeout:.0f} s")
            try:
                urllib.request.urlopen(f"{self.base}/api/q/status", timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        # through the terms and Setup, offered the tour: the pages themselves open (as the screen tests' sample)
        terms = self.get("terms")
        if terms.get("needed"):
            self.post("terms_accept", {"version": terms["version"]})
        setup = self.get("setup")
        if not setup.get("done"):
            self.post("setup_save", {**setup["answers"], "brief": False})
        self.post("tour_offered", {})
        self.quiet()
        return self

    def quiet(self, timeout: float = 300) -> None:
        """Until the plan is the latest (plan_generation caught up with generation) for two looks a second apart: a
        sample just built replans for a while, and a page walked meanwhile changes under the walk (3 Dec: blocks gone
        between two looks, a load taking 56 s)."""
        until, calm = time.time() + timeout, 0
        while time.time() < until and calm < 2:
            status = self.get("status")
            calm = calm + 1 if status.get("plan_generation") == status.get("generation") else 0
            time.sleep(1)

    def get(self, query: str) -> dict:
        with urllib.request.urlopen(f"{self.base}/api/q/{query}", timeout=30) as r:
            return json.load(r)

    def post(self, command: str, body: dict) -> dict:
        req = urllib.request.Request(
            f"{self.base}/api/c/{command}",
            data=json.dumps(body).encode(),
            headers={"content-type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
                self.process.wait(timeout=15)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                os.killpg(self.process.pid, signal.SIGKILL)
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)


def open_browser(name: str) -> webdriver.Remote | WebKit:
    """Headless Chrome, or headless WebKit (4 Dec, the user: Safari's walk "keeps popping to the front of my screen";
    Safari can't run hidden, so WebKit comes from Playwright: the engine the Mac app draws with, no window, nothing to
    turn on in Safari). WebKit needs, once: `uv run playwright install webkit`."""
    if name == "chrome":
        options = webdriver.ChromeOptions()
        # headless unless you'd like to watch (FRIDAY_WALK_HEADED=1): a window of its own that takes the screen and
        # the focus while it runs (4 Dec, the user: "why don't i see the selenium test running")
        if not os.environ.get("FRIDAY_WALK_HEADED"):
            options.add_argument("--headless=new")
        options.add_argument("--force-device-scale-factor=1")
        options.add_argument("--hide-scrollbars")
        driver = webdriver.Chrome(options=options)
        # the page talks to the server directly, not through the app's service worker (see Walker.go)
        driver.execute_cdp_cmd("Network.enable", {})
        driver.execute_cdp_cmd("Network.setBypassServiceWorker", {"bypass": True})
        return driver
    if name == "webkit":
        return WebKit.open()
    raise ValueError(f"no browser called {name}")


# Selenium's way of running a script in the page (a function's body, given `arguments`), in Playwright's evaluate
RUN = "([body, args]) => new Function(body).apply(window, args)"
RUN_ASYNC = "([body, args]) => new Promise((done) => new Function(body).apply(window, [...args, done]))"
KEYS = {"Escape": "Escape", "Enter": "Enter"}


class Found:
    """An element a script handed back, as Selenium's: pressed with the browser's own pointer by .click()."""

    def __init__(self, handle) -> None:
        self.handle = handle

    def click(self) -> None:
        with webkit_errors():
            self.handle.click(timeout=5000)


@contextmanager
def webkit_errors():
    """Playwright's errors as Selenium's, so the walk says "the browser stopped answering" either way."""
    from playwright.sync_api import Error

    try:
        yield
    except Error as e:
        raise WebDriverException(str(e).splitlines()[0]) from e


_PLAYWRIGHT = None  # Playwright itself, started once and stopped as Python ends


class WebKit:
    """Headless WebKit (Playwright) answering the few Selenium calls the walk makes: get, execute_script and its async
    form (a function's body with `arguments`, an element handed back as one that can be pressed), set_window_rect (the
    page's own size: no window frame), save_screenshot, quit; and press and click_at for keys and the pointer."""

    name = "webkit"

    def __init__(self, browser, page, headless: bool) -> None:
        self.browser, self.page, self.headless = browser, page, headless

    @classmethod
    def open(cls) -> WebKit:
        global _PLAYWRIGHT  # noqa: PLW0603 (one a thread: a second's start fails inside the first's loop)
        from playwright.sync_api import sync_playwright

        if _PLAYWRIGHT is None:
            _PLAYWRIGHT = sync_playwright().start()
            atexit.register(_PLAYWRIGHT.stop)
        headless = not os.environ.get("FRIDAY_WALK_HEADED")
        try:
            browser = _PLAYWRIGHT.webkit.launch(headless=headless)
        except Exception as e:
            raise WebDriverException(f"WebKit didn't start (once: uv run playwright install webkit): {e}") from e
        # the app's service worker kept out, as Chrome's is (see Walker.go); scripts run whatever the page's own rules
        context = browser.new_context(service_workers="block", bypass_csp=True, device_scale_factor=1)
        return cls(browser, context.new_page(), headless)

    @property
    def current_url(self) -> str:
        return self.page.url

    def get(self, url: str) -> None:
        with webkit_errors():
            self.page.goto(url, wait_until="load")

    def execute_script(self, body: str, *args):
        with webkit_errors():
            handle = self.page.evaluate_handle(RUN, [body, [a.handle if isinstance(a, Found) else a for a in args]])
            element = handle.as_element()
            return Found(element) if element else handle.json_value()

    def execute_async_script(self, body: str, *args):
        with webkit_errors():
            return self.page.evaluate(RUN_ASYNC, [body, list(args)])

    def set_window_rect(self, width: int, height: int) -> None:
        self.page.set_viewport_size({"width": width, "height": height})

    def save_screenshot(self, path: str) -> None:
        with webkit_errors():
            self.page.screenshot(path=path)

    def press(self, key: str, *, meta: bool = False) -> None:
        with webkit_errors():
            self.page.keyboard.press(("Meta+" if meta else "") + KEYS.get(key, key))

    def click_at(self, x: int, y: int, *, meta: bool = False) -> None:
        with webkit_errors():
            if meta:
                self.page.keyboard.down("Meta")
            try:
                self.page.mouse.click(x, y)
            finally:
                if meta:
                    self.page.keyboard.up("Meta")

    def quit(self) -> None:
        self.browser.close()


@dataclass
class Walker:
    """A browser on a sample, at one window size, noting each problem it meets with the state it was in."""

    driver: webdriver.Remote | WebKit
    base: str
    width: int
    shots: Path | None = None
    problems: list[str] = field(default_factory=list)
    layout: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # what couldn't be checked, and why: said, never passed over
    loads: int = 0
    where: str = ""

    def size(self) -> tuple[int, int]:
        """Sets the window so the page is `width` wide (a window's frame and bars are added); returns what it got."""
        w, h = SIZES.get(self.width, (self.width, 900))
        if self.driver.name == "chrome":
            # Chrome: the page's own width, as the layout check sets it (a window can't be narrower than ~500px)
            metrics = {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False}
            self.driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", metrics)
            self.driver.get("about:blank")
            return tuple(self.driver.execute_script("return [innerWidth, innerHeight]"))
        self.driver.set_window_rect(width=w, height=h)
        inner = self.driver.execute_script("return [innerWidth, innerHeight]")
        self.driver.set_window_rect(width=w + (w - inner[0]), height=h + (h - inner[1]))
        return tuple(self.driver.execute_script("return [innerWidth, innerHeight]"))

    def ready(self, selector: str, timeout: float = 15) -> bool:
        """Until the page shows `selector` (its data in: WebKit answers later than Chrome, and a page waiting on the
        server sits still long enough to look settled, 4 Dec: the To-do page counted 0 rows, 19 a second later)."""
        until = time.time() + timeout
        while time.time() < until:
            if self.driver.execute_script("return document.querySelectorAll(arguments[0]).length", selector):
                self.settle()
                return True
            time.sleep(0.2)
        return False

    def go(self, route: str, keys: str = "") -> None:
        """A fresh load of `route`, with nothing kept from the last state (the view picked, a panel left open)."""
        self.loads += 1
        self.where = route + (f" ({keys})" if keys else "")
        if self.driver.current_url.startswith(self.base):
            # the app's service worker keeps fetching what a page left behind, and a browser lets six requests at a
            # time go to one server: five loads on, a page's own questions waited behind them and the calendar drew
            # no block (3 Dec). Chrome and WebKit go around it (open_browser); taken away here too, whichever browser.
            self.driver.execute_async_script(UNREGISTER)
            self.driver.execute_script("localStorage.clear(); sessionStorage.clear()")
        # the last page's questions to the server stop here, not left running (web/scripts/browser.mjs go())
        self.driver.get("about:blank")
        self.driver.get(f"{self.base}/?walk={self.loads}#{route}")
        for _ in range(80):
            if self.driver.execute_script("return document.readyState") == "complete":
                break
            time.sleep(0.1)
        self.settle()
        # the page drawn from the latest plan: "Replanning…" gone (shell/ReplanStatus.tsx), at most a minute
        for _ in range(240):
            if not self.driver.execute_script("return document.body.innerText.includes('Replanning…')"):
                break
            time.sleep(0.25)
        self.settle()
        self.call("listen")
        for k in keys:
            self.key(k)

    def settle(self) -> None:
        self.driver.execute_async_script(SETTLE)

    def call(self, check: str, *args):
        """A check from checks.js, sent again whenever the page is new."""
        send = f"if (!window.__walk) window.__walk = {CHECKS};"
        return self.driver.execute_script(f"{send} return window.__walk.{check}(...arguments)", *args)

    def key(self, key: str, *, meta: bool = False) -> None:
        if isinstance(self.driver, WebKit):
            self.driver.press(key, meta=meta)
            return self.settle()
        chain = ActionChains(self.driver)
        if meta:
            chain.key_down(Keys.COMMAND)
        chain.send_keys({"Escape": Keys.ESCAPE, "Enter": Keys.ENTER}.get(key, key))
        if meta:
            chain.key_up(Keys.COMMAND)
        chain.perform()
        self.settle()

    def click_at(self, x: int, y: int, *, meta: bool = False) -> None:
        """A real press at a point of the window (the browser's own pointer, not a script's click)."""
        if isinstance(self.driver, WebKit):
            self.driver.click_at(x, y, meta=meta)
            return self.settle()
        if meta:
            ActionChains(self.driver).key_down(Keys.COMMAND).perform()  # held until let go below
        builder = ActionBuilder(self.driver)
        builder.pointer_action.move_to_location(x, y)
        builder.pointer_action.click()
        builder.perform()
        if meta:
            ActionChains(self.driver).key_up(Keys.COMMAND).perform()
        self.settle()

    def click_named(self, *names: str) -> bool:
        """Presses the first showing button, link or menu item with one of these names (its words or aria-label)."""
        el = self.call("named", list(names))
        if el is None:
            return False
        try:
            el.click()
        except WebDriverException:
            self.driver.execute_script("arguments[0].click()", el)
        self.settle()
        return True

    def note(self, said: str) -> None:
        self.notes.append(f"{self.width}px {self.where}: {said}")

    def problem(self, said: str) -> None:
        self.problems.append(f"{self.width}px {self.where}: {said}")
        self.shot(said)

    def look(self, label: str) -> None:
        """The layout check's own rules on this state (web/scripts/overflow-detect.js), and the page's errors."""
        for f in self.driver.execute_script(f"return {DETECT}") or []:
            said = f'{f["kind"]} {f["by"]} at {f["where"]} "{f["text"][:60]}"'
            self.layout.append(f"{self.width}px {self.where} {label}: {said}")
        for e in self.call("errors") or []:
            self.problem(f"{label}: error in the page: {e}")
        self.shot(label, always=True)

    def shot(self, label: str, *, always: bool = False) -> None:
        if not self.shots or (always and not os.environ.get("FRIDAY_WALK_SHOTS")):
            return
        self.shots.mkdir(parents=True, exist_ok=True)
        name = "".join(c if c.isalnum() else "-" for c in f"{self.width}-{self.where}-{label}")[:120]
        self.driver.save_screenshot(str(self.shots / f"{name}.png"))
