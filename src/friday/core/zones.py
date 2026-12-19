"""Friday's time zone over time (19 Dec, the user: "while the main calendar might be right the insights popups seem to
be wrong"). Friday's zone follows its Mac (server/jobs.py follow_zone); what happened is read in the zone it happened
in: lunch at noon in New York was at noon, though Friday is in Vienna now. The calendar still draws moments in the zone
you're in; a habit's time of day, a day's weekday and which day something was on are the clock's where you were.
Kept in `zones`: each zone Friday had and from when (migration 051 read the earlier ones from the change list)."""

import sqlite3

from friday.core.db import rows
from friday.core.time import parse_utc

History = list[tuple[int, str]]  # (from, UTC minutes; the zone), oldest first


def history(conn: sqlite3.Connection, user_id: int) -> History:
    found = rows(conn, "SELECT from_utc, tz FROM zones WHERE user_id = ? ORDER BY from_utc, id", [user_id])
    return [(parse_utc(r["from_utc"]), r["tz"]) for r in found]


def zone_at(zones: History, utc_min: int, fallback: str) -> str:
    """The zone Friday had at `utc_min`; before the first it knows, that first one; with none kept, `fallback`."""
    if not zones:
        return fallback
    found = zones[0][1]
    for start, tz in zones:
        if start > utc_min:
            break
        found = tz
    return found
