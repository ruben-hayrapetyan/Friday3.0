"""Suggestions from what sources bring in (DESIGN §22.1): an input is stored once and suggested again only when it
changes; a change to what an earlier one made is an edit, one that vanished a drop; a likely duplicate is marked;
a trusted source's fixed events, and a repeat you imported, go in without asking."""

import contextlib
import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any

from friday.commands import duplicates
from friday.commands.inbox import record_spend, spend, with_end
from friday.commands.registry import run
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.core.plain import kept, plain
from friday.core.settings import minutes_of
from friday.core.time import format_utc, parse_local, parse_utc, planning_date, to_utc
from friday.ingest import llm, sort
from friday.ingest.ics import Found, Proposed


def take(
    conn: sqlite3.Connection,
    source: dict,
    read: Callable[[], list[Found]],
    settings: dict,
    now_utc: int,
    user_id: int,
    until: int | None,
    client: Any | None = None,
    since: int | None = None,
) -> int:
    """Read a source and suggest from what is new or changed (calendar events sorted by the small model when it
    can), and from what is gone (§22.1). A calendar read in a window passes its `since` and `until`."""
    try:
        found = read()
    except Exception as error:  # a bad feed mustn't stop the others; it shows in Settings and, repeated, a banner
        conn.execute(
            "UPDATE sources SET last_error = ?, failures = failures + 1, last_sync_utc = ? WHERE id = ?",
            [
                kept(error, "The calendar link" if source["kind"] == "ics" else str(source["name"])),
                format_utc(now_utc),
                source["id"],
            ],  # fmt: skip
        )
        return 0
    conn.execute(
        "UPDATE sources SET last_error = NULL, failures = 0, last_sync_utc = ? WHERE id = ?",
        [format_utc(now_utc), source["id"]],
    )
    keep_alerts(conn, source["id"], found)
    made = 0
    fresh = [(raw_id, f) for f in found if (raw_id := store(conn, source["id"], f, now_utc, user_id)) is not None]
    sorted_by = sort_fresh(conn, source, [f for _, f in fresh], settings, now_utc, user_id, client)
    for raw_id, f in fresh:
        picked = sorted_by.get(sort_key(f))
        proposals = sized(f.as_kind(picked.kind, picked.title), picked.minutes) if picked else f.proposals
        if picked and picked.skip:
            proposals = []  # your notes say it needs nothing from you
        proposals = proposals + all_day_left_out(conn, raw_id, f, now_utc, until)
        made += suggest(conn, settings, now_utc, user_id, raw_id, proposals, bool(source["trusted"]), source["name"])
        conn.execute("UPDATE raw_inputs SET status = 'extracted' WHERE id = ?", [raw_id])
    made += gone(conn, source, {f.external_id for f in found}, settings, now_utc, user_id, until, since)
    duplicates.set_aside_waiting(conn, settings, user_id, now_utc, write_raw(conn))
    return made


def write_raw(conn: sqlite3.Connection) -> duplicates.Write:
    """A suggestion's fields written as the sync writes, outside any command."""

    def write(suggestion_id: int, fields: dict[str, Any]) -> None:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE suggestions SET {sets} WHERE id = ?", [*fields.values(), suggestion_id])

    return write


def sized(proposals: list[Proposed], minutes: int | None) -> list[Proposed]:
    """Work due by a time gets the length your notes give; exam prep and events keep theirs."""
    for p in proposals:
        if minutes and not p.fixed and p.input.get("preset") != "Exam prep":
            p.input["duration_min"] = minutes
    return proposals


SORT_BATCH = 50  # events per call: well within the small model's reply


def sort_key(f: Found) -> str:
    """A repeating event is sorted once, for all its instances."""
    return (f.event.series if f.event and f.event.series else None) or f.external_id


def sort_fresh(
    conn: sqlite3.Connection,
    source: dict,
    fresh: list[Found],
    settings: dict,
    now_utc: int,
    user_id: int,
    client: Any | None,
) -> dict[str, sort.Sorted]:
    """New events' kinds and titles from the small model, by `sort_key`; empty (so the rules stand) when the
    calendar names its own kind, there is no key, today's budget is spent, or the call fails (said on the source)."""
    events = {sort_key(f): f.event for f in fresh if f.event is not None}
    if not events or json.loads(source["config"] or "{}").get("kind"):
        return {}
    client = client or llm.client(settings["llm"])
    budget, today = (
        settings["llm"],
        planning_date(now_utc, settings["time"].timezone, minutes_of(settings["time"].day_start)),
    )
    kinds = {name: p.when == "fixed" for name, p in settings["presets"].items()}
    out: dict[str, sort.Sorted] = {}
    items = list(events.items())
    for at in range(0, len(items), SORT_BATCH):
        used = spend(conn, user_id, today.isoformat())
        if client is None or used["calls"] >= budget.daily_calls or used["tokens"] >= budget.daily_tokens:
            break
        try:
            found, tokens = sort.sort_events(
                client, budget.small_model, items[at : at + SORT_BATCH], source["name"], kinds, today, settings["notes"]
            )
        except Exception as error:  # the rules stand; the source says why
            why = f"Friday's own rules sorted these, as the AI couldn't: {plain(error, 'The AI')}"[:300]
            conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", [why, source["id"]])
            break
        record_spend(conn, user_id, today.isoformat(), tokens)
        out |= found
    return out


def gone(
    conn: sqlite3.Connection,
    source: dict,
    seen: set[str],
    settings: dict,
    now_utc: int,
    user_id: int,
    until: int | None,
    since: int | None = None,
) -> int:
    """Inputs the source no longer has (cancelled, declined, deleted): their pending suggestions are withdrawn, and
    an item they made that is still ahead (before `until`, for a calendar read in a window) is suggested dropped.
    Gone means missing from what was read: an event that ended before the window's `since` was only left out by
    the window, and stays as it is (5 Dec: Thursday's "HW13 due", out of a window from Friday, dropped the to-do
    the user had moved to Sunday)."""
    made = 0
    tz = settings["time"].timezone
    for r in rows(
        conn,
        "SELECT id, external_id, content FROM raw_inputs WHERE source_id = ? AND status != 'ignored'",
        [source["id"]],
    ):
        if r["external_id"] in seen:
            continue
        if since is not None and (ended := input_end(r["content"], tz)) is not None and ended <= since:
            continue
        conn.execute(
            "UPDATE suggestions SET status = 'superseded' WHERE raw_input_id = ? AND status = 'pending'", [r["id"]]
        )
        conn.execute("UPDATE raw_inputs SET status = 'ignored' WHERE id = ?", [r["id"]])
        # Everything it made that's still ahead: an exam and the prep you accepted for it go together.
        drops = ahead_drops(made_items(conn, r["id"]), now_utc, until)
        if drops:
            made += suggest(conn, settings, now_utc, user_id, r["id"], drops, bool(source["trusted"]), source["name"])
    return made


def input_end(content: str, tz: str) -> int | None:
    """When a calendar input (as Google, and the Mac app, shape an event) ends, in UTC minutes; None when it doesn't
    say (a feed's own text, a message)."""
    try:
        end = json.loads(content).get("end") or {}
        if "dateTime" in end:
            return int(datetime.fromisoformat(end["dateTime"]).timestamp() // 60)
        if "date" in end:  # an all-day one ends at the start of its `date`, there
            return to_utc(parse_local(f"{end['date']}T00:00"), tz)
    except (ValueError, TypeError, AttributeError):
        pass
    return None


def ahead_drops(made: list[dict[str, Any]], now_utc: int, until: int | None) -> list[Proposed]:
    """Drops for what an input made that is still ahead (and before `until`, for a calendar read in a window)."""
    drops, seen_ids = [], set()
    for item in made:
        when = item["start_utc"] or item["due_utc"]
        if item["id"] in seen_ids or not when or not now_utc <= parse_utc(when):
            continue
        if until is not None and parse_utc(when) >= until:
            continue
        seen_ids.add(item["id"])
        drops.append(Proposed("drop", {"id": item["id"], "title": item["title"]}, fixed=True))
    return drops


def all_day_left_out(
    conn: sqlite3.Connection, raw_id: int, f: Found, now_utc: int, until: int | None
) -> list[Proposed]:
    """An event made all-day in its calendar while you leave all-day events out goes, as if deleted there (C68's
    open list, 9 Nov: a 9-to-5 offsite made all-day in Google stayed 9 to 5 in Friday, busy). Its exam prep stays,
    read again; made timed again, it comes back."""
    if f.event is None or f.read is None or f.event.start is not None or f.read.all_day:
        return []
    events = [m for m in made_items(conn, raw_id) if m["start_utc"] and m["preset"] != "Exam prep"]
    return ahead_drops(events, now_utc, until)


def keep_alerts(conn: sqlite3.Connection, source_id: int, found: list[Found]) -> None:
    """Each event's alert as its calendar has it now, kept on what Friday made of it, quietly (21 Dec, approved:
    UI/goals-4-2/notifications.html, "one from your calendars keeps the alert it has there"): a changed alert isn't a
    change to decide, so it's never asked about. Only when the calendar's changed since Friday last read it (kept on
    the latest it accepted from the calendar), so one you changed here isn't put back before it goes there."""
    for f in found:
        if f.event is None:
            continue
        alert = f.event.alert_min
        for raw in rows(
            conn, "SELECT id FROM raw_inputs WHERE source_id = ? AND external_id = ?", [source_id, f.external_id]
        ):
            for item in made_items(conn, raw["id"]):
                read = one(
                    conn,
                    "SELECT id, input FROM suggestions WHERE item_id = ? AND status = 'accepted' ORDER BY id DESC",
                    [item["id"]],
                )
                if read is None or json.loads(read["input"] or "{}").get("alert_min", -1) == alert:
                    continue  # the calendar's hasn't changed: one you changed here waits to go there (realerted)
                conn.execute("UPDATE items SET alert_min = ? WHERE id = ? AND when_kind = 'fixed'", [alert, item["id"]])
                conn.execute(
                    "UPDATE suggestions SET input = json_set(coalesce(input, '{}'), '$.alert_min', ?) WHERE id = ?",
                    [alert, read["id"]],
                )


def made_item(conn: sqlite3.Connection, raw_id: int) -> dict[str, Any] | None:
    """The open item an accepted suggestion from this input made or changed."""
    found = made_items(conn, raw_id)
    return found[0] if found else None


def made_items(conn: sqlite3.Connection, raw_id: int) -> list[dict[str, Any]]:
    """What the input made, or found already there: one set aside as the same as an item you had is that item, so
    the calendar moving its copy moves it (audit, 8 Nov: a second Dentist was added, the first kept)."""
    return rows(
        conn,
        "SELECT i.id, i.title, i.preset, i.start_utc, i.due_utc FROM suggestions s "
        "JOIN items i ON i.id = CASE WHEN s.status = 'accepted' THEN s.item_id ELSE s.duplicate_of END "
        "WHERE s.raw_input_id = ? AND i.status = 'todo' "
        "AND (s.status = 'accepted' OR (s.status = 'superseded' AND s.duplicate_of IS NOT NULL)) ORDER BY s.id DESC",
        [raw_id],
    )


def same_kind(made: list[dict[str, Any]], fields: dict[str, Any]) -> dict[str, Any] | None:
    """What an earlier read of the input made that this proposal changes: an exam's prep never edits the exam."""
    prep = fields.get("preset") == "Exam prep"
    return next((m for m in made if (m["preset"] == "Exam prep") == prep), None)


def store(conn: sqlite3.Connection, source_id: int, f: Found, now_utc: int, user_id: int) -> int | None:
    """Keep a raw input; returns its id when it is new or changed, None when it was seen as it is."""
    seen = one(
        conn,
        "SELECT id, content_hash, status FROM raw_inputs WHERE source_id = ? AND external_id = ?",
        [source_id, f.external_id],
    )
    if seen and seen["content_hash"] == f.content_hash and seen["status"] != "ignored":
        return None
    if seen:
        conn.execute(
            "UPDATE raw_inputs SET content = ?, content_hash = ?, title = ?, received_utc = ?, status = 'new' "
            "WHERE id = ?",
            [f.text, f.content_hash, f.title, format_utc(now_utc), seen["id"]],
        )
        return int(seen["id"])
    cursor = conn.execute(
        "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, title, content) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [user_id, source_id, f.external_id, format_utc(now_utc), f.content_hash, f.title, f.text],
    )
    return int(cursor.lastrowid or 0)


def suggest(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int,
    raw_id: int,
    proposals: list[Proposed],
    trusted: bool,
    source: str,
    batch: str | None = None,
    late_ok_min: int = 0,
) -> int:
    """Suggestions from one input: a change to what an earlier one made is an edit; a likely duplicate is marked;
    a trusted source's fixed events are accepted at once. `late_ok_min`: how long overdue a new to-do may be and
    still come in (a to-do app's open task is still yours to do; a feed's missed deadline isn't)."""
    made_before = made_items(conn, raw_id)
    conn.execute("UPDATE suggestions SET status = 'superseded' WHERE raw_input_id = ? AND status = 'pending'", [raw_id])
    found: list[duplicates.Candidate] | None = None
    refused: list[duplicates.Candidate] | None = None

    def mine() -> list[duplicates.Candidate]:
        nonlocal found
        if found is None:
            found = duplicates.candidates(conn, settings, user_id, now_utc)
        return found

    def turned_down() -> list[duplicates.Candidate]:
        nonlocal refused
        if refused is None:
            refused = duplicates.turned_down(conn, settings, user_id, now_utc)
        return refused

    made = 0
    for p in proposals:
        command, fields = p.command, dict(p.input)
        earlier = same_kind(made_before, fields)
        if command == "add" and not earlier and over(fields, settings["time"].timezone, now_utc - late_ok_min):
            continue  # an assignment due last week, read today, is nothing to do now
        if command == "add" and not earlier and not p.fixed and twin_suggested(conn, raw_id):
            continue  # the same event on another of your calendars already made this task
        if command == "add":
            fields = addable(fields, settings["presets"])
        if earlier and command == "add":
            if not duplicates.real_changes(conn, earlier["id"], fields, settings):
                continue  # the calendar's copy says what you have, in other capitals or a minute apart: nothing to ask
            command, fields = "edit", {"id": earlier["id"]} | fields
        group = batch or (f"repeat:{p.series}" if p.series and command == "add" else None)
        said = said_of_series(conn, group, fields.get("start") or fields.get("due")) if group and p.series else None
        # What you have already is set aside, not asked (commands/duplicates.py). An instance of a repeating event is
        # checked against your events too, which only match within half an hour, so never its neighbors (29 Oct: a
        # club's weekly practice from a second calendar was asked about though every Saturday was on yours); a
        # repeating task isn't, as a task due within a day of yours counts and a daily one has neighbors a day apart.
        # Only events you still have: a repeat switched off and on again brings back the times it took away.
        repeat_task = p.series and not duplicates.is_event(fields, settings)
        have = [c for c in mine() if c.held] if p.series else mine()
        same = duplicates.duplicate_of(fields, settings, have) if command == "add" and not repeat_task else None
        duplicate = same.item_id if same is not None else None
        aside = same is not None and not same.update
        # what you turned down lately isn't asked again, from this source or another (23 Nov)
        said_no = (
            command == "add"
            and same is None
            and not p.series
            and bool(duplicates.duplicate_of(fields, settings, turned_down()))
        )
        cursor = conn.execute(
            "INSERT INTO suggestions (user_id, raw_input_id, batch, command, input, quotes, confidence, duplicate_of, "
            "created_utc, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                user_id,
                raw_id,
                group,
                command,
                json.dumps(fields),
                json.dumps(p.quotes),
                p.confidence,
                duplicate,
                format_utc(now_utc),
                # kept, so switching the repeat on finds it
                "rejected" if said == "rejected" or said_no else "superseded" if aside else "pending",
            ],
        )
        made += said != "rejected" and not aside
        imported = earlier is not None and command != "add" and follows_calendar(conn, earlier["id"])
        if not aside and ((trusted and p.fixed) or said == "accepted" or imported):
            accept_trusted(conn, now_utc, user_id, int(cursor.lastrowid or 0), source)
    return made


def twin_suggested(conn: sqlite3.Connection, raw_id: int) -> bool:
    """The same calendar event, read from another of your calendars (the Mac's copy of a Google one), already
    suggested this task."""
    mine = one(conn, "SELECT source_id, external_id FROM raw_inputs WHERE id = ?", [raw_id])
    if not mine or not mine["external_id"]:
        return False
    key = mine["external_id"].split(":")[-1]  # the event and its occurrence, without the calendar
    return (
        one(
            conn,
            "SELECT 1 AS yes FROM raw_inputs r JOIN suggestions s ON s.raw_input_id = r.id "
            "WHERE r.source_id != ? AND (r.external_id = ? OR r.external_id LIKE ?) AND s.command = 'add' "
            "AND s.status IN ('pending', 'accepted')",
            [mine["source_id"], key, f"%:{key}"],
        )
        is not None
    )


def addable(fields: dict[str, Any], presets: dict) -> dict[str, Any]:
    """Fields Friday can add as they are: a set-time kind without a time (a meeting still to arrange) is a to-do,
    and deadline work without a due date is soft, rather than a suggestion that fails when you accept it."""
    preset = presets.get(fields.get("preset"))
    if preset is None:
        return fields
    if preset.when == "fixed" and fields.get("start") and not fields.get("end"):
        return with_end(fields, presets)  # shown in the inbox with the end it'll have, to change before you accept
    if preset.when == "fixed" and not fields.get("start"):
        rest = {k: v for k, v in fields.items() if k not in ("preset", "end", "blocks_time")}
        return rest | ({"preset": "Errand"} if "Errand" in presets else {})
    if preset.firmness == "hard" and not fields.get("due") and not fields.get("firmness"):
        return fields | {"firmness": "none"}
    return fields


def over(fields: dict[str, Any], tz: str, now_utc: int) -> bool:
    """Already due, or already ended."""
    last = fields.get("due") or fields.get("end") or fields.get("start")
    try:
        return bool(last) and to_utc(parse_local(last), tz) <= now_utc
    except ValueError:  # a time the AI wrote oddly; accepting it says what is wrong
        return False


def said_of_series(conn: sqlite3.Connection, group: str | None, on: str | None = None) -> str | None:
    """What you said to a repeating event: imported in Repeating (its series on: "accepted"; switched off:
    "rejected"), or turned down; it holds for the event's later instances. A time `on` (local) after the stop date
    you gave it in Friday is turned down (`series_end`)."""
    mirror = one(
        conn,
        "SELECT active, ends_on FROM series WHERE external_id = ?",
        ["gcal:" + (group or "").removeprefix("repeat:")],
    )
    if mirror:
        if mirror["ends_on"] and on and on[:10] > mirror["ends_on"]:
            return "rejected"
        return "accepted" if mirror["active"] else "rejected"
    found = one(
        conn,
        "SELECT status FROM suggestions WHERE batch = ? AND status IN ('accepted', 'rejected') "
        "ORDER BY decided_utc DESC, id DESC LIMIT 1",
        [group],
    )
    return found["status"] if found else None


def follows_calendar(conn: sqlite3.Connection, item_id: int) -> bool:
    """An occurrence of a repeat you imported: the calendar keeps its times, so a move or cancellation applies."""
    return (
        one(
            conn,
            "SELECT 1 AS yes FROM items i JOIN series s ON s.id = i.series_id "
            "WHERE i.id = ? AND s.external_id IS NOT NULL",
            [item_id],
        )
        is not None
    )


def accept_trusted(conn: sqlite3.Connection, now_utc: int, user_id: int, suggestion_id: int, source: str) -> None:
    # If it can't go in (say, a clash with validation), it stays in the inbox for you to look at.
    with contextlib.suppress(FieldError):
        run(
            conn,
            "suggestion_accept",
            {"id": suggestion_id},
            now_utc=now_utc,
            actor=f"sync:{source}",
            user_id=user_id,
            provisional=False,
        )
