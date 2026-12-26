"""Queries (DESIGN §9.3): now, fits, plan, items, item, parse, review, paces, status, settings, log_list, stats."""

import json
import math
import os
import sqlite3
from collections.abc import Collection, Iterable
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from friday.api.commands import (
    EventsInput,
    FitsInput,
    ItemRef,
    ItemsInput,
    LogListInput,
    ParseInput,
    RangeInput,
)
from friday.api.types import BlockOut, Empty, ItemOut
from friday.api.views import (
    Alert,
    GuessOut,
    ItemDetail,
    LateItem,
    LogEntry,
    NowOut,
    PacesOut,
    ParseOutput,
    PlanOut,
    StatsOut,
    StatusOut,
    Swap,
)
from friday.commands.decisions import decisions
from friday.commands.estimates import item_guess
from friday.commands.fields import event_facts, item_out, length_by, require_item, waiting_on
from friday.commands.horizon import saved_plan, step_notes
from friday.commands.items import PARSED_UNITS, guess_before_adding, tag_said
from friday.commands.moving import stays_behind
from friday.commands.owners import hours_by_name, shown
from friday.commands.registry import Ctx, query
from friday.commands.timer import all_running, elapsed_seconds, running
from friday.commands.timer import timer_out as timing
from friday.commands.vacations import paused_events
from friday.core import among, linux_app
from friday.core.calendars import calendar_counts, is_filtered
from friday.core.db import rows
from friday.core.guess import guess_preset
from friday.core.in_page import in_page
from friday.core.pace import dials_on, pace_label
from friday.core.presets import in_use
from friday.core.quickadd import parse
from friday.core.rows import item_from_row
from friday.core.settings import minutes_of, to_json
from friday.core.textnorm import identity_text, norm
from friday.core.time import UNIT_MIN, format_utc, local_midnight, parse_utc, planning_date, to_local, to_utc
from friday.devices.where import page_at
from friday.engine import executor
from friday.engine.explain import Block
from friday.engine.rules.prices import has_words
from friday.estimate.durations import Guess
from friday.planner.assemble import PlannedBlock
from friday.planner.build import id_of, key_of
from friday.planner.elsewhere import ASKED
from friday.planner.even_cut import prep_said
from friday.planner.ongoing import ongoing_options
from friday.planner.progress import Done, done_by_item, left_if, left_of
from friday.planner.service import ahead
from friday.planner.snapshot import BlockRow, pace_periods, take_snapshot, with_steps
from friday.planner.store import area_names, current_plan, generation, kv_get, settings_version
from friday.planner.timed import OWN, background_ids, sittings_between, timed_over
from friday.planner.views import Current, fits_view, now_view


def block_out(
    ctx: Ctx,
    item_id: int,
    start: int,
    end: int,
    cost: dict | None = None,
    running: bool = False,
    whose: bool = True,
    **extra: Any,
) -> BlockOut:
    """`running`: the calendar's block of a task that runs by itself is its whole length, its quarter hour with you
    first; everywhere else (the Now bar, what's next) it's the quarter hour. `whose`: named with its project or exam
    (commands/owners.py), but not inside its own project's or item's details, where that's the heading."""
    begins = ctx.local(format_utc(start)) or ""
    item = require_item(ctx, item_id)
    if running and item.background and item.duration_units:
        end = max(end, start + item.duration_units * UNIT_MIN)
        extra["background"] = True
    return BlockOut(
        key=f"T{item_id}@{begins}",
        item_id=item_id,
        title=shown(ctx, item) if whose else item.title,
        area=area_names(ctx.conn, ctx.user_id).get(item.area_id) if item.area_id else None,
        preset=item.preset,
        estimated=length_by(ctx, item) == "friday",
        start=begins,
        end=ctx.local(format_utc(end)) or "",
        cost=cost or {},
        **extra,
    )


def engine_block(ctx: Ctx, state: Current, block: Block | None) -> BlockOut | None:
    if block is None:
        return None
    grid = state.problem.grid
    return block_out(ctx, id_of(block.key), int(grid.start[block.slots[0]]), int(grid.end[block.slots[-1]]))


def swap_out(ctx: Ctx, swap: executor.Swap) -> Swap:
    item_id = id_of(swap.key)
    slack = None if swap.slack_minutes == executor.NEVER else round(swap.slack_minutes / 60, 1)
    return Swap(
        item_id=item_id,
        title=require_item(ctx, item_id).title,
        minutes=swap.minutes,
        price=swap.price,
        slack_hours=slack,
    )


def breaks_on(snapshot: Any) -> Any:
    """Whether a moment (UTC minutes) is on one of the snapshot's breaks."""
    if not snapshot.vacations:
        return lambda _at: False
    time = snapshot.settings["time"]
    day_start = minutes_of(time.day_start)
    return lambda at: any(v.covers(planning_date(at, time.timezone, day_start)) for v in snapshot.vacations)


@query("now")
def now(ctx: Ctx, inp: Empty) -> NowOut:
    """What's on now, what's next, what else is safe to do, and deadlines needing attention."""
    snapshot = take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id)
    state, shown = now_view(snapshot)
    timer = running(ctx)
    # Real times, not the grid's: the grid starts at the next quarter hour, so a block begun at 08:00 "started" at
    # 08:15 and nothing was on at 08:03 (M16).
    # A break day is a list, not times (core/vacations.py): its planned blocks aren't "on now" or "next" (18 Nov,
    # Siri said a break day in times); what you time, and events, still are.
    away = breaks_on(snapshot)
    # A change's quick placement until its replan lands, as the calendar draws it (23 Dec, the audit: a to-do just moved
    # had its new time there and its old one here)
    begun = [b for b in snapshot.plan_blocks if b.start_utc < ctx.now_utc]
    going = [(b.item_id, b.start_utc, b.end_utc) for b in begun if b.end_utc > ctx.now_utc]
    coming = to_come(ctx, current_plan(ctx.conn, ctx.user_id), going)
    planned = joined(
        b
        for b in (snapshot.plan_blocks if coming is None else [*begun, *coming])
        if key_of(b.item_id) in state.problem.items and b.end_utc > ctx.now_utc and not away(b.start_utc)
    )
    covering = next((b for b in planned if b.start_utc <= ctx.now_utc), None)
    # A hidden calendar's events are never named (planner/hidden.py), nor are those your filter hides; one counted as
    # busy still ends the free time.
    events, walls = fixed_events(ctx)
    # One a break pauses isn't on that day, as the calendar draws it (23 Dec, the audit: the Now bar said a class was
    # "on now" on Fall break).
    paused = set(paused_events(ctx, [*events, *walls]))
    events, walls = ([e for e in found if e["id"] not in paused] for found in (events, walls))
    # One that takes your time comes first, even begun later (16 Nov, a client's note: a free event begun earlier
    # showed over a busy one); one you're working through (marked free) shows only when nothing else is on, and
    # doesn't end your free time.
    under_way = [e for e in events if parse_utc(e["start_utc"]) <= ctx.now_utc]
    taking = next((e for e in under_way if takes_time(ctx, e)), None)
    happening = taking or next(iter(under_way), None)
    current = None
    # the timed item's block now, or starting within the quarter hour the plan rounds to
    own = next(
        (b for b in planned if timer and b.item_id == timer["item_id"] and b.start_utc <= ctx.now_utc + 15), None
    )
    if timer is not None:
        current = timed_now(ctx, timer, own, [*(e for e in events if takes_time(ctx, e)), *walls])
    elif covering is not None:
        current = block_out(ctx, covering.item_id, covering.start_utc, covering.end_utc)
    elif happening is not None:
        current = event_out(ctx, happening)
    # An event that doesn't take your time is shown, but it's your free time that goes on: what's next is what comes
    # after now, during it too (23 Dec, the audit: a career fair you worked through hid the essay planned inside it).
    free = current is None or (timer is None and covering is None and taking is None)
    # Timing what isn't planned now, when it would end is a reckoning, not the plan's: what's next is what's planned
    # next (24 Dec, the audit: three hours of work begun an hour before Lab report said "then Reading 2pm").
    unplanned = timer is not None and own is None
    after = ctx.now_utc if free or unplanned or current is None else parse_utc(ctx.utc(current.end))
    block = min((b for b in planned if b.start_utc >= after), key=lambda b: b.start_utc, default=None)
    # Timing what Friday has planned next as well: "then" is the next other thing, and the bar says how long the work
    # has left in all, not this block (21 Nov, a user's notes: "0:09 left · then Preliminary Thesis 20:00" over "48m
    # left" for Preliminary Thesis itself).
    then_same = timer is not None and current is not None and block is not None and block.item_id == current.item_id
    if then_same and current is not None:
        block = min((b for b in planned if b.start_utc >= after and b.item_id != current.item_id),
                    key=lambda b: b.start_utc, default=None)  # fmt: skip
    # an event is next from when it begins, during this one too (24 Dec, the audit: the 2pm advisor meeting inside a
    # lecture to 3 was never said)
    event = next((e for e in events if parse_utc(e["start_utc"]) > ctx.now_utc and takes_time(ctx, e)), None)
    coming = None  # the next thing, work or class: "free until 15:45" had walked past a 13:25 discussion
    if block is not None and (event is None or block.start_utc < parse_utc(event["start_utc"])):
        coming = (block.start_utc, block_out(ctx, block.item_id, block.start_utc, block.end_utc))
    elif event is not None:
        coming = (parse_utc(event["start_utc"]), event_out(ctx, event))
    gap = coming[0] - ctx.now_utc if free and coming else 0
    if gap:
        gap = min([gap, *(max(0, parse_utc(e["start_utc"]) - ctx.now_utc) for e in walls)])
    fits = executor.safe_items(state.problem, state.plan, state.executor, gap) if gap else []
    count = ctx.settings["executor"].swap_count
    alerts = [
        Alert(
            item_id=id_of(a.key),
            title=require_item(ctx, id_of(a.key)).title,
            kind=a.kind,
            latest_start=ctx.local(format_utc(a.latest_start)) or "",
        )
        for a in shown.alerts
    ]
    return NowOut(
        current=current,
        current_source="timer" if timer else "block" if covering else "event" if happening else "free",
        timer_minutes=elapsed_seconds(ctx, timer) // 60 if timer else 0,
        next=coming[1] if coming else None,
        then_same=then_same,
        swaps=[swap_out(ctx, w) for w in shown.swaps],
        alerts=alerts,
        # How long each would take of the gap: what's left of it, or the gap (`safe_items`, for every kind of work: a
        # weekly goal has no fixed length and read 0 minutes)
        fits=[swap_out(ctx, w) for w in fits if w.chunk_minutes <= gap][:count],
        gap_minutes=gap,
        free_until=ctx.local(format_utc(ctx.now_utc + gap)) if gap else None,
    )


def joined(blocks: Iterable[Any]) -> list[BlockRow]:
    """A plan's blocks in order, one item's touching ones as one, as the calendar draws them (`coalesced`; 24 Dec, the
    audit: essay from 9 to 11, begun and paused, was "Now until 9:30, then Essay 9:30")."""
    out: list[BlockRow] = []
    for b in sorted(blocks, key=lambda b: b.start_utc):
        last = out[-1] if out else None
        if last and (last.item_id, last.end_utc, last.tentative) == (b.item_id, b.start_utc, b.tentative):
            out[-1] = BlockRow(b.item_id, last.start_utc, b.end_utc, b.tentative)
        else:
            out.append(BlockRow(b.item_id, b.start_utc, b.end_utc, b.tentative))
    return out


def takes_time(ctx: Ctx, event: dict[str, Any]) -> bool:
    """Whether an event keeps work off its time: busy, or marked free and you said you're going (event_facts)."""
    return event_facts(ctx, item_from_row(event))["left_out"] is None


def fixed_events(ctx: Ctx) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Classes and events still to end, as far as the plan goes (24 Dec, the audit: read a day ahead, "Free until Mon
    9am, then Essay" walked past Sunday's brunch); and apart, those of calendars you hid, or that your filter hides,
    that you count as busy: never named, but no free time runs over them."""
    until = ctx.now_utc + ctx.settings["time"].horizon_days * 1440
    found = rows(
        ctx.conn,
        "SELECT * FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status = 'todo' AND blocks_time = 1 "
        "AND end_utc > ? AND start_utc < ? ORDER BY start_utc",
        [ctx.user_id, format_utc(ctx.now_utc), format_utc(until)],
    )
    named, walls = [], []
    for r in found:
        hidden = ctx.hidden.calendar(r["id"])
        if not hidden and not is_filtered(r["title"], ctx.settings["categories"]):
            named.append(r)
        elif calendar_counts(hidden, ctx.settings["busy"]) if hidden else takes_time(ctx, r):
            walls.append(r)
    return named, walls


def event_out(ctx: Ctx, event: dict[str, Any]) -> BlockOut:
    out = block_out(ctx, event["id"], parse_utc(event["start_utc"]), parse_utc(event["end_utc"]))
    return out.model_copy(update={"key": out.key.replace("T", "F", 1), "fixed": True})


def timed_now(ctx: Ctx, timer: dict[str, Any], own: BlockRow | None, events: list[dict[str, Any]]) -> BlockOut:
    """The timed item from the timer's start: until its `own` block ends when it has one now, else until what's left of
    it runs out, stopped by the next class (not by an event you work through). What's left counts this sitting (23 Dec,
    the audit: measured from now each time, an hour's work had an hour left 90 minutes in); past its length it ends now,
    "past its time"."""
    started = parse_utc(timer["start_utc"])
    if own is not None:
        end = own.end_utc
    else:
        item = require_item(ctx, timer["item_id"])
        done = done_by_item(ctx.conn, ctx.user_id)[item.id or 0].worked(elapsed_seconds(ctx, timer) // 60)
        # work with no length yet has no time to be past: it goes on for a while, an hour in all to begin with
        left = left_of(item, done) or 0 if item.duration_units else max(15, 60 - done.minutes)
        end = ctx.now_utc + left
        end = min([end, *(parse_utc(e["start_utc"]) for e in events if parse_utc(e["start_utc"]) > ctx.now_utc)])
    return block_out(ctx, timer["item_id"], started, max(end, started + 1))


@query("fits")
def fits(ctx: Ctx, inp: FitsInput) -> list[Swap]:
    """What fits a gap, now or from `start` on (until the next block when no length is given): safe, best first."""
    at = parse_utc(ctx.utc(inp.start, "start")) if inp.start else None
    _, found = fits_view(take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id), inp.minutes, at)
    return [swap_out(ctx, w) for w in found]


@query("plan")
def plan(ctx: Ctx, inp: RangeInput) -> PlanOut:
    """Blocks and fixed items in a range, with hours per day."""
    lo = parse_utc(ctx.utc(inp.start, "start")) if inp.start else ctx.now_utc
    hi = parse_utc(ctx.utc(inp.end, "end")) if inp.end else lo + ctx.settings["time"].horizon_days * 1440
    saved = current_plan(ctx.conn, ctx.user_id)
    placed = ahead(ctx.conn, ctx.user_id, saved)
    seen = placed[0] if placed is not None else saved["generation"] if saved else 0
    pins = rows(ctx.conn, "SELECT * FROM pins WHERE user_id = ? ORDER BY created_utc DESC", [ctx.user_id])
    blocks = []
    going: list[tuple[int, int, int]] = []  # the saved plan's blocks under way now: item, start, end
    if saved is not None:
        for r in rows(
            ctx.conn,
            # What you deleted, skipped or finished leaves at once, not when the replan lands; past blocks stay.
            "SELECT b.* FROM blocks b JOIN items i ON i.id = b.item_id WHERE b.plan_id = ? AND b.end_utc > ? "
            "AND b.start_utc < ? AND (i.status = 'todo' OR b.end_utc <= ?) ORDER BY b.start_utc",
            [saved["id"], format_utc(lo), format_utc(hi), format_utc(ctx.now_utc)],
        ):
            start, end = parse_utc(r["start_utc"]), parse_utc(r["end_utc"])
            if placed is not None and start >= ctx.now_utc:
                continue  # what's ahead is the quick placement's until the replan lands
            if start < ctx.now_utc < end:
                going.append((r["item_id"], start, end))
            blocks.append(
                block_out(
                    ctx,
                    r["item_id"],
                    start,
                    end,
                    json.loads(r["cost"]),
                    # a start of something that runs by itself that went by unstarted is that quarter hour, missed,
                    # not its whole run (1 Nov: each missed Laundry start drew two hours, cut in two at now)
                    running=end > ctx.now_utc,
                    tentative=bool(r["tentative"]),
                    pinned=pin_kind(pins, r),
                )
            )
    if (coming := to_come(ctx, saved, going)) is not None:
        placement = [
            block_out(ctx, b.item_id, b.start_utc, b.end_utc, running=True, tentative=b.tentative, pinned=b.pinned)
            for b in coming
            if b.end_utc > lo and b.start_utc < hi
        ]
        blocks = sorted(blocks + placement, key=lambda b: b.start)
    blocks = coalesced(past_states(ctx, blocks))  # pieces join only with pieces that went the same way
    blocks = later_start_only(ctx, blocks)
    fixed_rows = rows(
        ctx.conn,
        "SELECT * FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status = 'todo' "
        "AND end_utc > ? AND start_utc < ? ORDER BY start_utc",
        [ctx.user_id, format_utc(lo), format_utc(hi)],
    )
    fixed, paused = events_drawn(ctx, fixed_rows, blocks, inp.with_hidden)
    hours = hours_by_date(ctx, blocks)
    plan_id = saved["id"] if saved else None
    return PlanOut(
        plan_id=plan_id,
        blocks=blocks,
        fixed=fixed,
        day_hours=hours,
        provisional=coming is not None,
        generation=seen,
        sessions=sittings(ctx, lo, hi),
        paused=paused,
    )


def events_drawn(
    ctx: Ctx, found: list[dict[str, Any]], blocks: list[BlockOut], with_hidden: bool
) -> tuple[list[ItemOut], list[int]]:
    """Those events (rows of `items`) as the calendar draws them, and which of them a break pauses."""
    fixed = [item_out(ctx, item_from_row(r)) for r in found]
    paused = paused_events(ctx, found)
    if paused:  # a break pauses it: it doesn't count as busy, and says why (core/vacations.py)
        fixed = [f.model_copy(update={"left_out": "paused"}) if f.id in paused else f for f in fixed]
    if not with_hidden:  # a calendar you hid shows only in the plan, under Show (planner/hidden.py)
        fixed = [f for f in fixed if not f.hidden_calendar]
    return optional_marked(ctx, fixed, blocks), paused


def hours_by_date(ctx: Ctx, blocks: list[BlockOut]) -> dict[str, float]:
    """Hours planned on each date: work over midnight counts on each side of it, as the week's day headers have since
    15 Nov; one number every page reads (23 Nov, the agreement check: the header said "0.5 h over" of a day the Plan
    page's note, the day panel and the month counted at its usual hours). A task that runs by itself asks only its
    first quarter hour of you. A session that didn't happen (missed, or its work deleted) took none of it (23 Dec, the
    audit: counted beside where it was planned again, a day of 3 h was "3 h past your usual 3 h")."""
    hours: dict[str, float] = {}
    for b in blocks:
        if b.state in ("missed", "gone"):
            continue
        lo = parse_utc(ctx.utc(b.start))
        hi = lo + UNIT_MIN if b.background else parse_utc(ctx.utc(b.end))
        day = date.fromisoformat(b.start[:10])
        while True:
            midnight = to_utc(datetime.combine(day, time()), ctx.tz)
            following = to_utc(datetime.combine(day + timedelta(days=1), time()), ctx.tz)
            if midnight >= hi:
                break
            minutes = min(hi, following) - max(lo, midnight)
            if minutes > 0:
                hours[day.isoformat()] = hours.get(day.isoformat(), 0) + minutes / 60
            day += timedelta(days=1)
    return hours


def optional_marked(ctx: Ctx, fixed: list[ItemOut], blocks: list[BlockOut]) -> list[ItemOut]:
    """Optional events (a `skippable` rule's) marked: one you said you'd go to, and one whose time the plan gives to
    work, with that work, so the calendar draws it as skipped rather than the work over it as if you were going."""
    text = ctx.settings["text"].rules()
    optional = [
        identity_text(norm(t, text))
        for r in ctx.settings["rules"]
        if r.type == "skippable" and r.enabled
        for t in r.params.get("titles", [])
        if t.strip()
    ]
    if not optional:
        return fixed
    going = set(kv_get(ctx.conn, "events_kept", [], ctx.user_id))
    work = [b for b in blocks if b.state is None and not b.background]
    out = []
    for f in fixed:
        title = identity_text(norm(f.title, text))
        if not f.start or not f.end or not any(has_words(title, o) for o in optional):
            out.append(f)
            continue
        if f.id in going:
            out.append(f.model_copy(update={"optional": True, "going": True}))
            continue
        # one you skip or work through gives way to nothing: you've said (24 Dec, the audit: the phone still asked)
        takes = [b.title for b in work if b.start < f.end and b.end > f.start] if not f.left_out else []
        out.append(f.model_copy(update={"optional": True, "gives_way_to": ", ".join(dict.fromkeys(takes)) or None}))
    return out


def to_come(ctx: Ctx, saved: dict | None, going: list[tuple[int, int, int]]) -> list[PlannedBlock] | None:
    """The quick placement's blocks still ahead, of what's still to do, while a replan is coming; None when the saved
    plan is as new. A block under way (`going`: item, start, end) stays as the saved plan has it."""
    placed = ahead(ctx.conn, ctx.user_id, saved)
    if placed is None:
        return None
    todo = {
        r["id"] for r in rows(ctx.conn, "SELECT id FROM items WHERE user_id = ? AND status = 'todo'", [ctx.user_id])
    }
    return [
        b
        for b in placed[1]
        if b.end_utc > ctx.now_utc
        and b.item_id in todo
        and not any(i == b.item_id and s < b.end_utc and b.start_utc < e for i, s, e in going)
    ]


def sittings(ctx: Ctx, lo: int, hi: int) -> list[BlockOut]:
    """What you timed between `lo` and `hi`, when you did it: the timer's records, one item's touching ones as one
    (a replan cuts a running timer's record in two). The running timer isn't one yet: the grid draws it live."""
    spans: list[list[int]] = []  # item id, start, end
    for r in rows(
        ctx.conn,
        "SELECT item_id, start_utc, end_utc FROM progress WHERE user_id = ? AND source = 'timer' AND start_utc "
        "IS NOT NULL AND end_utc IS NOT NULL AND end_utc > ? AND start_utc < ? ORDER BY item_id, start_utc",
        [ctx.user_id, format_utc(lo), format_utc(hi)],
    ):
        start, end = parse_utc(r["start_utc"]), parse_utc(r["end_utc"])
        if spans and spans[-1][0] == r["item_id"] and start <= spans[-1][2]:
            spans[-1][2] = max(spans[-1][2], end)
        elif end > start:
            spans.append([r["item_id"], start, end])
    out = [block_out(ctx, item_id, start, end) for item_id, start, end in sorted(spans, key=lambda s: s[1])]
    return [b.model_copy(update={"key": "S" + b.key[1:]}) for b in out]


def past_states(ctx: Ctx, blocks: list[BlockOut]) -> list[BlockOut]:
    """What became of each block that has ended: the item finished, or this block marked done (or, while unmarked
    blocks count as done, left unmarked) is done; a timer sitting of the item over it, timed; marked not done, or
    left unmarked while unmarked blocks are planned again, or mostly under other things you timed, missed; the item
    deleted or skipped, gone. Hours you logged over it make it done: a timed block isn't drawn, as its sitting is in
    its place, and logged hours have none (24 Dec)."""
    blocks = split_at_now(ctx, blocks)
    past = [b for b in blocks if b.end <= (ctx.local(ctx.now_text) or "")]
    if not past:
        return blocks
    ids = sorted({b.item_id for b in past})
    marks = ",".join("?" * len(ids))
    status = {r["id"]: r["status"] for r in rows(ctx.conn, f"SELECT id, status FROM items WHERE id IN ({marks})", ids)}
    lo = min(parse_utc(ctx.utc(b.start)) for b in past)
    recorded = rows(
        ctx.conn,
        f"SELECT item_id, source, minutes, start_utc, end_utc FROM progress WHERE item_id IN ({marks}) "
        "AND source IN ('timer', 'review') AND start_utc IS NOT NULL AND end_utc > ?",
        [*ids, format_utc(lo)],
    )
    counts = ctx.settings["planner"].assume_unreviewed == "done"
    sittings = sittings_between(ctx.conn, ctx.user_id, lo, ctx.now_utc, ctx.now_utc)
    on_timer = sittings_between(ctx.conn, ctx.user_id, lo, ctx.now_utc, ctx.now_utc, only_timed=True)
    background = background_ids(ctx.conn, ctx.user_id)
    states = {}
    for b in past:
        start, end = parse_utc(ctx.utc(b.start)), parse_utc(ctx.utc(b.end))
        over = [
            r
            for r in recorded
            if r["item_id"] == b.item_id and parse_utc(r["start_utc"]) < end and parse_utc(r["end_utc"]) > start
        ]
        timed = timed_over(b.item_id, start, end, sittings, background)
        if status.get(b.item_id) in ("dropped", "skipped"):
            states[b.key] = "gone"
        elif timed_over(b.item_id, start, end, on_timer, background) == OWN:
            states[b.key] = "timed"  # finished or not, the sitting is what happened there
        elif status.get(b.item_id) == "done" or timed == OWN:
            states[b.key] = "done"
        elif reviewed := [r for r in over if r["source"] == "review"]:
            states[b.key] = "done" if reviewed[-1]["minutes"] > 0 else "missed"
        else:  # mostly under other things you timed, it didn't happen
            states[b.key] = "done" if counts and timed is None else "missed"
    return [b.model_copy(update={"state": states[b.key]}) if b.key in states else b for b in blocks]


def later_start_only(ctx: Ctx, blocks: list[BlockOut]) -> list[BlockOut]:
    """Missed starts of something that runs by itself left out while a later start is planned: one Laundry on the
    calendar, not one for every quarter hour it could have been put on (1 Nov: "why are there three events named
    laundry"). With none planned, the missed one stays, to say so and to be marked done if you did start it."""
    ahead = {b.item_id for b in blocks if b.state is None}
    if not ahead:
        return blocks
    marks = ",".join("?" * len(ahead))
    runs = {
        r["id"] for r in rows(ctx.conn, f"SELECT id FROM items WHERE background = 1 AND id IN ({marks})", sorted(ahead))
    }
    return [b for b in blocks if not (b.state == "missed" and b.item_id in runs)]


def split_at_now(ctx: Ctx, blocks: list[BlockOut]) -> list[BlockOut]:
    """A block running across now, apart at the last quarter hour: what's gone of it is past (and says what became
    of it), the rest is still the plan. A replan keeps the two in one record, so 10–10:30 missed and 10:30–12:30
    planned read as one block from 10. Not the block you're timing: the timer shows that one."""
    timed = {r["item_id"] for r in rows(ctx.conn, "SELECT item_id FROM timer WHERE user_id = ?", [ctx.user_id])}
    cut = ctx.local(format_utc(ctx.now_utc // UNIT_MIN * UNIT_MIN)) or ""
    out = []
    for b in blocks:
        if b.start < cut < b.end and b.item_id not in timed:
            share = (parse_utc(ctx.utc(cut)) - parse_utc(ctx.utc(b.start))) / max(1, minutes_of_block(ctx, b))
            gone = {k: round(v * share) for k, v in b.cost.items()}
            out.append(b.model_copy(update={"end": cut, "cost": gone}))
            ahead = {k: v - gone[k] for k, v in b.cost.items()}
            out.append(b.model_copy(update={"key": f"T{b.item_id}@{cut}", "start": cut, "cost": ahead}))
        else:
            out.append(b)
    return out


def minutes_of_block(ctx: Ctx, b: BlockOut) -> int:
    return parse_utc(ctx.utc(b.end)) - parse_utc(ctx.utc(b.start))


PIN_STRENGTH = {None: 0, "preferred": 1, "locked": 2}


def coalesced(blocks: list[BlockOut]) -> list[BlockOut]:
    """Touching blocks of one item as one block. Every replan cuts the plan at that moment and the pieces stay in
    the record, so a sitting showed as 12:00–13:00, 13:00–13:15 and 13:15–14:00 side by side (M16). A pinned piece
    and an unpinned one of the same sitting are one block too, pinned as the stronger (27 Oct: a block you dragged
    next to the rest of its sitting showed as two)."""
    out: list[BlockOut] = []
    for b in blocks:
        last = out[-1] if out else None
        joins = last is not None and (last.item_id, last.end, last.tentative, last.state) == (
            b.item_id,
            b.start,
            b.tentative,
            b.state,
        )
        if last is not None and joins:
            cost = {k: last.cost.get(k, 0) + b.cost.get(k, 0) for k in last.cost.keys() | b.cost.keys()}
            pinned = max(last.pinned, b.pinned, key=lambda p: PIN_STRENGTH.get(p, 0))
            out[-1] = last.model_copy(update={"end": b.end, "cost": cost, "pinned": pinned})
        else:
            out.append(b)
    return out


def pin_kind(pins: list[dict[str, Any]], block: dict[str, Any]) -> str | None:
    """The kind of the newest pin under a block; a block elsewhere isn't pinned, though its item may be."""
    return next(
        (
            p["kind"]
            for p in pins
            if p["item_id"] == block["item_id"]
            and p["start_utc"] < block["end_utc"]
            and block["start_utc"] < p["end_utc"]
        ),
        None,
    )


@query("items")
def items(ctx: Ctx, inp: ItemsInput) -> list[ItemOut]:
    """Items, filtered, with progress and what's left."""
    sql = "SELECT * FROM items WHERE user_id = ? AND when_kind != 'fixed'"
    params: list[Any] = [ctx.user_id]
    if inp.status != "all":
        sql, params = sql + " AND status = ?", [*params, inp.status]
    done = done_by_item(ctx.conn, ctx.user_id)
    found = [item_from_row(r) for r in rows(ctx.conn, sql + " ORDER BY coalesce(due_utc, '9999'), id", params)]
    areas = area_names(ctx.conn, ctx.user_id)
    if inp.area:
        found = [i for i in found if i.area_id and areas.get(i.area_id, "").lower() == inp.area.lower()]
    if inp.text:
        found = [i for i in found if inp.text.lower() in i.title.lower()]
    waiting = waiting_on(ctx)
    out = [item_out(ctx, i, done[i.id or 0]) for i in found]
    return [o.model_copy(update={"waiting_on": waiting.get(o.id, [])}) for o in out]


@query("events")
def events(ctx: Ctx, inp: EventsInput) -> list[ItemOut]:
    """Calendar events whose title has the text, one per series (its next time, else its last), soonest first."""
    text = inp.text.strip().lower()
    if not text:
        return []
    now = format_utc(ctx.now_utc)
    best: dict[str, Any] = {}
    for r in rows(
        ctx.conn, "SELECT * FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status != 'dropped'", [ctx.user_id]
    ):
        if text not in r["title"].lower() or r["start_utc"] is None or ctx.hidden.calendar(r["id"]):
            continue
        series = f"s{r['series_id']}" if r["series_id"] is not None else f"i{r['id']}"
        was = best.get(series)
        if was is None or _closer(r["start_utc"], was["start_utc"], now):
            best[series] = r
    found = sorted(best.values(), key=lambda r: (r["start_utc"] < now, r["start_utc"] if r["start_utc"] >= now else ""))
    return [item_out(ctx, item_from_row(r)) for r in found[: max(1, inp.limit)]]


def _closer(start: str, other: str, now: str) -> bool:
    """Whether `start` is a better occurrence to show than `other`: the next one to come, else the latest gone."""
    if (start >= now) != (other >= now):
        return start >= now
    return start < other if start >= now else start > other


@query("item")
def item(ctx: Ctx, inp: ItemRef) -> ItemDetail:
    """One item with its blocks, progress and dependencies."""
    found = require_item(ctx, inp.id)
    saved = current_plan(ctx.conn, ctx.user_id)
    # a project's sessions are its steps' (23 Nov, the agreement check: a project whose steps had time said "Nothing
    # planned"), each named by its step
    ids = [inp.id, *steps_under(ctx, inp.id)]
    marks = ",".join("?" * len(ids))
    pins = rows(ctx.conn, f"SELECT * FROM pins WHERE item_id IN ({marks}) ORDER BY created_utc DESC", ids)  # noqa: S608
    blocks = [
        block_out(
            ctx,
            r["item_id"],
            parse_utc(r["start_utc"]),
            parse_utc(r["end_utc"]),
            json.loads(r["cost"]),
            whose=False,  # its own sessions, or its steps' under it
            pinned=pin_kind(pins, r),
        )
        for r in rows(
            ctx.conn,
            f"SELECT * FROM blocks WHERE plan_id = ? AND item_id IN ({marks}) ORDER BY start_utc",  # noqa: S608 (?s)
            [saved["id"] if saved else -1, *ids],
        )
    ]
    # What's ahead is the quick placement's until the replan lands, as on the calendar and in `now`
    begun = [r for r in blocks if r.start < (ctx.local(ctx.now_text) or "")]
    going = [(b.item_id, parse_utc(ctx.utc(b.start)), parse_utc(ctx.utc(b.end))) for b in begun]
    if (coming := to_come(ctx, saved, going)) is not None:
        blocks = begun + [
            block_out(ctx, b.item_id, b.start_utc, b.end_utc, b.cost, whose=False, pinned=b.pinned)
            for b in sorted(coming, key=lambda b: b.start_utc)
            if b.item_id in ids
        ]
    # What became of each that's over, as the calendar says it, and why nothing is ahead from those still ahead (23
    # Dec, the audit: a session gone by read "Planned", and hid "No room before its due")
    now_local = ctx.local(ctx.now_text) or ""
    over = [b for b in blocks if b.end <= now_local]
    ahead = [b for b in blocks if b.end > now_local]
    # one sitting is one block here too, as on the calendar (24 Dec, the audit)
    blocks = coalesced([*past_states(ctx, over), *ahead])
    progress = [
        {"source": r["source"], "minutes": r["minutes"], "start": ctx.local(r["start_utc"])}
        for r in rows(ctx.conn, "SELECT * FROM progress WHERE item_id = ? ORDER BY created_utc, id", [inp.id])
    ]
    deps = [
        {"depends_on_id": r["depends_on_id"], "fraction": r["fraction"], "lag_min": r["lag_min"]}
        for r in rows(ctx.conn, "SELECT * FROM dependencies WHERE item_id = ?", [inp.id])
    ]
    done = done_by_item(ctx.conn, ctx.user_id)[inp.id]
    # why it has no time, in the plan's words (the Projects page's: horizon.step_notes), never worked out here
    _, report = saved_plan(ctx)
    behind = {int(k): int(v) for k, v in (report.get("waiting") or {}).items()}
    note = None if ahead else step_notes(ctx, behind).get(str(inp.id))
    cut = prep_said(report.get("even_cut"), inp.id)  # your rule cut its prep with every exam's (planner/even_cut.py)
    behind, whole_to = stays_behind(ctx, found)
    return ItemDetail(
        item=item_out(ctx, found, done),
        stays_behind=behind,
        whole_to=whole_to,
        blocks=blocks,
        progress=progress,
        depends_on=deps,
        note=note,
        cut=cut,
        guess=GuessOut(minutes=guess.minutes, detail=guess.detail) if (guess := item_guess(ctx, found)) else None,
        left_if=left_if(found, with_running(ctx, inp.id, done), (found.duration_units or 0) * UNIT_MIN),
    )


def with_running(ctx: Ctx, item_id: int, done: Done) -> Done:
    """What's done of an item with the sitting being timed: its progress bar records it before it moves."""
    timer = running(ctx, item_id)
    return done.worked(elapsed_seconds(ctx, timer) // 60) if timer is not None else done


def steps_under(ctx: Ctx, root: int) -> list[int]:
    """Every step under `root`, however deep."""
    found, todo = [], [root]
    while todo:
        kids = [r["id"] for r in rows(ctx.conn, "SELECT id FROM items WHERE parent_id = ?", [todo.pop()])]
        found += kids
        todo += kids
    return found


@query("parse")
def parse_line(ctx: Ctx, inp: ParseInput) -> ParseOutput:
    """How a quick-add line reads, with a span per recognized token."""
    result = parse(
        inp.text,
        to_local(ctx.now_utc, ctx.tz),
        ctx.day_start,
        area_names(ctx.conn, ctx.user_id).values(),
        in_use(ctx.settings["presets"], ctx.settings["school"]),
    )
    spans = [{"start": s.start, "end": s.end, "kind": s.kind, "value": s.value} for s in result.spans]
    fields = dict(result.fields)
    title = fields.get("title") or ""
    if title and "start_local" not in fields:
        # What add will guess from the title, so the add box shows it as a chip you can change.
        if not fields.get("preset") and (
            preset := guess_preset(title, in_use(ctx.settings["presets"], ctx.settings["school"]))
        ):
            fields["preset"] = preset
        if not fields.get("area") and (tag := tag_said(ctx, title)):
            fields["area"] = tag
    guess = guess_as_typed(ctx, inp, fields)
    return ParseOutput(
        fields=fields,
        spans=spans,
        warnings=result.warnings,
        guess=GuessOut(minutes=guess.minutes, detail=guess.detail) if guess else None,
    )


def guess_as_typed(ctx: Ctx, box: ParseInput, line: dict[str, Any]) -> Guess | None:
    """The length Friday would give the line in the add box, with what you picked beside it; none once you gave one."""
    yours = not box.friday_decides and any(k in line for k in PARSED_UNITS)
    if yours or "start_local" in line or not line.get("title"):
        return None
    return guess_before_adding(
        ctx,
        {
            "title": line["title"],
            "due": line.get("due_local"),
            "preset": box.preset or line.get("preset"),
            "area": box.area if box.area is not None else line.get("area") or box.section_area,  # "" is No tag
        },
    )


@query("paces")
def paces(ctx: Ctx, inp: Empty) -> PacesOut:
    """Saved paces, the default, the dials in effect now, and when the current period ends."""
    periods = list(pace_periods(ctx.conn, ctx.user_id))
    saved = ctx.settings["paces"]
    dials = dials_on(ctx.today, periods, saved, ctx.settings["pace"].default, ctx.settings["pace"].weekly)
    period = next(
        (p for p in periods if p.start_date <= ctx.today and (p.end_date is None or ctx.today <= p.end_date)), None
    )
    return PacesOut(
        default=ctx.settings["pace"].default,
        paces={k: v.model_dump() for k, v in saved.items()},
        now_label=pace_label(dials, saved),
        now_dials=dials.model_dump(),
        period_end=period.end_date.isoformat() if period and period.end_date else None,
    )


NOT_SLIPPING = ("Routine", "Habit")  # a meal or a habit missed is missed, not late


def slipping(ctx: Ctx, saved: dict | None, late: set[int], no_room: Collection[int] = ()) -> list[LateItem]:
    """Work with a due the plan finishes after it, or doesn't plan at all though it's due in the plan's range: soft
    deadlines (readings) and anything hard the report doesn't already call late. Soonest due first. A project is
    judged by its steps, as the planner plans them: the project itself never (it has no blocks of its own, so it read
    "not planned" though its steps were planned days before its due, 13 Nov), and a step with no due of its own is due
    when its project is. `no_room`: what the plan says it has no room for before its due, said whatever sessions it has
    (23 Dec, the audit: with an hour of it this morning, the two hours that didn't fit were said nowhere). One added
    since the plan was begun has none yet because Friday hasn't looked: not said until it has (24 Dec, the audit: a
    to-do just added read "Friday has no time for it" till the next plan)."""
    if saved is None:
        return []
    behind = saved["generation"] < generation(ctx.conn, ctx.user_id)
    begun = format_utc(parse_utc(saved["created_utc"]) - math.ceil(saved["solve_seconds"] / 60))
    horizon_end = ctx.now_utc + ctx.settings["time"].horizon_days * 1440
    done = done_by_item(ctx.conn, ctx.user_id)
    projects = with_steps(ctx.conn, ctx.user_id)
    ongoing = ongoing_options(ctx.conn, ctx.user_id)
    out = []
    for r in rows(
        ctx.conn,
        "SELECT i.id, i.title, COALESCE(i.due_utc, p.due_utc) AS due_utc, i.preset, i.series_id, i.updated_utc, "
        "MAX(b.end_utc) AS last "
        "FROM items i LEFT JOIN items p ON p.id = i.parent_id "
        "LEFT JOIN blocks b ON b.item_id = i.id AND b.plan_id = ? "
        "WHERE i.user_id = ? AND i.status = 'todo' AND i.when_kind != 'fixed' "
        "AND COALESCE(i.due_utc, p.due_utc) IS NOT NULL "
        "AND i.amount != 'open' AND COALESCE(i.duration_units, 1) > 0 GROUP BY i.id",
        [saved["id"], ctx.user_id],
    ):
        if r["id"] in late or r["id"] in projects or r["preset"] in NOT_SLIPPING:
            continue
        if r["series_id"] is not None and str(r["series_id"]) in ongoing:
            continue  # an ongoing project's week isn't a deadline: what it falls short by carries into the next
        due = parse_utc(r["due_utc"])
        if r["last"] is not None and parse_utc(r["last"]) > due:
            hours = round((parse_utc(r["last"]) - due) / 60, 1)
            out.append(LateItem(item_id=r["id"], title=r["title"], due=ctx.local(r["due_utc"]), hours=hours))
        elif (
            (r["id"] in no_room or (r["last"] is None and not (behind and r["updated_utc"] >= begun)))
            and due <= horizon_end
            and (left_of(require_item(ctx, r["id"]), done[r["id"]]) or 0) > 0
        ):
            out.append(LateItem(item_id=r["id"], title=r["title"], due=ctx.local(r["due_utc"]), hours=0, planned=False))
    return sorted(out, key=lambda i: i.due or "9999")


def late_work(ctx: Ctx, saved: dict | None, report: dict[str, Any]) -> tuple[list[LateItem], list[LateItem]]:
    """The hard work the plan finishes after its due, and the rest it plans past its due or not at all (`slipping`),
    each soonest due first: what the Plan page's notes, To-do and What gives all name."""
    found = {  # a step with no due of its own is due when its project is, as the planner judged it late
        r["id"]: r
        for r in rows(
            ctx.conn,
            # only work still to do: until the next plan, the saved one still has finished or deleted work late
            # (23 Nov, the agreement check)
            "SELECT i.id, i.title, COALESCE(i.due_utc, p.due_utc) AS due_utc FROM items i "
            "LEFT JOIN items p ON p.id = i.parent_id WHERE i.user_id = ? AND i.status = 'todo'",
            [ctx.user_id],
        )
    }
    late_hours = {int(k): hours for k, hours in report.get("late_hours", {}).items() if int(k) in found}
    # what each waits for, when work with no room holds it up: said beside it on the Plan page (1 Dec: a step late
    # behind a soft step past its due, and nothing said why)
    behind = {int(k): int(v) for k, v in (report.get("waiting") or {}).items() if int(v) in found}
    late_items = sorted(
        (
            LateItem(
                item_id=k,
                title=found[k]["title"],
                due=ctx.local(found[k]["due_utc"]),
                hours=hours,
                waits_for=found[behind[k]]["title"] if k in behind else None,
            )
            for k, hours in late_hours.items()
        ),
        key=lambda i: i.due or "9999",
    )
    return late_items, [
        i.model_copy(update={"waits_for": found[behind[i.item_id]]["title"]}) if i.item_id in behind else i
        for i in slipping(ctx, saved, set(late_hours), {int(k) for k in report.get("no_room") or []})
    ]


def data_folder(conn: sqlite3.Connection) -> str:
    """Where Friday's data is kept, as you'd read it: your home folder is "~". Empty for a database in no folder."""
    file = next((r["file"] for r in conn.execute("PRAGMA database_list") if r["name"] == "main"), "")
    if not file:
        return ""
    folder, home = Path(file).resolve().parent, Path.home().resolve()
    return f"~/{folder.relative_to(home)}" if folder.is_relative_to(home) else str(folder)


@query("status")
def status(ctx: Ctx, inp: Empty) -> StatusOut:
    """The plan generation, the current plan, the timer and whether Friday is set up."""
    saved = current_plan(ctx.conn, ctx.user_id)
    timer = running(ctx)
    timer_out = timing(ctx, timer) if timer is not None else None
    ready = ctx.settings["time"].timezone is not None and ctx.settings["sleep"] is not None
    report = json.loads(saved["report"]) if saved else {}
    notices = report.get("notices", [])
    late_items, slipped = late_work(ctx, saved, report)
    return StatusOut(
        generation=generation(ctx.conn, ctx.user_id),
        plan_id=saved["id"] if saved else None,
        plan_generation=saved["generation"] if saved else None,
        timer=timer_out,
        alongside=[timing(ctx, t) for t in all_running(ctx) if timer is None or t["item_id"] != timer["item_id"]],
        settings_version=settings_version(ctx.conn, ctx.user_id),
        ready=ready,
        notices=notices,
        late=hours_by_name(ctx, {i.item_id: i.hours for i in late_items}),
        late_items=late_items,
        slipping=slipped,
        problems=list(kv_get(ctx.conn, "server_problems", {}, ctx.user_id).values()),
        decisions=decisions(ctx, report, late_items),
        config_keys=kv_get(ctx.conn, "config_keys", [], ctx.user_id),
        demo=bool(kv_get(ctx.conn, "demo", False, ctx.user_id)),
        removed=among.get(ctx.conn, among.REMOVED),
        server_pid=os.getpid(),
        server_build=os.environ.get("FRIDAY_APP_BUILD") or None,
        server_orphan=os.getppid() == 1,  # the app that started it quit without stopping it
        host="page" if in_page() else "linux" if linux_app.is_linux_app() else None,
        devices=in_page() or page_at() is not None,
        desktop_calendars=linux_app.desktop_calendars if linux_app.is_linux_app() else None,
        data_dir=data_folder(ctx.conn),
        suggestions=waiting_count(ctx),
    )


def waiting_count(ctx: Ctx) -> int:
    """Suggestions waiting in the inbox: not a repeating calendar event's times (they wait in Settings → Repeating),
    nor a hidden calendar's (planner/hidden.py)."""
    found = rows(
        ctx.conn,
        f"SELECT id FROM {ASKED} WHERE user_id = ? AND status = 'pending' "
        "AND (batch IS NULL OR batch NOT LIKE 'repeat:%')",
        [ctx.user_id],
    )
    return len([r for r in found if r["id"] not in ctx.hidden.suggestions])


@query("settings")
def settings(ctx: Ctx, inp: Empty) -> dict[str, Any]:
    """Every settings key with its value."""
    return {key: to_json(key, value) for key, value in ctx.settings.items()}


# Commands whose `id` is a to-do's or an event's. Another command's is a break's, a repeat's, a calendar's…, which may
# be the same number (tests/commands/test_item_history.py: a new command with an `id` is said to be one or the other).
NAMES_AN_ITEM = frozenset({
    "archived_ok", "archived_restore", "done", "drop", "edit", "event_calendar", "event_category", "event_choice",
    "event_hold", "event_keep", "go_on_without", "log", "pin", "progress", "reopen", "repeat", "sitting_delete",
    "sitting_edit", "skip", "start", "started_at", "step_any_time", "step_waits", "stop", "stuck", "unpin", "unshove",
})  # fmt: skip


@query("log_list")
def log_list(ctx: Ctx, inp: LogListInput) -> list[LogEntry]:
    """The latest commands, newest first."""
    sql, params = "SELECT * FROM command_log WHERE user_id = ?", [ctx.user_id]
    if inp.item_id is not None:
        # Commands name an item in their input, except `add`, whose result holds the new item. An `id` counts only in
        # those whose id is an item's (23 Dec, the audit: "vacation_edit · You" in a to-do's History).
        paths = ("input, '$.item_id'", "input, '$.depends_on_id'", "result, '$.item.id'")
        named = " OR ".join(f"json_extract({path}) = ?" for path in paths)
        its_id = f"(command IN ({', '.join('?' * len(NAMES_AN_ITEM))}) AND json_extract(input, '$.id') = ?)"
        # Taken back, an item's number goes to the next one made: what came before is the one's that had it (24 Dec,
        # the audit: Essay's History had "Call the dentist" added and edited in it)
        had_it = (
            "SELECT max(l.undone_by) FROM command_log l, json_each(l.undo) c WHERE l.user_id = ? "
            "AND l.undone_by IS NOT NULL AND json_extract(c.value, '$.table') = 'items' "
            "AND json_extract(c.value, '$.op') = 'insert' AND json_extract(c.value, '$.key.id') = ?"
        )
        sql = f"{sql} AND ({its_id} OR {named}) AND id > coalesce(({had_it}), 0)"
        params = [*params, *sorted(NAMES_AN_ITEM), inp.item_id, *[inp.item_id] * len(paths), ctx.user_id, inp.item_id]
    found = rows(ctx.conn, sql + " ORDER BY id DESC LIMIT ?", [*params, inp.limit])
    return [
        LogEntry(
            id=r["id"],
            at=ctx.local(r["at_utc"]) or "",
            actor=r["actor"],
            command=r["command"],
            input=json.loads(r["input"]),
            undone_by=r["undone_by"],
        )
        for r in found
    ]


@query("stats")
def stats(ctx: Ctx, inp: Empty) -> StatsOut:
    """This week's completions and hours, late items, and how actual times compare with estimates."""
    # From the start of this planning week (Settings' week start, at the day start), not a day before it.
    first = ctx.today - timedelta(days=(ctx.today.weekday() - ctx.settings["time"].grid_spec().week_start) % 7)
    since = format_utc(to_utc(local_midnight(first) + timedelta(minutes=ctx.day_start), ctx.tz))
    done = rows(ctx.conn, "SELECT * FROM completions WHERE user_id = ? AND completed_utc >= ?", [ctx.user_id, since])
    saved = current_plan(ctx.conn, ctx.user_id)
    late = len(json.loads(saved["report"]).get("late_hours", {})) if saved else 0
    estimated = [r for r in done if r["friday_estimate_units"]]
    ratio = (
        sum(r["actual_minutes"] for r in estimated) / sum(r["friday_estimate_units"] * 15 for r in estimated)
        if estimated
        else None
    )
    return StatsOut(
        done_this_week=len(done),
        hours_this_week=round(sum(r["actual_minutes"] for r in done) / 60, 1),
        late_items=late,
        estimate_ratio=round(ratio, 2) if ratio else None,
    )
