"""A repeat read from a calendar link or a syllabus: one proposal for all its times, by its rule (23 Dec, the audit).

It may have begun long ago (a term's class, from a link pasted in October; a birthday since 1999). Then it's proposed
at its next time, and `first` keeps when it began, which its rule counts from ("15 times", "every other week"). `zone`
is the time zone it was made in, when that isn't yours: its rule is on that zone's clock. Google's and the Mac's
repeats aren't here: those calendars give each time on its own."""

import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from friday.commands.fields import require_item, to_item_values, update_item
from friday.commands.registry import Ctx
from friday.commands.series import as_series, length_of, load_series, materialize_series, remove_occurrence, times_of
from friday.core.db import one, rows
from friday.core.recurrence import counted_on, next_occurrence, occurrences, read_repeat, rule_and_skips, skips_moved
from friday.core.series import materialize
from friday.core.time import format_local, format_utc, parse_local, to_local, to_utc

AHEAD = timedelta(days=400)  # what two rules are compared over: a yearly one has a time in it


def starts_by(fields: dict[str, Any]) -> str:
    return "start" if fields.get("start") else "due"


def on_its_clock(fields: dict[str, Any], tz: str) -> tuple[str, datetime, timedelta, str] | None:
    """A repeat's rule, its first time and length on its own clock, and that clock's zone; None for what doesn't
    repeat, or in a way Friday can't read (accepting it says so)."""
    at = starts_by(fields)
    if not fields.get("every") or not fields.get(at):
        return None
    zone = fields.get("zone") or tz
    try:
        first = to_utc(parse_local(fields.get("first") or fields[at]), tz)
        length = parse_local(fields["end"]) - parse_local(fields["start"]) if fields.get("end") else timedelta(0)
        words = str(fields["every"]).lower().split()
        found = read_repeat(words[words[:1] == ["every"] :], 0, to_local(first, tz).date())
    except (KeyError, ValueError, TypeError):  # a time the AI wrote oddly
        return None
    return (found[0], to_local(first, zone), length, zone) if found else None


def coming(fields: dict[str, Any], tz: str, now_utc: int) -> dict[str, Any] | None:
    """What's proposed, a repeat at its next time to come; None for a repeat with no time left."""
    known = on_its_clock(fields, tz)
    if known is None:
        return fields
    rule, first, length, zone = known
    since = to_local(now_utc, zone) - length  # one going on now is still to come
    if first > since:
        return fields
    try:
        then = next_occurrence(rule, first, since)
    except (ValueError, TypeError):
        return fields
    if then is None:
        return None
    begins_at = fields.get("first") or fields[starts_by(fields)]
    shown = to_local(to_utc(then, zone), tz)
    return moved(fields, shown - parse_local(fields[starts_by(fields)])) | {"first": begins_at}


def moved(fields: dict[str, Any], by: timedelta) -> dict[str, Any]:
    times = {k: format_local(parse_local(fields[k]) + by) for k in ("start", "end", "due") if fields.get(k)}
    return fields | times


def as_it_began(fields: dict[str, Any], proposed: dict[str, Any], tz: str) -> dict[str, Any]:
    """What to add: the repeat from its first time, or from yours when you changed the one proposed, with the times it
    has left."""
    at, fields = starts_by(fields), dict(fields)
    first = fields.pop("first", None)
    if first is None:
        return fields
    if fields.get(at) != proposed.get(at):
        return times_left(fields, proposed, tz)
    return moved(fields, parse_local(first) - parse_local(fields[at]))


def times_left(fields: dict[str, Any], proposed: dict[str, Any], tz: str) -> dict[str, Any]:
    """A repeat under way that begins from your time instead: its "10 times" are those left from the one proposed (24
    Dec, the audit: a lab moved by ten minutes on its card went on ten weeks more, seven past its end), and the times
    it leaves out are at yours."""
    known, at = on_its_clock(proposed, tz), starts_by(proposed)
    if known is None or not fields.get(at) or fields.get("every") != proposed.get("every"):
        return fields
    rule, began, _, zone = known
    then, now = (to_local(to_utc(parse_local(f[at]), tz), zone) for f in (proposed, fields))
    left = counted_on(rule, rule_and_skips(rule)[0], began, then.date())
    return fields | {"every": f"rrule:{skips_moved(left, now - then)}"}


def times_ahead(fields: dict[str, Any], tz: str, now_utc: int) -> list[tuple[int, timedelta]] | None:
    """Its times from now on, a year's; None when that can't be told."""
    known = on_its_clock(fields, tz)
    if known is None:
        return None
    rule, first, length, zone = known
    now = to_local(now_utc, zone)
    try:
        return [(to_utc(at, zone), length) for at in occurrences(rule, first, now, max(now, first) + AHEAD)]
    except (ValueError, TypeError):
        return None


def news(conn: sqlite3.Connection, raw_id: int, fields: dict[str, Any], tz: str, now_utc: int) -> dict[str, Any]:
    """What a new reading of a repeat you have says of it: without its times and rule, when those make the same times
    as when you took it (each week its next time is another, and that's no change)."""
    ahead = times_ahead(fields, tz, now_utc)
    if ahead is None:
        return fields
    said = rows(
        conn,
        "SELECT input FROM suggestions WHERE raw_input_id = ? AND command IN ('add', 'edit') "
        "AND (status = 'accepted' OR (status = 'superseded' AND duplicate_of IS NOT NULL)) ORDER BY id DESC",
        [raw_id],
    )
    before = next((f for s in said if (f := json.loads(s["input"] or "{}")).get("every")), None)
    if before is None or times_ahead(before, tz, now_utc) != ahead:
        return fields
    return {k: v for k, v in fields.items() if k not in ("start", "end", "due", "every", "first", "zone")}


def said_no(conn: sqlite3.Connection, raw_id: int, changes: dict[str, Any]) -> bool:
    """You turned down this very change from this input, and took nothing from it since."""

    def as_said(fields: dict[str, Any]) -> dict[str, Any]:  # a repeat's by when it began: its next time moves on
        return {k: v for k, v in as_it_began(fields, fields, "UTC").items() if k != "id"}  # (unmoved: no clock asked)

    refused = rows(
        conn,
        "SELECT input FROM suggestions WHERE raw_input_id = ? AND command = 'edit' AND status = 'rejected' AND id > "
        "coalesce((SELECT max(id) FROM suggestions WHERE raw_input_id = ? AND status = 'accepted'), 0)",
        [raw_id, raw_id],
    )
    wanted = as_said(changes)
    return any(wanted.items() <= as_said(json.loads(r["input"] or "{}")).items() for r in refused)


def next_time(conn: sqlite3.Connection, item: dict[str, Any], now_utc: int) -> dict[str, Any]:
    """Of a repeat made from one input, the time that stands for it now: its next one to do, else the one it was tied
    to when it was made (long over by the end of a term, or skipped)."""
    found = one(
        conn,
        "SELECT id, title, preset, start_utc, due_utc, status, series_id FROM items WHERE series_id = ? "
        "AND status = 'todo' AND coalesce(start_utc, due_utc) >= ? ORDER BY coalesce(start_utc, due_utc), id LIMIT 1",
        [item["series_id"], format_utc(now_utc)],
    )
    return dict(found) if found is not None else item


def follow(ctx: Ctx, series_id: int, fields: dict[str, Any]) -> int | None:
    """A repeat as its calendar has it now: its rule, first time and length. Its times ahead that it still has move to
    their new hours, keeping the work on them; those it hasn't any more go, and its new ones come; those you changed
    on their own stay. Gives the next one."""
    row = load_series(ctx, series_id)
    values = to_item_values(ctx, {k: fields[k] for k in ("start", "end", "due") if fields.get(k)})
    template = json.loads(row["template"])
    if values.get("start_utc"):
        template["length_min"] = length_of(values, fields.get("zone") or ctx.tz)
    changed = times_of(ctx, values, {"every": fields["every"], "zone": fields.get("zone")})
    changed |= {"template": json.dumps(template), "updated_utc": ctx.now_text}
    ctx.db.update("series", {"id": series_id}, changed)
    days = ctx.settings["time"].materialize_days
    times = materialize(as_series(load_series(ctx, series_id)), ctx.today, days, ctx.tz, set())
    now = {(t.occurrence_date, t.occurrence_n): t for t in times}
    for r in rows(
        ctx.conn,
        "SELECT id, occurrence_date, occurrence_n FROM items WHERE series_id = ? AND status = 'todo' AND detached = 0 "
        "AND occurrence_date >= ? AND id NOT IN (SELECT item_id FROM timer WHERE item_id IS NOT NULL)",
        [series_id, ctx.today.isoformat()],
    ):
        time = now.get((r["occurrence_date"], r["occurrence_n"]))
        if time is None:
            remove_occurrence(ctx, r["id"], on_calendar=False)
            continue
        item = require_item(ctx, r["id"])
        update_item(ctx, item, replace(item, start_utc=time.start_utc, end_utc=time.end_utc, due_utc=time.due_utc,
                                       release_utc=time.release_utc))  # fmt: skip
    materialize_series(ctx, series_id)
    found = one(
        ctx.conn,
        "SELECT id FROM items WHERE series_id = ? AND status = 'todo' AND coalesce(end_utc, due_utc) > ? "
        "ORDER BY coalesce(start_utc, due_utc), id LIMIT 1",
        [series_id, ctx.now_text],
    )
    return int(found["id"]) if found is not None else None
