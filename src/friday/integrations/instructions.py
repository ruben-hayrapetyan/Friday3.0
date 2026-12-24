"""Canvas's instructions read for the work they ask for (change 7, 24 Dec): its planner names what's due and says
nothing of how much it is. Only the count is kept (commands/sizes.py); the text goes no further than here.

They're asked for after the ordinary read and apart from it, as little as can be: only for open to-dos that are new or
that Canvas says have changed, one request for up to a hundred of a course, each at most once an hour. A course that
refuses is let be for a day, a Canvas that's down, slow or asks Friday to slow down for an hour, and nothing is said of
it: a length then starts from the to-do's kind, as before."""

import logging
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from friday.commands import sizes
from friday.core.db import rows
from friday.core.time import format_utc
from friday.integrations.base import ConnectorError
from friday.integrations.canvas import MOST_ASKED, Canvas, Instructions
from friday.integrations.sync import connector_for, still_on

log = logging.getLogger("friday.sync")

HOUR, DAY = 60, 24 * 60  # minutes
REFUSED = ("access", "answer")  # this course's list, not Canvas itself


def read_instructions(
    conn: sqlite3.Connection, now_utc: int, user_id: int, make: Callable[[dict[str, Any]], Any] = connector_for
) -> int:
    """Every connected Canvas's instructions that are due, counted; how many say another size than before."""
    changed = 0
    for source in rows(conn, "SELECT * FROM sources WHERE user_id = ? AND enabled = 1 AND kind = ? AND failures = 0",
                       [user_id, Canvas.kind]):  # fmt: skip
        waiting = sizes.to_read(conn, source["id"], now_utc)
        if not waiting:
            continue
        try:
            changed += of_source(conn, source, make(source), waiting, now_utc)
        except Exception as error:  # what it says might quote the text: only its name
            log.warning("%s's instructions couldn't be read (%s)", source["name"], type(error).__name__)
            sizes.ask_later(conn, waiting, now_utc + DAY)
    return changed


def of_source(
    conn: sqlite3.Connection, source: dict[str, Any], canvas: Canvas, waiting: list[dict[str, Any]], now_utc: int
) -> int:
    courses: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in waiting:
        courses[r["course"]].append(r)
    changed = 0
    for course, all_of_it in courses.items():
        for at in range(0, len(all_of_it), MOST_ASKED):
            part = all_of_it[at : at + MOST_ASKED]
            try:
                there = canvas.instructions(course, [r["assignment"] for r in part])
            except ConnectorError as error:
                log.info("%s's instructions weren't read: %s", source["name"], error)
                if error.problem not in REFUSED:
                    sizes.ask_later(conn, waiting, now_utc + HOUR)
                    return changed
                sizes.ask_later(conn, all_of_it, now_utc + DAY)
                break
            if still_on(conn, source) is None:  # disconnected while Canvas answered
                return changed
            changed += sum(counted(conn, r, there.get(r["assignment"]), now_utc) for r in part)
    return changed


def counted(conn: sqlite3.Connection, r: dict[str, Any], said: Instructions | None, now_utc: int) -> bool:
    """One's instructions counted; whether they say another size than before."""
    if said is None or said.html is None:  # not shown to you, or not until it's unlocked
        opens = minute_of(said.opens) if said else None
        sizes.ask_later(conn, [r], opens if opens and opens > now_utc else now_utc + DAY)
        return False
    size = sizes.size_in(said.html, r["title"], quiz=r["external_id"].startswith("quiz:"))
    return sizes.keep_size(conn, r["id"], size, of=r["changed"], again=format_utc(now_utc + HOUR))


def minute_of(moment: str) -> int | None:
    """Canvas's moment ("2026-10-19T17:00:00Z") as Friday counts minutes, rounded up; None for none."""
    try:
        at = datetime.fromisoformat(moment)
    except ValueError:
        return None
    return -int(-(at if at.tzinfo else at.replace(tzinfo=UTC)).timestamp() // 60)
