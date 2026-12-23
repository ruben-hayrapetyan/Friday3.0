"""What Friday last knew an event's calendar to have: its title, place and alert, on the latest suggestion Friday
accepted for it. Kept by each reading of the calendar and by each save to it, so what you changed here since is what
differs: only that is sent (commands/eventwrites.py), and only what changed there is taken (suggesting.keep_alerts).
23 Dec, the last audit: kept by readings only, a change made and changed back before the next one stayed on the
calendar, and an alert set on an event just made here was put back by it."""

import json
import sqlite3
from typing import Any

from friday.core.db import rows

FIELDS = ("title", "location", "alert_min")


def accepted(conn: sqlite3.Connection, item_id: int) -> list[tuple[int, dict[str, Any]]]:
    """The suggestions accepted for an event, the latest first: each one's id and what it said."""
    found = rows(
        conn,
        "SELECT id, input FROM suggestions WHERE item_id = ? AND status = 'accepted' ORDER BY id DESC",
        [item_id],
    )
    return [(r["id"], json.loads(r["input"] or "{}")) for r in found]


def last_read(conn: sqlite3.Connection, item_id: int) -> dict[str, Any] | None:
    """The event's title (as Friday tidied it), place and alert as last read or saved, each from the latest that says
    it; one never kept is missing (an alert, before alerts were read). None for one Friday made and keeps itself."""
    said = [read for _, read in accepted(conn, item_id)]
    if not said:
        return None
    known: dict[str, Any] = {}
    for read in reversed(said):
        if read.get("title"):
            known["title"] = read["title"]
        if "title" in read or "location" in read:  # none said, before places were read, is no place
            known["location"] = read.get("location") or None
        if "alert_min" in read:
            known["alert_min"] = read["alert_min"]
    return known


def now_has(conn: sqlite3.Connection, item_id: int, fields: dict[str, Any]) -> None:
    """The calendar has these from now on: read there just now, or saved there."""
    said = accepted(conn, item_id)
    if not said or not fields:
        return
    latest, read = said[0]
    kept = read | (last_read(conn, item_id) or {}) | fields
    conn.execute("UPDATE suggestions SET input = ? WHERE id = ?", [json.dumps(kept), latest])
