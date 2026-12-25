"""How the page's worker (web/src/page/worker.ts) begins Friday, once the browser's Python is there."""

import json
import os
import secrets
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from friday.core.in_page import HOST
from friday.core.time import device_zone
from friday.page import absent

FIRST_ASKED = ("status", "settings", "terms", "setup")  # what the app needs for its first screens


def in_a_page() -> None:
    os.environ["FRIDAY_APP_HOST"] = HOST
    absent.install()  # before any of Friday's that names what isn't there


def planner() -> Callable[[bytes], bytes]:
    """What the page's other worker does with a week it's sent."""
    in_a_page()
    from friday.page.planner import solved

    return solved


def first_answers(db_path: str) -> str:
    """What a Friday made just now answers, by question: the same for everyone, so a page has it before it's loaded."""
    page = start(db_path, lambda *_: None)
    return json.dumps({name: json.loads(page.answer("GET", f"/api/q/{name}", None, {})[1]) for name in FIRST_ASKED})


def numbered(week: Path) -> None:
    """Its number among your devices, from the start: what you add before joining them stays as it is when you do."""
    from friday.core import numbers
    from friday.core.db import connect

    with closing(connect(week)) as conn:
        if numbers.device(conn) is None:
            numbers.begin(conn, 1 + secrets.randbelow(numbers.MOST_DEVICES))


def start(
    db_path: str, tell: Callable[[str, str], None], other: Any = None, clock: Callable[[], int] | None = None
) -> Any:
    """A Friday over the week kept at `db_path`, set up if it's new, which tells what happens as the server's events are
    told, each with its JSON, and has `other` (page/planner.py) make its full plans."""
    in_a_page()
    from friday.page.serve import Page
    from friday.server.app import wall_clock
    from friday.server.first_setup import BEDTIME, MARGIN_MIN, WAKE, initialize

    week = Path(db_path)
    initialize(week, device_zone() or "UTC", BEDTIME, WAKE, MARGIN_MIN)
    numbered(week)
    return Page(week, lambda event, data: tell(event, json.dumps(data)), clock or wall_clock, other)
