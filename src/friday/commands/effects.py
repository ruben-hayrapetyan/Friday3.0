"""What answering an event in the inbox would do (29 Oct: "when i am looking at whether to accept or decline events,
can you provide an idea of the repercussions of accepting/declining the event?").

Accepting: the events it clashes with, the work planned in its time now (which moves), and the work that would be
later for it, estimated as `What gives` estimates (`planner.service.what_if`: construction and repair, a few seconds,
no anneal). That estimate wobbles by a quarter or half hour between two problems, so only work due after the event
starts, and half an hour or more later, is said. Declining changes nothing in the plan; there is nothing to work out.
A full preview (a warm solve) took over a minute on a real fortnight and called forty blocks moved for one hour."""

import json
from dataclasses import replace
from typing import Any

from friday.api.commands import EffectInput
from friday.api.views import EffectLate, EffectOut, EffectSpan
from friday.commands.fields import all_day_is_free
from friday.commands.registry import Ctx, query
from friday.core.db import one, rows
from friday.core.items import FieldError, Item
from friday.core.rows import item_from_row
from friday.core.time import format_utc, parse_utc
from friday.planner.elsewhere import ASKED
from friday.planner.hidden import CALENDAR_KINDS, event_calendars
from friday.planner.prepare import build_input
from friday.planner.service import what_if
from friday.planner.snapshot import busy_as_you_count, going_ids, take_snapshot
from friday.planner.store import current_plan

LATER_MIN_HOURS = 0.5  # below this, the estimate's own wobble


@query("suggestion_effect")
def suggestion_effect(ctx: Ctx, inp: EffectInput) -> EffectOut:
    """For a waiting suggestion of an event (at `start`–`end` when you've edited its time): what accepting it would
    clash with, take the time of, and make later. One that would block nothing (a whole day's label, one marked free, a
    calendar whose events don't count) changes nothing."""
    found = one(ctx.conn, f"SELECT * FROM {ASKED} WHERE user_id = ? AND id = ?", [ctx.user_id, inp.id])
    if found is None or found["status"] != "pending":
        raise FieldError("id", f"no pending suggestion {inp.id}")
    fields: dict[str, Any] = json.loads(found["input"] or "{}")
    start, end = inp.start or fields.get("start"), inp.end or fields.get("end")
    if found["command"] not in ("add", "edit") or not start or not end:
        return EffectOut(event=False)
    lo, hi = parse_utc(ctx.utc(start, "start")), parse_utc(ctx.utc(end, "end"))
    if hi <= lo:
        raise FieldError("end", "the event ends before it starts")
    event = accepted_as(ctx, found, fields | {"start": start, "end": end}, lo, hi)
    if not event.blocks_time:
        return EffectOut(event=True)
    snapshot = take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id)
    replaces = fields.get("id") if found["command"] == "edit" else found["duplicate_of"]
    clashes = [
        span(ctx, i.title, i.start_utc, i.end_utc)
        for i in snapshot.items
        if i.when == "fixed"
        and i.status == "todo"
        and i.blocks_time
        and i.id != replaces
        and overlaps(i, lo, hi)
        and not ctx.hidden.calendar(i.id)  # not named: a calendar you hid (planner/hidden.py)
    ]
    saved = current_plan(ctx.conn, ctx.user_id)
    # only work still to do: until the next plan, the saved one still has blocks of work you've just finished or
    # deleted, which the calendar no longer shows (23 Nov, the agreement check)
    takes = [
        span(ctx, r["title"], r["start_utc"], r["end_utc"])
        for r in rows(
            ctx.conn,
            "SELECT b.start_utc, b.end_utc, i.title FROM blocks b JOIN items i ON i.id = b.item_id "
            "WHERE b.plan_id = ? AND b.start_utc < ? AND b.end_utc > ? AND i.status = 'todo' ORDER BY b.start_utc",
            [saved["id"] if saved else -1, format_utc(hi), format_utc(lo)],
        )
    ]

    def accepted(inp_: Any) -> Any:
        kept = tuple(i for i in inp_.items if i.id != replaces)  # an edit moves the event; a duplicate is updated
        return replace(inp_, items=(*kept, event))

    extra = what_if(build_input(snapshot), accepted)
    items = {i.id: i for i in snapshot.items}
    later = sorted(
        (
            EffectLate(title=items[k].title, hours=round(h, 1), due=ctx.local(items[k].due_utc))
            for k, h in extra.items()
            if k in items and items[k].due_utc and parse_utc(items[k].due_utc) > lo and h >= LATER_MIN_HOURS
        ),
        key=lambda x: -x.hours,
    )
    return EffectOut(event=True, clashes=clashes, takes=takes, later=later)


def accepted_as(ctx: Ctx, suggestion: dict[str, Any], fields: dict[str, Any], lo: int, hi: int) -> Item:
    """The event as it would be once accepted, its time blocked or not as the plan counts it (planner/snapshot.py). 23
    Dec, the audit: always tried as time taken, a holiday "clashed with Lecture" and took your essay's time."""
    was = (
        one(ctx.conn, "SELECT * FROM items WHERE id = ?", [fields.get("id")])
        if suggestion["command"] == "edit"
        else None
    )
    if was is not None:
        old = item_from_row(was)
        title, blocks, free = old.title, old.blocks_time, old.free
        calendar = event_calendars(ctx.conn, ctx.user_id).get(old.id or 0)
        going = old.id in going_ids(ctx.conn, ctx.user_id)
    else:
        title, blocks, free, going = "Event", True, False, False
        fields = all_day_is_free(fields)
        calendar = calendar_of(ctx, suggestion)
    said = lambda key, otherwise: otherwise if fields.get(key) is None else fields[key]  # noqa: E731
    event = Item(id=-1, title=str(fields.get("title") or title), preset="Event", when="fixed",
                 start_utc=format_utc(lo), end_utc=format_utc(hi), blocks_time=bool(said("blocks_time", blocks)),
                 free=bool(said("free", free)))  # fmt: skip
    return busy_as_you_count(event, ctx.settings, {-1: calendar} if calendar else {}, {-1} if going else ())


def calendar_of(ctx: Ctx, suggestion: dict[str, Any]) -> str | None:
    """The calendar it was read from, here or on another device of yours; None for one from anywhere else."""
    if suggestion["origin"] is not None:
        said = json.loads(suggestion["origin"])
        return said["source"] if said["kind"] in CALENDAR_KINDS else None
    source = one(
        ctx.conn,
        "SELECT s.name FROM raw_inputs r JOIN sources s ON s.id = r.source_id WHERE r.id = ? "
        f"AND s.kind IN ({', '.join('?' * len(CALENDAR_KINDS))})",
        [suggestion["raw_input_id"], *CALENDAR_KINDS],
    )
    return source["name"] if source else None


def overlaps(item: Item, lo: int, hi: int) -> bool:
    return bool(item.start_utc and item.end_utc) and parse_utc(item.start_utc) < hi and parse_utc(item.end_utc) > lo


def span(ctx: Ctx, title: str, start: str | None, end: str | None) -> EffectSpan:
    return EffectSpan(title=title, start=ctx.local(start) or "", end=ctx.local(end) or "")
