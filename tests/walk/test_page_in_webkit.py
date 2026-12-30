"""Friday in a page (change 1), in WebKit: every browser on an iPhone or iPad is Safari's engine, and what a page's
Friday stands on (files of its own, workers in workers, sealing, a page kept for no internet) each engine wrote for
itself. web/e2e/in-page.mjs and in-step.mjs ask more of it, in Chrome. Build web/dist-page first
(`npx --yes pnpm@10.12.1 --dir web exec vite build --mode page`), then FRIDAY_WALK=page uv run pytest tests/walk."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import uvicorn

from friday.devices import online

DIST = Path(__file__).parents[2] / "web/dist-page"
PLATE = "Statistics MWF 10-10:50\nHistory essay 3h due Friday\nStudy group Tuesday 7-9"
# Where it's between 2 and 3 in the afternoon now: as much room in the day whenever this runs, and past the morning,
# when a summary opens by itself over the page
EAST = (14 - datetime.now(UTC).hour + 12) % 24 - 12
WHERE = f"Etc/GMT{'-' if EAST > 0 else '+'}{abs(EAST)}"  # these are named the other way round: GMT-3 is 3 hours east
PHONE = {
    "timezone_id": WHERE,
    "viewport": {"width": 390, "height": 844},
    "is_mobile": True,
    "has_touch": True,
    "device_scale_factor": 2,
}


EMPTIED = """async () => {
  for (const one of await navigator.serviceWorker.getRegistrations()) await one.unregister()
  const kept = await navigator.storage.getDirectory()
  for await (const name of kept.keys()) await kept.removeEntry(name, { recursive: true })
}"""


ASKED = """url => new Promise((said) => {
  const between = new BroadcastChannel("friday")
  between.onmessage = ({ data }) => data.to === "the check" && data.said && said([data.said.status, data.said.body])
  between.postMessage({ from: "the check", asked: { id: 1, method: "GET", url, headers: {}, body: null } })
})"""


@pytest.fixture(scope="module")
def addresses(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Iterator[str]]:
    """The page and the postbox as they'd be online (friday/devices/online.py), at several addresses: a phone has one
    of its own, as this WebKit keeps one set of files for each, whichever window opens it."""
    if not (DIST / "index.html").exists():
        pytest.skip(f"no {DIST}: build it first")
    app = online.served(DIST, tmp_path_factory.mktemp("postbox"))
    doors = [socket.create_server(("127.0.0.1", 0)) for _ in range(6)]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    threading.Thread(target=server.run, kwargs={"sockets": doors}, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    yield iter([f"http://127.0.0.1:{door.getsockname()[1]}" for door in doors])
    server.should_exit = True


class Phone:
    """One person's phone: its browser keeps what it has while this is open."""

    def __init__(self, webkit: Any, kept: Path, base: str) -> None:
        self.browser, self.base = webkit.launch_persistent_context(str(kept), **PHONE), base
        self.page = self.browser.pages[0]

    def says(self) -> str:
        return " ".join(self.page.evaluate("document.body.innerText").split())

    def shows(self, words: str, seconds: float = 30) -> None:
        self.until(lambda: words in self.says(), f"“{words}”", seconds)

    def until(self, there: Callable[[], Any], what: str, seconds: float = 30) -> None:
        end = time.monotonic() + seconds
        while not there():
            assert time.monotonic() < end, f"no {what} in {seconds} s: {self.says()[:600]}"
            time.sleep(0.1)

    def press(self, name: str) -> None:
        self.page.get_by_role("button", name=name, exact=True).first.click()

    def to(self, where: str) -> None:
        self.page.evaluate("where => { location.hash = where }", f"#{where}")

    def begins(self) -> None:
        self.page.goto(self.base)
        self.shows("Before you start, read Friday's terms")
        self.press("Accept")

    def listed(self, *titles: str, seconds: float = 30) -> None:
        """All of them on the To-do page, by when they're due."""
        self.to("/todo")
        self.press("Due")
        for title in titles:
            self.shows(title, seconds)

    def asks(self, question: str) -> Any:
        """What Friday answers, asked as another tab asks it."""
        status, body = self.page.evaluate(ASKED, f"/api/q/{question}")
        assert status == 200, f"{question}: {body}"
        return json.loads(body)

    def nothing_went_wrong(self) -> None:
        self.to("/settings/advanced")
        wrong = self.page.get_by_label("What went wrong").locator("button")
        self.until(lambda: "Nothing has gone wrong" in self.says() or wrong.count(), "Diagnose")
        if wrong.count():
            wrong.first.click()
            self.until(lambda: self.page.locator("[aria-label='What went wrong'] pre").count(), "what went wrong")
            pytest.fail(self.page.get_by_label("What went wrong").first.inner_text())


@pytest.fixture
def phone(addresses: Iterator[str], tmp_path: Path) -> Iterator[Callable[[], Phone]]:
    from playwright.sync_api import Error, sync_playwright  # noqa: PLC0415 (only when it's asked for)

    with sync_playwright() as playwright:
        opened: list[Phone] = []

        def another() -> Phone:
            try:
                opened.append(Phone(playwright.webkit, tmp_path / str(len(opened)), next(addresses)))
            except Error as e:
                pytest.skip(f"WebKit didn't start (once: uv run playwright install webkit): {e}")
            return opened[-1]

        yield another
        for one in opened:
            one.browser.set_offline(False)
            one.page.goto(f"{one.base}/manifest.webmanifest")  # no Friday open there any more
            one.page.evaluate(EMPTIED)
            one.browser.close()


def test_a_week_in_a_page_is_planned_and_kept(phone: Callable[[], Phone]) -> None:
    mine = phone()
    mine.begins()
    mine.page.locator("textarea").first.fill(PLATE)
    mine.shows("Statistics Mon, Wed, Fri, 10–10:50am")
    mine.page.evaluate("""() => { window.plans = 0; window.heard = new BroadcastChannel("friday")
        window.heard.onmessage = ({ data }) => { if (data.told?.event === "plan.changed") window.plans++ } }""")
    mine.press("Plan my week")
    mine.shows("Here's your plan")
    mine.press("End the tour")
    mine.shows("then History essay")
    mine.until(lambda: mine.page.evaluate("window.plans > 0"), "full plan", 60)
    today = datetime.now(ZoneInfo(WHERE)).date()
    assert "options" in mine.asks(f"lighten?start={today}&days=1"), "its other worker works this out"
    assert "options" in mine.asks("triage"), "and this it does itself"

    mine.page.reload()
    mine.listed("History essay")

    two = mine.browser.new_page()  # another tab, that goes on when the first closes
    first, mine.page = mine.page, two
    two.goto(mine.base)
    mine.listed("History essay")
    first.close()
    mine.listed("History essay")

    two.reload()  # its files are kept by now
    mine.listed("History essay")
    mine.browser.set_offline(True)
    two.reload()
    mine.listed("History essay")
    mine.nothing_went_wrong()


def test_two_phones_are_in_step(phone: Callable[[], Phone]) -> None:
    mine, other = phone(), phone()
    mine.begins()
    mine.page.locator("textarea").first.fill(PLATE)
    mine.shows("Statistics Mon, Wed, Fri, 10–10:50am")
    mine.press("Plan my week")
    mine.shows("Here's your plan")
    mine.press("End the tour")
    mine.to("/settings/devices")
    mine.press("Add a device")
    mine.shows("Good once, for 15 minutes.")
    nine = mine.page.get_by_role("list", name="Nine words").inner_text()

    other.begins()
    other.press("Already use Friday on another device?")
    other.page.get_by_placeholder("Type its nine words, or scan its code").fill(nine)
    other.press("Join")
    other.listed("History essay", seconds=60)
    mine.shows("joined.")
    other.to("/settings/devices")
    other.shows("In step")
    for one in (mine, other):
        one.nothing_went_wrong()
