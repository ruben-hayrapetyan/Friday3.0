"""How the page's worker (web/src/page/worker.ts) begins Friday, once the browser's Python is there."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from friday.core.in_page import HOST
from friday.core.time import device_zone
from friday.page import absent


def start(db_path: str, tell: Callable[[str, str], None], clock: Callable[[], int] | None = None) -> Any:
    """A Friday over the week kept at `db_path`, set up if it's new, which tells what happens as the server's events are
    told, each with its JSON."""
    os.environ["FRIDAY_APP_HOST"] = HOST
    absent.install()  # before any of Friday's that names what isn't there
    from friday.page.serve import Page
    from friday.server.app import wall_clock
    from friday.server.first_setup import BEDTIME, MARGIN_MIN, WAKE, initialize

    week = Path(db_path)
    initialize(week, device_zone() or "UTC", BEDTIME, WAKE, MARGIN_MIN)
    return Page(week, lambda event, data: tell(event, json.dumps(data)), clock or wall_clock)
