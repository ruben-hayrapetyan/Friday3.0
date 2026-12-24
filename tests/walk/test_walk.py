"""A walk through every page of Friday in real browsers, on many sample people's schedules, pressing what a person
presses and checking that what opens is where it should be, whole, on top and about the thing pressed (3 Dec, the user:
"build a series of tests that use selenium to walk through every possible component of the app ... it should load
many sample schedules so it can test all sorts of corner cases", after the bar of picked blocks hid under the Now bar
and looked like a block's card opening at the window's foot, which no test had looked for).

Each sample person (friday/sim/profiles.py: students, workers, parents, shift workers, very light to overloaded,
fresh and three weeks in) is served once; each browser and window width walks them. Run it as tests/walk/conftest.py
says. A failure lists every problem met, with the page and what was pressed; screenshots of each are in the folder
printed (FRIDAY_WALK_OUT).
"""

from __future__ import annotations

import functools
import os
import time

import pytest

from tests.walk.conftest import chosen_browsers, chosen_profiles, chosen_widths

MOST = int(os.environ.get("FRIDAY_WALK_MOST", "12"))
SETTINGS = [
    *["appearance", "calendars", "tags", "schedule", "repeating", "breaks"],
    *["integrations", "phone", "tokens", "shortcuts", "updates", "advanced"],
]
PAGES = ["/insights", "/insights?tab=sleep", "/insights?tab=meals", "/insights?tab=week", "/body", "/rules"]
PICKED = '[aria-label$=" picked"]'
TODO_ROW = ".fr-todo-line"
PROJECT_ROW = "section [role=button]"
MESSAGE = '[aria-label="Waiting for you"] [role=listitem] > button, [aria-label="Waiting for you"] > button'


@functools.cache
def kinds() -> dict[str, tuple[str, str]]:
    from tests.walk.walk import profiles

    return profiles()


@pytest.fixture(scope="module", params=chosen_profiles())
def sample(request):
    from tests.walk.walk import Sample

    case = request.param
    if case not in kinds():
        pytest.fail(f"no sample person called {case}: {', '.join(kinds())}")
    served = Sample(case, lived=kinds()[case][1] == "lived").start()
    yield served
    served.stop()


@pytest.mark.parametrize("width", chosen_widths())
@pytest.mark.parametrize("browser", chosen_browsers())
def test_walk(sample, browser, width, browsers, out_dir):
    from tests.walk.walk import Walker

    driver = browsers(browser)
    w = Walker(driver, sample.base, width, shots=out_dir / f"{sample.case}-{browser}")
    got = w.size()
    if got[0] != width:
        pytest.skip(f"{browser}'s window can't be {width}px wide here (it's {got[0]}px)")
    walk(w)
    for note in w.notes:
        print(f"  not checked: {note}")
    said = []
    if w.problems:
        said.append(f"{len(w.problems)} problems:\n  " + "\n  ".join(w.problems))
    if w.layout:
        said.append(f"{len(w.layout)} layout findings (web/scripts/overflow-detect.js):\n  " + "\n  ".join(w.layout))
    assert not said, f"{sample.case}, {browser}, {width}px (screenshots in {out_dir}):\n" + "\n".join(said)


def walk(w) -> None:
    from selenium.common.exceptions import WebDriverException

    for part in [plan, todo, projects, inbox, pages, settings]:
        began = time.monotonic()
        try:
            part(w)
        except WebDriverException as e:
            # the page stopped answering (a renderer gone): where it was is the finding
            w.problems.append(f"{w.width}px {w.where}: the browser stopped answering: {str(e).splitlines()[0][:160]}")
            raise AssertionError("\n".join(w.problems)) from e
        print(f"  {w.width}px {part.__name__}: {time.monotonic() - began:.0f}s")


def pages(w) -> None:
    for route in PAGES:
        w.go(route)
        w.look("as it opens")


def settings(w) -> None:
    for section in SETTINGS:
        w.go(f"/settings/{section}")
        w.look("as it opens")


# --- the Plan page ---------------------------------------------------------------------------------------------------


CALENDAR = "[data-block-key], .fr-month-day"


def plan(w) -> None:
    for keys in ["d", "3", "w", "m"]:
        w.go("/", keys)
        w.ready(CALENDAR)
        w.look("as it opens")
    w.go("/", "w")
    w.ready(CALENDAR)
    # every kind of thing on the calendar: planned work (T), events (F), deadlines (D), sittings you timed (S)
    for prefix in ["T", "F", "D", "S"]:
        for block in w.call("blocks", prefix, MOST) or []:
            open_block(w, block)
    pick_blocks(w)
    w.go("/", "w")
    w.ready(CALENDAR)
    menus(w, ["Show…", "Plan…"])
    w.go("/", "w")
    w.ready(CALENDAR)
    w.call("mark")
    w.key("k", meta=True)  # search
    opened = w.call("opened")
    if not opened:
        w.problem("⌘K opened nothing")
    else:
        whole_and_on_top(w, "search", opened)
    w.key("Escape")


def open_block(w, block: dict) -> None:
    """A plain press on a block opens its card near the top of the window, about it, whole and on top."""
    w.key("Escape")
    aim = w.call("aim", block["key"])
    if not aim:
        return
    w.call("mark")
    w.click_at(aim["x"], aim["y"])
    card = w.call("describeOf", ".fr-block-card")
    what = f'the card of "{aim["title"]}" ({block["key"]})'
    if card is None:
        opened = w.call("opened")
        if w.call("count", PICKED):
            w.problem(f"a plain press on {block['key']} picked it instead of opening its card")
        elif not opened:
            w.problem(f'pressing {block["key"]} "{aim["title"]}" opened nothing')
        else:
            whole_and_on_top(w, what, opened, title=aim["title"])
        return
    whole_and_on_top(w, what, card, title=aim["title"])
    # where it has always opened: from the top of the window, never down at its foot (3 Dec)
    if card["rect"][1] > card["window"][1] * 0.4:
        w.problem(f"{what} opened {card['rect'][1]}px down a {card['window'][1]}px window, not at the top")
    buried = w.call("buried", ".fr-block-card") or []
    if buried:
        w.problem(f"{what}: buttons under something: {'; '.join(buried[:4])}")
    w.look(f"card {block['key']}")


def pick_blocks(w) -> None:
    """⌘-press two blocks: the bar of what's picked shows whole, every button on top; Esc lets go of them."""
    w.go("/", "w")
    w.ready(CALENDAR)
    # blocks still ahead: a past one (counted done, or missed) can't be picked, and ⌘ on it opens its card (3 Dec, Ava
    # at 390px: the day's last two were past). A block's key names its start: T<id>@YYYY-MM-DDTHH:MM, local time.
    now = w.driver.execute_script(
        "const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)"
    )
    keys = [b["key"] for b in (w.call("blocks", "T", 60) or []) if b["key"].split("@")[-1] > now][-2:]
    if len(keys) < 2:
        return w.note(f"not two blocks still ahead to pick (found {len(keys)}): the bar of picked blocks unchecked")
    for key in keys:
        aim = w.call("aim", key)
        if aim:
            w.click_at(aim["x"], aim["y"], meta=True)
    bar_checked(w, "the calendar's bar of picked blocks")


def bar_checked(w, what: str) -> None:
    # The Now bar as tall as it gets (a sleep row, a meal row and another timer's row up), as the layout check makes it
    # (web/scripts/overflow-check.mjs TALL_DOCK): the bar of picked things was under it only in the morning, with
    # "Morning routine done?" and "Breakfast?" up (3 Dec)
    w.call("tallDock")
    w.settle()
    bar = w.call("describeOf", PICKED)
    if bar is None:
        w.problem(f"⌘-pressing two showed no {what}")
        return
    whole_and_on_top(w, what, bar)
    buried = w.call("buried", PICKED) or []
    if buried:
        w.problem(f"{what}: buttons under something: {'; '.join(buried[:4])}")
    w.look("picked")
    w.key("Escape")
    if w.call("count", PICKED):
        w.problem(f"Esc left {what} up")


def menus(w, names: list[str]) -> None:
    for name in names:
        w.key("Escape")
        w.call("mark")
        if not w.click_named(name):
            continue  # a narrow window keeps it in another menu
        opened = w.call("opened")
        if not opened:
            w.problem(f"the {name} menu opened nothing")
        else:
            whole_and_on_top(w, f"the {name} menu", opened)
            w.look(f"{name} menu")
        w.key("Escape")


# --- the other pages -------------------------------------------------------------------------------------------------


def todo(w) -> None:
    w.go("/todo")
    w.ready(TODO_ROW)
    w.look("as it opens")
    for i in range(min(w.call("count", TODO_ROW), MOST)):
        w.key("Escape")
        if w.call("close"):  # the last one's details: on a phone they cover the list
            w.settle()
        row = w.call("row", TODO_ROW, i)
        if row is None:
            break
        w.call("mark")
        w.click_at(row["x"], row["y"])
        opened = w.call("opened")
        if opened and not opened["text"]:  # sliding in: its words come a moment later
            time.sleep(0.5)
            opened = w.call("opened")
        if not opened:
            w.problem(f'pressing the to-do "{row["title"]}" opened nothing')
            continue
        whole_and_on_top(w, f'the details of "{row["title"]}"', opened, title=row["title"])
        w.look(f"to-do {i}")
    # ⌘-press two to-dos: the list's bar of what's picked
    w.go("/todo")
    w.ready(TODO_ROW)
    count = w.call("count", TODO_ROW)
    if count < 2:
        w.note(f"not two to-dos to pick (found {count}): the list's bar of picked to-dos unchecked")
    else:
        for i in [count - 2, count - 1]:  # each aimed as it's pressed: scrolling to one moves the other
            row = w.call("row", TODO_ROW, i)
            w.click_at(row["x"], row["y"], meta=True)
        bar_checked(w, "the list's bar of picked to-dos")


def projects(w) -> None:
    w.go("/projects")
    w.ready(PROJECT_ROW)
    w.look("as it opens")
    for i in range(min(w.call("count", PROJECT_ROW), MOST)):
        w.key("Escape")
        row = w.call("row", PROJECT_ROW, i, 0.1)
        if not row or not row["title"]:
            continue
        w.click_at(row["x"], row["y"])
        dialog = w.call("describeOf", "[role=dialog]")
        if dialog:
            whole_and_on_top(w, f'"{row["title"]}"\'s popup', dialog, title=row["title"])
            w.look(f"project {i}")


def inbox(w) -> None:
    w.go("/inbox")
    w.ready('[aria-label="Waiting for you"]')
    w.look("as it opens")
    for i in range(min(w.call("count", MESSAGE), MOST)):
        if not w.call("press", MESSAGE, i):
            break
        w.settle()
        w.look(f"message {i}")


# --- what every opened thing must be ---------------------------------------------------------------------------------


def whole_and_on_top(w, what: str, found: dict, title: str | None = None) -> None:
    if found["past"] > 1:
        w.problem(f"{what} runs {found['past']}px past the window's edge (at {found['rect']} in {found['window']})")
    if found["onTop"] < 0.9 and not found["underDockAtFoot"]:
        under = ", ".join(found["coveredBy"]) or "the window's edge"
        w.problem(f"{what} is under {under} ({round(100 * (1 - found['onTop']))}% of it covered, at {found['rect']})")
    if title:
        short = title.strip()[:14].lower()
        if short and short not in found["text"].lower():
            w.problem(f'{what} doesn\'t say "{title.strip()[:40]}": it says "{found["text"][:80]}"')
