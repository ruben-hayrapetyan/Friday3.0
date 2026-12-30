"""A change to a calendar while it's being sent, by the write job or the Mac app (24 Dec, the audit: undone just then,
it went through all the same, and nothing told the calendar otherwise). Each is marked as it's taken; from there it
counts as sent, so what's undone or changed here meanwhile is sent behind it. One taken back before that isn't sent."""

import hashlib
import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta
from http.client import HTTPException
from typing import Any

from friday.commands.lastread import input_times
from friday.core import among
from friday.core.db import one, rows
from friday.core.items import Item
from friday.core.plain import status_of
from friday.core.time import format_utc


def take(conn: sqlite3.Connection, job_id: int, now_text: str) -> dict[str, Any] | None:
    """The change about to be sent, as it is now, marked so; None when it was taken back or replaced meanwhile."""
    marked = conn.execute("UPDATE event_writes SET taken_utc = ? WHERE id = ? AND done_utc IS NULL", [now_text, job_id])
    return one(conn, "SELECT * FROM event_writes WHERE id = ?", [job_id]) if marked.rowcount else None


def finish(conn: sqlite3.Connection, job_id: int, now_text: str) -> None:
    conn.execute(
        "UPDATE event_writes SET done_utc = ?, error = NULL, taken_utc = NULL WHERE id = ?", [now_text, job_id]
    )


def wait(conn: sqlite3.Connection, job: dict[str, Any], error: str, tries: int, maybe_made: bool = False) -> None:
    """A change that didn't go through waits, and may be taken back again; one that may have, its answer lost, still
    counts as sent until it's known."""
    conn.execute(
        "UPDATE event_writes SET error = ?, tries = ?, taken_utc = CASE WHEN ? THEN taken_utc END WHERE id = ?",
        [error, tries, maybe_made, job["id"]],
    )


def unheard(error: BaseException) -> bool:
    """Whether the calendar may have made the change all the same: it was asked, and its answer was lost, or was that
    something went wrong there."""
    lost = TimeoutError | ConnectionResetError | ConnectionAbortedError | BrokenPipeError | HTTPException
    return isinstance(error, lost) or (status_of(error) or 0) >= 500


def being_made(conn: sqlite3.Connection, user_id: int) -> set[int]:
    """The new events being made on a calendar right now: as good as there, though nothing ties them to it yet."""
    found = rows(
        conn,
        "SELECT item_id FROM event_writes WHERE user_id = ? AND op IN ('save', 'move') AND done_utc IS NULL "
        "AND taken_utc IS NOT NULL",
        [user_id],
    )
    return {r["item_id"] for r in found}


TIMES_MADE = 8  # how often one event is made anew on a calendar before its job's own id is taken


def new_event_ids(conn: sqlite3.Connection, job: dict[str, Any], user_id: int) -> list[str]:
    """The ids a job's new event can have in Google, the same each time the job is tried: Google's letters (0-9, a-v).
    It has the first that isn't a deleted event's. With other devices it's the event's own, so two computers that each
    put it on your calendar, neither having heard from the other yet, make one (25 Dec, change 1)."""
    its_own = [f"{user_id}:{job['id']}:{job['item_id']}:{job['queued_utc']}"]
    if (own := among.get(conn, among.OWN)) is not None:
        # two Fridays on one Google account that don't know of each other number alike: the second one's event was taken
        # for the first one's, and never made (26 Dec). As it was before, last: one being made as Friday updated.
        its_own = [f"{own}:{its_own[0]}", *its_own]
    if (group := among.get(conn, among.GROUP)) is not None:  # not their secret: that changes when one of them goes
        its_own = [f"{group}:{job['item_id']}:{n}" for n in range(TIMES_MADE)] + its_own
    return ["fr" + hashlib.sha256(seed.encode()).hexdigest()[:30] for seed in its_own]


def ids_on_the_way(conn: sqlite3.Connection, user_id: int) -> set[str]:
    """The ids of the new events being made in Google: read there before Friday heard, one is no news (24 Dec, the
    audit: changed here meanwhile, it came in as another event)."""
    found = rows(
        conn,
        "SELECT * FROM event_writes WHERE user_id = ? AND op IN ('save', 'move') AND done_utc IS NULL "
        "AND taken_utc IS NOT NULL",
        [user_id],
    )
    return {its_id for job in found for its_id in new_event_ids(conn, job, user_id)}


def as_made(item: Item, event: dict[str, Any], tz: str) -> Item:
    """The item as an earlier try made it in Google, its answer lost: what you've changed since isn't there yet (24
    Dec, the audit: it was taken for sent, and never was)."""
    times = input_times(json.dumps({side: event.get(side) for side in ("start", "end")}), tz)
    start, end = (format_utc(at) for at in times) if times else (item.start_utc, item.end_utc)
    alerts = [r["minutes"] for r in (event.get("reminders") or {}).get("overrides") or [] if "minutes" in r]
    alert = min(alerts, default=None)
    if item.alert_min is not None and alert == max(0, item.alert_min):  # as sent: Google takes none after the start
        alert = item.alert_min
    return replace(item, title=event.get("summary") or item.title, location=event.get("location") or None,
                   start_utc=start, end_utc=end, alert_min=alert)  # fmt: skip


def touched(event: dict[str, Any]) -> bool:
    """Whether an event was changed in Google after it was made there."""
    made, changed = event.get("created"), event.get("updated")
    if not made or not changed:
        return False
    return datetime.fromisoformat(changed) - datetime.fromisoformat(made) > timedelta(seconds=5)
