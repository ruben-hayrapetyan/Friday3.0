"""What a calendar's new reading of an event you have changes: only what differs from what that same calendar said of
it before (24 Dec, the audit: any small change there, a description or a guest's answer, put back the time and place
you had changed here, or asked about "changes" the calendar had never made). What you changed here stays, unless the
calendar changed that too. A kind and an alert are never a question: an alert is followed quietly, the kind is yours."""

import json
import sqlite3
from typing import Any

from friday.commands.lastread import input_times
from friday.core.db import rows
from friday.core.time import format_local, format_utc, parse_local, parse_utc, to_local, to_utc
from friday.core.zones import history, zone_at

SAID = ("title", "location")
MOMENTS = ("due", "release")
MARKS = {"blocks_time": True, "free": False}  # an event's when its calendar says nothing else: its time is taken
NOT_THERES = ("preset", "alert_min", "duration_min", *MARKS)  # Friday's own reading of it, or told apart below
EDGES = ("T00:00", "T23:59")


def said_before(conn: sqlite3.Connection, raw_id: int | None, item_id: int, besides: int = 0) -> dict[str, Any]:
    """What an input has said of the event as you have it, each field as last taken from it or saved to it: by the
    suggestions you accepted, or that said what you had already. A repeat's are found by any of its times. `at`: when
    its start and end were said, unless they're kept as the calendar gives them (`times`, lastread)."""
    said: dict[str, Any] = {}
    for s in rows(
        conn,
        "SELECT s.input, s.created_utc FROM suggestions s LEFT JOIN items i ON i.id = coalesce(s.item_id, "
        "s.duplicate_of) JOIN items mine ON mine.id = ? WHERE s.raw_input_id IS ? AND s.id != ? "
        "AND s.command != 'drop' "
        "AND (s.status = 'accepted' OR (s.status = 'superseded' AND s.duplicate_of IS NOT NULL)) "
        "AND (i.id = mine.id OR i.series_id = mine.series_id) ORDER BY s.id",
        [item_id, raw_id, besides],
    ):
        fields = json.loads(s["input"] or "{}")
        if fields.get("start"):
            said.pop("times", None)
            said |= {"at": s["created_utc"]} | MARKS
        if any(fields.get(k) for k in MOMENTS):
            said["due_at"] = s["created_utc"]
        said |= fields
    return said


def only_changed(
    conn: sqlite3.Connection, user_id: int, raw_id: int, item_id: int, fields: dict[str, Any], tz: str
) -> dict[str, Any]:
    """Of a new reading's `fields`, those the calendar changed."""
    said = said_before(conn, raw_id, item_id)
    if not said:
        return fields
    out = {k: v for k, v in fields.items() if k not in NOT_THERES}
    for k in SAID:
        if k in out and words(out[k]) == words(said.get(k)):
            del out[k]
    zones = history(conn, user_id)

    def then(key: str) -> str:
        return zone_at(zones, parse_utc(said[key]), tz) if said.get(key) else tz

    for k in MOMENTS:
        if k in out and same_moment(said.get(k), then("due_at"), out[k], tz):
            del out[k]
    if "start" not in fields:
        return out
    if not fields.get("every") and not said.get("every") and same_times(said, then("at"), fields, tz):
        out = {k: v for k, v in out.items() if k not in ("start", "end")}
    was, now = marks_of(said), marks_of(fields)
    if "start" in out:  # said with its time, as a calendar's are
        return out | {k: v for k, v in now.items() if v != MARKS[k]}
    return out | (now if now != was else {})


def on_your_clock(
    conn: sqlite3.Connection, user_id: int, fields: dict[str, Any], written: str, tz: str
) -> dict[str, Any]:
    """An earlier reading's times as they are on your clock now, if you've traveled since it was `written`."""
    then = zone_at(history(conn, user_id), parse_utc(written), tz)
    if then == tz:
        return fields
    timed = [k for k in ("start", "end", *MOMENTS) if fields.get(k) and not str(fields[k]).endswith(EDGES)]
    return fields | {k: format_local(to_local(to_utc(parse_local(fields[k]), then), tz)) for k in timed}


def words(text: Any) -> str:
    return str(text or "").strip().casefold()


def same_moment(was: str | None, then: str, now: str | None, tz: str) -> bool:
    """The same moment, on the clock it was read on and on yours now (you may have traveled since); a day's start or
    end is that day's, wherever you are."""
    if not was or not now:
        return not was and not now
    if was == now and was.endswith(EDGES):
        return True
    return abs(to_utc(parse_local(was), then) - to_utc(parse_local(now), tz)) <= 1


def same_times(said: dict[str, Any], then: str, fields: dict[str, Any], tz: str) -> bool:
    if said.get("times"):
        now = tuple(to_utc(parse_local(fields[k]), tz) for k in ("start", "end"))
        return input_times(json.dumps(said["times"]), tz) == now
    return all(same_moment(said.get(k), then, fields.get(k), tz) for k in ("start", "end"))


def marks_of(said: dict[str, Any]) -> dict[str, bool]:
    """Whether its calendar has it take its time, and free: said, or by its length (one made in Friday before it kept
    this said only its times, and a whole day takes none)."""
    usual = dict(MARKS)
    if "start" not in said and said.get("times") and "date" in said["times"]["start"]:
        usual["blocks_time"] = False
    return {k: bool(said.get(k, v)) for k, v in usual.items()}


def marks_changed(
    conn: sqlite3.Connection, raw_id: int | None, item_id: int, fields: dict[str, Any], suggestion: int
) -> dict[str, bool]:
    """Timed or a whole day, free or busy, where its calendar says otherwise than before: a new room there left an
    event you chose to skip, or to work through, taking its time again (24 Dec, the audit)."""
    if "start" not in fields:
        return {k: bool(fields[k]) for k in MARKS if k in fields}
    was, now = marks_of(said_before(conn, raw_id, item_id, suggestion)), marks_of(fields)
    return {k: v for k, v in now.items() if v != was[k]}


def keep_said(conn: sqlite3.Connection, raw_id: int, item_id: int, fields: dict[str, Any], tz: str) -> None:
    """The calendar changed something to what you have already: nothing to ask or do, but that's what it says now."""
    latest = rows(
        conn,
        "SELECT id, input FROM suggestions WHERE raw_input_id = ? AND command != 'drop' AND ((status = 'accepted' "
        "AND item_id = ?) OR (status = 'superseded' AND duplicate_of = ?)) ORDER BY id DESC LIMIT 1",
        [raw_id, item_id, item_id],
    )
    for s in latest:
        kept = json.loads(s["input"] or "{}") | {k: fields[k] for k in (*SAID, *MOMENTS, *MARKS) if k in fields}
        if "start" in fields:
            kept["times"] = as_given(fields, tz)
        conn.execute("UPDATE suggestions SET input = ? WHERE id = ?", [json.dumps(kept), s["id"]])


def as_given(fields: dict[str, Any], tz: str) -> dict[str, Any]:
    """An event's start and end as a calendar gives them: moments, or a whole day's dates."""
    both = [fields["start"], fields.get("end") or fields["start"]]
    if fields.get("blocks_time") is False and all(at.endswith("T00:00") for at in both):
        return {side: {"date": at[:10]} for side, at in zip(("start", "end"), both, strict=True)}
    return {
        side: {"dateTime": format_utc(to_utc(parse_local(at), tz)).replace("Z", ":00Z")}
        for side, at in zip(("start", "end"), both, strict=True)
    }
