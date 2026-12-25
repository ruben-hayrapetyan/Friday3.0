"""The snapshot (DESIGN §15.1): everything a solve needs, read in one transaction, frozen and picklable.

Replans are reproducible from a saved snapshot: nothing after this point reads the database or the clock.
"""

import json
import sqlite3
from collections.abc import Callable, Container, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, time, timedelta
from statistics import median
from typing import Any

import numpy as np

from friday.core import steps, zones
from friday.core import vacations as breaks
from friday.core.calendars import left_out
from friday.core.db import one, rows
from friday.core.items import Item
from friday.core.pace import Dials, PacePeriod
from friday.core.rows import item_from_row
from friday.core.settings import breathing_room, minutes_of
from friday.core.time import (
    format_utc,
    parse_utc,
    planning_date,
    planning_day_start_utc,
    to_local,
    to_zoned,
    utc_minutes,
)
from friday.learn import guard
from friday.learn.sleep import NAP_USUAL_MIN, Mark, Night, evening_of, learn, night_of, nights_from, usual_nap
from friday.learn.state import loadings
from friday.planner.build import Spacing, night_times
from friday.planner.cushion import cushion, cushioned
from friday.planner.hidden import event_calendars, hidden_of, moving_to, with_their_repeats, written_to
from friday.planner.ongoing import carried_minutes, priorities, project_pacing
from friday.planner.progress import progress_rows, recorded_minutes
from friday.planner.store import (
    area_names,
    current_plan,
    event_links,
    generation,
    kv_get,
    load_settings,
    settings_version,
)


@dataclass(frozen=True)
class PinRow:
    id: int
    item_id: int
    start_utc: int
    end_utc: int
    kind: str
    want_min: int = 0  # an event's hold: the task's minutes, taken as whole slots from the first inside the span


@dataclass(frozen=True)
class BlockRow:
    item_id: int
    start_utc: int
    end_utc: int
    tentative: bool = False


@dataclass(frozen=True)
class SleepFacts:
    """What tracked sleep tells the planner (Settings → Schedule → Track my sleep; None while it's off)."""

    routine_min: dict[str, int]  # your morning routine, learned, by the morning's weekday
    slept_min: dict[date, int]  # each recorded night's sleep, by its evening
    woke_utc: int | None = None  # this morning's "I'm up"
    ready: bool = False  # this morning's "Ready to work", or a timer started since waking
    wind_down_min: dict[str, int] = field(default_factory=dict)  # done with work to bed, learned, by the evening
    done_utc: int | None = None  # tonight's first tap, "Done with work" or else "Going to bed": your evening's end
    done_night: date | None = None  # the night it ends, by its evening
    napped_min: dict[date, int] = field(default_factory=dict)  # naps, by their planning day
    slept_utc: int | None = None  # this morning's night: when you went to bed
    ready_utc: int | None = None  # this morning's "Ready to work" (or the first timer since waking)


@dataclass(frozen=True)
class Snapshot:
    user_id: int
    now_utc: int
    generation: int
    settings: dict[str, Any]
    settings_version: int
    items: tuple[Item, ...]  # todo flexible items, fixed items in range, and the parents of either
    dependencies: tuple[tuple[int, int, float, int], ...]  # item, depends on, fraction, lag
    pins: tuple[PinRow, ...]
    progress: dict[int, tuple[dict[str, Any], ...]]
    timer: tuple[int, int] | None  # item id, start
    day_overrides: dict[date, dict[str, Any]]
    pace_periods: tuple[PacePeriod, ...]
    areas: dict[int, str]
    reviewed_dates: frozenset[date]
    plan_id: int | None
    plan_blocks: tuple[BlockRow, ...]
    # The first replan after a pace switch loosens minimize_changes (to `pace.switch_stability`), and after a rule or
    # schedule change drops it: you asked for a different plan, so holding the old one would hide the change.
    next_stability: float | None
    log_since_plan: tuple[dict[str, Any], ...]  # the commands since the current plan, for the change list
    last_command_id: int  # the newest command this snapshot has seen
    multipliers: dict[str, float] = field(default_factory=dict)  # learned θ in effect (DESIGN §21.8)
    profile_version: int = 0  # 0: nothing learned yet
    weighed: dict[str, float] = field(default_factory=dict)  # each rule's weight now over the one you set (`weighed`)
    cold_once: bool = False  # the next solve starts afresh, not from the current plan (a picked other way)
    last_quotas: dict[int, dict[int, int]] = field(default_factory=dict)  # the current plan's weekly shares, by item
    spacing: Spacing | None = None  # how the current plan kept repeats apart (None: it didn't save it, or no plan)
    sleep: SleepFacts | None = None
    eating: tuple[int, int] | None = None  # the routine of the meal you're eating (Sleep & meals), and its start
    going: frozenset[int] = frozenset()  # optional events you said you'd go to this time (`event_keep`): walled off
    hidden: frozenset[int] = frozenset()  # events of calendars you hid (planner/hidden.py): never named, nor offered
    away: tuple[str, int, int] | None = None  # a nap or a snack now (`away`): what, since when, until when
    alongside: tuple[tuple[int, int], ...] = ()  # timed at once with `timer` (item id, start): their time counts
    # Repeats whose times are kept apart (planner/spacing.py): days between, and the last done time's start, end, due.
    series_gaps: dict[int, float] = field(default_factory=dict)
    series_last: dict[int, tuple[int, int, int | None]] = field(default_factory=dict)
    # Ongoing projects (planner/ongoing.py): a short week's minutes carried into this one, by item; priority weights,
    # by repeat.
    carried: dict[int, int] = field(default_factory=dict)
    priorities: dict[int, float] = field(default_factory=dict)
    project_pacing: dict[int, str] = field(default_factory=dict)  # a project's own pace (commands/project_options.py)
    project_order: dict[int, list[int]] = field(default_factory=dict)  # a project's steps as listed (`reorder`)
    any_time: frozenset[int] = frozenset()  # steps that don't wait for the one above (`step_any_time`, "More on")
    step_waits: dict[int, list[int]] = field(
        default_factory=dict
    )  # steps waiting for the ones you picked (`step_waits`)
    vacations: tuple[breaks.Vacation, ...] = ()  # your breaks (core/vacations.py)
    paused: frozenset[int] = frozenset()  # events a break pauses: kept, blocking no time, drawn paused
    finished: tuple[Item, ...] = ()  # worked on today and no longer to do: today's limits still count that time
    skipped: frozenset[int] = frozenset()  # events you said you're skipping: on your calendar, and you're not there


def series_spacing(conn: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    """Each spaced repeat's days between times, and its last done time: when its work began, ended and was due."""
    gaps = {
        r["id"]: float(r["min_gap_days"])
        for r in rows(
            conn, "SELECT id, min_gap_days FROM series WHERE user_id = ? AND min_gap_days IS NOT NULL", [user_id]
        )  # fmt: skip
    }
    last: dict[int, tuple[int, int, int | None]] = {}
    if gaps:
        done = rows(
            conn,
            f"SELECT i.id, i.series_id, i.due_utc, c.completed_utc, c.actual_minutes, "
            f"(SELECT min(p.start_utc) FROM progress p WHERE p.item_id = i.id) AS began, "
            f"(SELECT max(p.end_utc) FROM progress p WHERE p.item_id = i.id) AS ended FROM completions c "
            f"JOIN items i ON i.id = c.item_id WHERE c.user_id = ? AND i.series_id IN ({', '.join('?' * len(gaps))}) "
            f"ORDER BY c.completed_utc DESC",
            [user_id, *gaps],
        )
        for r in done:
            if r["series_id"] not in last:
                # When the work was done, as its timed or logged sessions say; else the done time less its length.
                end = parse_utc(r["ended"] or r["completed_utc"])
                began = parse_utc(r["began"]) if r["began"] else end - int(r["actual_minutes"] or 0)
                due = parse_utc(r["due_utc"]) if r["due_utc"] else None
                last[r["series_id"]] = (began, end, due)
    return {"series_gaps": gaps, "series_last": last}


def take_snapshot(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> Snapshot:
    conn.execute("BEGIN")
    try:
        return read_snapshot(conn, now_utc, user_id)
    finally:
        conn.execute("COMMIT")


def read_snapshot(conn: sqlite3.Connection, now_utc: int, user_id: int) -> Snapshot:
    yours = load_settings(conn, user_id)
    settings = with_learned_energy(conn, yours, user_id)
    settings = with_rule_wins(conn, with_picked_way(conn, now_utc, settings, user_id), user_id)
    theta = learned(conn, now_utc, settings, user_id)
    plan = current_plan(conn, user_id)
    plan_blocks = (
        tuple(
            BlockRow(r["item_id"], parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), bool(r["tentative"]))
            for r in rows(conn, "SELECT * FROM blocks WHERE plan_id = ?", [plan["id"]])
        )
        if plan
        else ()
    )
    progress = progress_rows(conn, user_id)
    items = snapshot_items(conn, now_utc, settings, user_id)
    timed = timers(conn, user_id)
    read = Snapshot(
        user_id=user_id,
        now_utc=now_utc,
        generation=generation(conn, user_id),
        settings=settings,
        settings_version=settings_version(conn, user_id),
        items=items,
        dependencies=tuple(
            (r["item_id"], r["depends_on_id"], r["fraction"], r["lag_min"])
            for r in rows(  # but what an event that's over, or gone, waited for
                conn,
                "SELECT * FROM dependencies WHERE user_id = ? AND item_id NOT IN (SELECT id FROM items WHERE "
                "user_id = ? AND when_kind = 'fixed' AND (status != 'todo' OR end_utc <= ?))",
                [user_id, user_id, format_utc(now_utc)],
            )
        ),
        pins=tuple(
            PinRow(r["id"], r["item_id"], parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), r["kind"])
            for r in rows(conn, "SELECT * FROM pins WHERE user_id = ? ORDER BY id", [user_id])
        ),
        progress={k: tuple(v) for k, v in progress.items()},
        timer=timed[-1] if timed else None,
        alongside=tuple(timed[:-1]),
        day_overrides=day_overrides(conn, user_id),
        pace_periods=pace_periods(conn, user_id),
        areas=area_names(conn, user_id),
        reviewed_dates=frozenset(
            date.fromisoformat(r["date"]) for r in rows(conn, "SELECT date FROM reviews WHERE user_id = ?", [user_id])
        ),
        plan_id=plan["id"] if plan else None,
        plan_blocks=plan_blocks,
        next_stability=kv_get(conn, "next_stability", None, user_id),
        cold_once=kv_get(conn, "next_cold", None, user_id) is not None,
        last_quotas={
            int(k): {int(w): int(u) for w, u in v.items()}
            for k, v in (json.loads(plan["report"]).get("quotas") or {}).items()
        }
        if plan
        else {},  # fmt: skip
        spacing=Spacing.read(json.loads(plan["report"]).get("spacing")) if plan else None,
        sleep=sleep_facts(conn, now_utc, settings, user_id),
        eating=eating(conn, user_id) if settings["meal_tracking"].on else None,
        away=away(conn, now_utc, settings, user_id),
        going=frozenset(kv_get(conn, "events_kept", [], user_id)),
        hidden=frozenset(hidden_of(conn, settings, user_id).events),
        skipped=skipped_events(conn, now_utc, settings["time"].timezone, user_id),
        **series_spacing(conn, user_id),
        priorities=priorities(conn, user_id),
        project_pacing=project_pacing(conn, user_id),
        project_order={int(k): list(v) for k, v in (kv_get(conn, "project_order", {}, user_id) or {}).items()},
        any_time=frozenset(kv_get(conn, "steps_any_time", [], user_id) or [])
        | frozenset(v for v in (kv_get(conn, "project_rest", {}, user_id) or {}).values() if v),
        step_waits=steps.read(kv_get(conn, steps.KEY, {}, user_id)),
        **theta,
        weighed=weighed(yours, settings, theta.get("multipliers", {})),
        vacations=breaks.load(conn, user_id, settings["breaks"]),
        finished=finished_today(conn, now_utc, settings, items, progress, plan_blocks),
        log_since_plan=log_since(conn, json.loads(plan["report"]).get("last_command_id", 0) if plan else 0, user_id),
        last_command_id=int(
            conn.execute("SELECT coalesce(max(id), 0) FROM command_log WHERE user_id = ?", [user_id]).fetchone()[0]
        ),
    )
    return with_what_is_done(conn, read)


def with_what_is_done(conn: sqlite3.Connection, read: Snapshot) -> Snapshot:
    """The snapshot with each held event given to its task for as long as the task has left, the events a break pauses,
    and what last week fell short by. What's done is counted from the snapshot, as the planner counts it: the blocks not
    reviewed yet and the running timer too (23 Dec, the audit: read from the recorded rows alone, a 2-hour to-do held
    in a longer event was given its whole length again every quarter hour, up to the event's end; and on Mondays an
    ongoing project asked for Sunday's hour a second time)."""
    from friday.planner.holds import held  # both build on what's defined here
    from friday.planner.prepare import as_it_stands, progress_minutes

    settings, user_id = read.settings, read.user_id
    set_up = settings["time"].timezone is not None  # nothing is planned, nor taken as done, before Friday is set up
    read = as_it_stands(read) if set_up else read
    done = progress_minutes(read)[0] if set_up else {k: recorded_minutes(list(v)) for k, v in read.progress.items()}
    pins = held(
        read.items,
        read.pins,
        event_holds(conn, user_id),
        done,
        read.now_utc,
        frozenset(kv_get(conn, "event_holds_loose", [], user_id) or []),
        room=room_by_task(settings["rules"], read.areas),
    )
    calendars = break_calendars(conn, user_id) if read.vacations else {}
    locked = breaks.locked_ahead(((p.item_id, p.kind, p.end_utc) for p in pins), read.now_utc)
    items, paused = breaks.on_break(read.items, read.vacations, settings, calendars, locked)
    carried = carried_minutes(conn, read.now_utc, user_id, done)
    return replace(read, items=items, pins=pins, paused=paused, carried=carried)


LEARN_DAYS = 56


def break_calendars(conn: sqlite3.Connection, user_id: int) -> dict[int, str]:
    """Each event's calendar, every time of a repeat on it included: what a break's pause reads."""
    return with_their_repeats(conn, event_calendars(conn, user_id))


def sleep_facts(conn: sqlite3.Connection, now_utc: int, settings: dict[str, Any], user_id: int) -> SleepFacts | None:
    """The last eight weeks of sleep taps, as the planner uses them: your routine, your nights, this morning."""
    tracking = settings["sleep_tracking"]
    tz = settings["time"].timezone
    if not tracking.on or settings["sleep"] is None or tz is None:
        return None
    since = format_utc(now_utc - LEARN_DAYS * 1440)
    # each in the zone it was tapped in, as the Sleep page reads them (19 Dec: after a move far east the nights didn't
    # group, and the planner lost the wind-down it had learned)
    kept = zones.history(conn, user_id)
    # on the clock each was written on (commands/registry.py zone_written)
    zoned = lambda r, t: to_zoned(parse_utc(r[t]), zones.zone_at(kept, parse_utc(r.get("created_utc") or r[t]), tz))  # noqa: E731
    marks = [
        Mark(r["id"], r["kind"], zoned(r, "at_utc"))
        for r in rows(conn, "SELECT * FROM sleep_marks WHERE user_id = ? AND at_utc >= ?", [user_id, since])
    ]
    timed = rows(
        conn,
        "SELECT start_utc, end_utc, created_utc FROM progress "
        "WHERE user_id = ? AND source = 'timer' AND start_utc >= ?",
        [user_id, since],
    )
    starts = [zoned(r, "start_utc") for r in timed]
    ends = [zoned(r, "end_utc") for r in timed if r["end_utc"]]
    day_start = minutes_of(settings["time"].day_start)
    nights = nights_from(marks, starts, day_start, ends)
    morning = nights.get(to_local(now_utc, tz).date() - timedelta(days=1))
    tonight_of = night_now(nights, now_utc, settings, day_overrides(conn, user_id))
    tonight = nights.get(tonight_of)
    ended = (tonight.done or tonight.bed) if tonight else None
    learned = learn(nights.values(), tracking.min_nights)
    napped: dict[date, int] = {}
    for r in rows(conn, "SELECT * FROM naps WHERE user_id = ? AND end_utc IS NOT NULL AND start_utc >= ?",
                  [user_id, since]):  # fmt: skip
        day = date.fromisoformat(r["date"])
        napped[day] = napped.get(day, 0) + parse_utc(r["end_utc"]) - parse_utc(r["start_utc"])
    return SleepFacts(
        routine_min=learned.routine_min,
        wind_down_min=learned.wind_down_min,
        # 14 Dec, the user: "when i hit going to bed, it then scheduled a task after i said i was going to be asleep":
        # "Done with work" was dropped once "Going to bed" was tapped, and the bed tap itself never read, so the evening
        # was open again until bedtime's margin. Either tap ends it; done comes first when both are there.
        done_utc=utc_minutes(ended.at) if ended else None,
        done_night=tonight_of if ended else None,
        slept_min={d: n.slept_min for d, n in nights.items() if n.slept_min is not None},
        woke_utc=utc_minutes(morning.up.at) if morning and morning.up else None,
        ready=bool(morning and morning.ready_at),
        napped_min=napped,
        slept_utc=utc_minutes(morning.bed.at) if morning and morning.bed else None,
        ready_utc=utc_minutes(morning.ready_at) if morning and morning.ready_at else None,
    )


def night_now(nights: dict[date, Night], now_utc: int, settings: dict[str, Any], overrides: dict[date, Any]) -> date:
    """The night you're in, by its evening: last night's until you're up or the time you wake has come, however far
    past the day's start that is, else tonight's (23 Dec, the audit: it was the planning day's, so a "Going to bed" at
    or after 4am, when the day starts, wasn't seen, and work was planned right after it)."""
    tz, day_start = settings["time"].timezone, minutes_of(settings["time"].day_start)
    at = to_local(now_utc, tz)
    night = night_of(at, day_start)
    here = nights.get(night)
    up = here is not None and here.up is not None
    if not up and now_utc < night_times(settings, overrides, night, tz, day_start)[1]:
        return night
    return evening_of(at, day_start)


def snapshot_items(conn: sqlite3.Connection, now_utc: int, settings: dict[str, Any], user_id: int) -> tuple[Item, ...]:
    """Todo items, plus fixed items from a day ago to past the allocator's horizon (with a week to spare)."""
    days = settings["time"].allocator_weeks * 7 + 7
    # where each is, as its card says: on its way to another calendar, there already (24 Dec, the audit: a class moved
    # to a calendar that takes your time was planned over)
    calendars = written_to(conn, user_id) | {k: link.calendar for k, link in event_links(conn, user_id).items()}
    calendars |= moving_to(conn, user_id)
    areas, memo = area_names(conn, user_id), {}
    found = rows(
        conn,
        "SELECT * FROM items WHERE user_id = ? AND status = 'todo' AND (when_kind != 'fixed' "
        "OR (end_utc > ? AND start_utc < ?))",
        [user_id, format_utc(now_utc - 1440), format_utc(now_utc + days * 1440)],
    )
    items = {}
    going = going_ids(conn, user_id)
    for r in found:
        item = busy_as_you_count(item_from_row(r), settings, calendars, going)
        area = areas.get(item.area_id) if item.area_id is not None else None
        factor = cushion(conn, area, item.preset, now_utc, settings, user_id, memo) if item.when != "fixed" else 1.0
        items[r["id"]] = cushioned(item, factor)
    missing = {i.parent_id for i in items.values() if i.parent_id is not None} - set(items)
    while missing:
        parents = rows(conn, f"SELECT * FROM items WHERE id IN ({', '.join('?' * len(missing))})", list(missing))
        items |= {r["id"]: item_from_row(r) for r in parents}
        missing = {i.parent_id for i in items.values() if i.parent_id is not None} - set(items)
    return tuple(items[k] for k in sorted(without_finished_projects(items, with_steps(conn, user_id))))


def finished_today(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    items: tuple[Item, ...],
    progress: dict[int, list[dict[str, Any]]],
    blocks: tuple[BlockRow, ...],
) -> tuple[Item, ...]:
    """What you've worked on today that isn't among the items to plan: done since, or put off."""
    time = settings["time"]
    if time.timezone is None:  # Friday isn't set up yet: there's no today
        return ()
    start = minutes_of(time.day_start)
    since = planning_day_start_utc(planning_date(now_utc, time.timezone, start), time.timezone, start)
    worked = {k for k, found in progress.items() if any(r["start_utc"] and parse_utc(r["start_utc"]) >= since
                                                        for r in found)}  # fmt: skip
    worked |= {b.item_id for b in blocks if since <= b.start_utc < now_utc}  # a block taken as done counts too
    gone = sorted(worked - {i.id for i in items})
    if not gone:
        return ()
    found = rows(conn, f"SELECT * FROM items WHERE id IN ({', '.join('?' * len(gone))}) ORDER BY id", gone)
    return tuple(item_from_row(r) for r in found)


def without_finished_projects(items: dict[int, Item], projects: set[int]) -> dict[int, Item]:
    """Less the projects with nothing left in them: once a project's steps are all done, the planner would plan its own
    length as work (13 Nov: 6h15 of "CDJ Article" planned after its three steps were ticked off). Leaving one out can
    leave the project around it with nothing left too, so until none is."""
    items = dict(items)
    while True:
        parents = {i.parent_id for i in items.values() if i.parent_id is not None}
        finished = [k for k, i in items.items() if k in projects and k not in parents and i.when != "fixed"]
        if not finished:
            return items
        for k in finished:
            del items[k]


def with_steps(conn: sqlite3.Connection, user_id: int) -> set[int]:
    """Items with steps in them (a project): their steps are their work, so the item itself is never planned and never
    late or unplanned on its own; it is judged by its steps (13 Nov: a project whose steps were all planned days before
    its due was called "not planned before it's due"). A step done still counts; one deleted doesn't."""
    found = rows(
        conn,
        "SELECT DISTINCT parent_id FROM items WHERE user_id = ? AND parent_id IS NOT NULL AND status != 'dropped'",
        [user_id],
    )
    return {r["parent_id"] for r in found}


def event_holds(conn: sqlite3.Connection, user_id: int) -> dict[int, int]:
    """Each event that holds a task's time, and the task (`event_hold`)."""
    return {int(e): int(t) for e, t in (kv_get(conn, "event_holds", {}, user_id) or {}).items()}


EVENTS_GOING = "events_going"  # kv: the events marked free in their calendar that you said you're going to (ids)
# kv: titles of events you go to, never offered to skip (What gives; rating.event_going). Kept in events_going too
# before 24 Nov, where ids and titles mixed and sorting them crashed: each reads its own kind from there as well.
EVENTS_YOU_GO_TO = "events_you_go_to"
# kv: the whole-day events you skip that kept their day from work, by id: going again, they keep it again (24 Dec, the
# user's answer; rating.event_choice). One that never kept its day has nothing to skip.
EVENTS_SKIPPED = "events_skipped"


def going_ids(conn: sqlite3.Connection, user_id: int = 1) -> set[int]:
    """The free events you said you're going to, by id (titles saved there before 24 Nov left out)."""
    return {e for e in kv_get(conn, EVENTS_GOING, [], user_id) or [] if isinstance(e, int)}


def skipped_events(conn: sqlite3.Connection, now_utc: int, tz: str | None, user_id: int) -> frozenset[int]:
    """The events ahead, and a day back, that you said you're skipping: they take none of your time, and not because you
    work through them, or as a whole day's never does (what an event's card says: commands/fields.event_facts)."""
    if tz is None:
        return frozenset()
    through = set(kv_get(conn, "events_through", [], user_id) or [])
    midnight = lambda t: to_local(parse_utc(t), tz).time() == time.min  # noqa: E731
    return frozenset(
        r["id"]
        for r in rows(
            conn,
            "SELECT id, start_utc, end_utc FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status = 'todo' "
            "AND blocks_time = 0 AND end_utc > ?",
            [user_id, format_utc(now_utc - 1440)],
        )
        if r["id"] not in through and not (midnight(r["start_utc"]) and midnight(r["end_utc"]))
    )


def due_of(snapshot: Snapshot, item: Item) -> int | None:
    """The due a to-do is held to: its own, else its project's, as the planner has it (build.window; 23 Dec, the audit:
    a late step of a project due Friday was offered no events, and a "later" due of tomorrow)."""
    parent = next((i for i in snapshot.items if i.id == item.parent_id), None) if item.parent_id is not None else None
    due = item.due_utc or (parent.due_utc if parent is not None else None)
    return parse_utc(due) if due else None


def gone_to_titles(conn: sqlite3.Connection, user_id: int = 1) -> set[str]:
    """The events you go to, by title key: their own list, and those saved among the ids before 24 Nov."""
    old = [e for e in kv_get(conn, EVENTS_GOING, [], user_id) or [] if isinstance(e, str)]
    return set(old) | set(kv_get(conn, EVENTS_YOU_GO_TO, [], user_id) or [])


def busy_as_you_count(
    item: Item, settings: dict[str, Any], calendars: dict[int, str], going: Container[int] = ()
) -> Item:
    """An event left out of planning (a due reminder, marked free, filtered, a calendar of room bookings)
    is kept in the snapshot but blocks no time; one marked free that you said you're going to blocks it."""
    if item.when != "fixed" or not item.blocks_time:
        return item
    reason = left_out(item.title, calendars.get(item.id or 0), item.free, settings["categories"], settings["busy"])
    if reason == "free" and item.id in going:
        return item
    return replace(item, blocks_time=False) if reason else item


def timers(conn: sqlite3.Connection, user_id: int) -> list[tuple[int, int]]:
    """Each timer (item id, start), the one started last last: "the timer"."""
    found = conn.execute("SELECT item_id, start_utc FROM timer WHERE user_id = ? ORDER BY start_utc, rowid", [user_id])
    return [(r["item_id"], parse_utc(r["start_utc"])) for r in found]


def eating(conn: sqlite3.Connection, user_id: int) -> tuple[int, int] | None:
    found = conn.execute(
        "SELECT item_id, start_utc FROM meals WHERE user_id = ? AND end_utc IS NULL AND start_utc IS NOT NULL "
        "AND skipped = 0 AND item_id IS NOT NULL ORDER BY start_utc DESC, id DESC LIMIT 1",
        [user_id],
    ).fetchone()
    return (found["item_id"], parse_utc(found["start_utc"])) if found else None


FORGOTTEN_MIN = 3 * 60  # a nap or a snack running this long was a tap forgotten: nothing is held for it
MEAL_USUAL_MIN = {"snack": 15}  # a meal's length until you've had a few (else half an hour)


def away(conn: sqlite3.Connection, now_utc: int, settings: dict[str, Any], user_id: int) -> tuple[str, int, int] | None:
    """What you're doing now that no planned item stands for (29 Oct: naps and snacks): a nap, or a meal with no
    routine of its name (a snack, a breakfast you don't plan), since when and until it should end: as long as you
    usually nap, or take over that meal."""
    since = format_utc(now_utc - LEARN_DAYS * 1440)
    nap = settings["sleep_tracking"].on and one(
        conn, "SELECT max(start_utc) AS start_utc FROM naps WHERE user_id = ? AND end_utc IS NULL", [user_id]
    )
    if nap and nap["start_utc"] and now_utc - (start := parse_utc(nap["start_utc"])) <= FORGOTTEN_MIN:
        found = rows(
            conn,
            "SELECT start_utc, end_utc FROM naps WHERE user_id = ? AND end_utc IS NOT NULL AND start_utc >= ?",
            [user_id, since],
        )
        usual = usual_nap(parse_utc(r["end_utc"]) - parse_utc(r["start_utc"]) for r in found) or NAP_USUAL_MIN
        return ("Nap", start, start + usual)
    meal = settings["meal_tracking"].on and one(
        conn,
        "SELECT kind, start_utc FROM meals WHERE user_id = ? AND end_utc IS NULL AND start_utc IS NOT NULL "
        "AND skipped = 0 AND item_id IS NULL ORDER BY start_utc DESC, id DESC LIMIT 1",
        [user_id],
    )
    if meal and now_utc - (start := parse_utc(meal["start_utc"])) <= FORGOTTEN_MIN:
        lengths = [
            parse_utc(r["end_utc"]) - parse_utc(r["start_utc"])
            for r in rows(
                conn,
                "SELECT start_utc, end_utc FROM meals WHERE user_id = ? AND kind = ? AND end_utc IS NOT NULL "
                "AND start_utc >= ?",
                [user_id, meal["kind"], since],
            )
        ]
        usual = round(median(lengths)) if len(lengths) >= 3 else MEAL_USUAL_MIN.get(meal["kind"], 30)
        return (meal["kind"].capitalize(), start, start + usual)
    return None


def with_picked_way(conn: sqlite3.Connection, now_utc: int, settings: dict[str, Any], user_id: int) -> dict[str, Any]:
    """The rules' weights as the other way you picked had them, for a week, while what you learned
    from the pick catches up."""
    way = kv_get(conn, "other_way", None, user_id)
    if not way or parse_utc(way["until"]) <= now_utc:
        return settings
    return picked(settings, way["weights"], way.get("seed", 0))


WIN = 3.0  # an answer to "Which should win?": the winner weighs ×3, the other ÷3


def with_rule_wins(conn: sqlite3.Connection, settings: dict[str, Any], user_id: int) -> dict[str, Any]:
    """The rules' weights with your answers to "Which should win?", each for its pair of rules."""
    names = {r.name for r in settings["rules"]}
    factors: dict[str, float] = {}
    for answer in kv_get(conn, "rule_wins", [], user_id):
        winner, loser = answer["winner"], answer["loser"]
        if winner in names and loser in names:
            factors[winner] = factors.get(winner, 1.0) * WIN
            factors[loser] = factors.get(loser, 1.0) / WIN
    return picked(settings, factors, 0) if factors else settings


def picked(settings: dict[str, Any], factors: dict[str, float], seed: int) -> dict[str, Any]:
    """Settings as another way plans with them: each rule's weight times its factor, and the search seed moved on."""
    rules = tuple(r.model_copy(update={"weight": r.weight * factors.get(r.name, 1.0)}) for r in settings["rules"])
    engine = settings["engine"].model_copy(update={"seed": settings["engine"].seed + seed})
    return settings | {"rules": rules, "engine": engine}


def with_learned_energy(conn: sqlite3.Connection, settings: dict[str, Any], user_id: int) -> dict[str, Any]:
    """Your energy map plus the learned prices (§21.7), in auto mode or once you approved them."""
    kept = kv_get(conn, "learned_energy", None, user_id)
    mode = settings["learn"].energy
    if not kept or mode == "off" or (mode == "suggest" and not kept.get("approved")):
        return settings
    mine, learned = settings["energy_map"], kept["prices"]
    summed = tuple(
        tuple(a + b for a, b in zip(row, extra, strict=True)) for row, extra in zip(mine, learned, strict=True)
    )
    return settings | {"energy_map": summed}


def learned(conn: sqlite3.Connection, now_utc: int, settings: dict[str, Any], user_id: int) -> dict[str, Any]:
    """The active learned profile's multipliers: θ, times the state units' effect while state inference is on, its
    gate is open and no pace was picked for today (a picked pace always wins, §21.3)."""
    if settings["learn"].weights == "off":
        return {}
    found = one(
        conn,
        "SELECT * FROM learned_profile WHERE user_id = ? AND status = 'active' ORDER BY version DESC LIMIT 1",
        [user_id],
    )
    if found is None:
        return {}
    held, freed = kv_get(conn, guard.HELD, [], user_id) or [], kv_get(conn, guard.FREED, [], user_id) or []
    # never past what you said; none learned (a profile saved null before 23 Nov's fix) is the weights as you set them
    theta = guard.guarded(json.loads(found["theta"]) or {}, settings["rules"], held, freed)
    state = json.loads(found["state"]) if found["state"] else None
    today = planning_date(now_utc, settings["time"].timezone, minutes_of(settings["time"].day_start))
    paced = any(
        p.start_date <= today and (p.end_date is None or today <= p.end_date) for p in pace_periods(conn, user_id)
    )
    if settings["learn"].state_inference == "on" and state and state.get("on") and not paced:
        rules = tuple(theta)
        effect = np.exp(np.clip(np.array(state["h"]) @ loadings(rules), -5, 5))
        theta = {r: t * float(e) for r, t, e in zip(rules, theta.values(), effect, strict=True)}
    return {"multipliers": theta, "profile_version": int(found["version"])}


def weighed(yours: dict[str, Any], settings: dict[str, Any], theta: dict[str, float]) -> dict[str, float]:
    """What each rule's weight as you set it is multiplied by in the plan being made: a picked way's and "Which should
    win?" factors, times what's learned; only those that aren't 1. A plan's points hold it, and learning wants them at
    the weights you set (learn/preferences.py), so each plan's report says it and what's learned from the plan divides
    by it (23 Dec, the audit: every move made after you took what Friday had learned was read as if at your own
    weights, and pulled the learned ones back)."""
    set_by_you = {r.name: r.weight for r in yours["rules"]}
    times = {r.name: r.weight / (set_by_you.get(r.name) or r.weight or 1.0) * theta.get(r.name, 1.0)
             for r in settings["rules"]}  # fmt: skip
    return {name: t for name, t in times.items() if t and abs(t - 1) > 1e-9}


def at_your_weights(
    totals: dict[str, int], rules: Iterable[str], scale: int, times: dict[str, float]
) -> dict[str, float]:
    """Each rule's points in a plan as they'd be at the weights you set: what learning compares plans by."""
    return {r: totals.get(r, 0) / scale / times.get(r, 1.0) for r in rules}


def day_overrides(conn: sqlite3.Connection, user_id: int) -> dict[date, dict[str, Any]]:
    return {
        date.fromisoformat(r["date"]): {
            k: r[k] for k in ("bedtime", "wake", "margin_min", "cap_hours", "break_extra_min")
        }
        for r in rows(conn, "SELECT * FROM day_overrides WHERE user_id = ?", [user_id])
    }


def pace_periods(conn: sqlite3.Connection, user_id: int) -> tuple[PacePeriod, ...]:
    return tuple(
        PacePeriod(
            r["pace_name"],
            Dials.model_validate(json.loads(r["dials"])),
            date.fromisoformat(r["start_date"]),
            date.fromisoformat(r["end_date"]) if r["end_date"] else None,
        )
        for r in rows(conn, "SELECT * FROM pace_periods WHERE user_id = ? ORDER BY start_date", [user_id])
    )


def log_since(conn: sqlite3.Connection, after_id: int, user_id: int) -> tuple[dict[str, Any], ...]:
    found = rows(
        conn,
        "SELECT id, actor, command, input FROM command_log WHERE user_id = ? AND id > ? "
        "AND undo IS NOT NULL ORDER BY id",
        [user_id, after_id],
    )
    return tuple(r | {"input": json.loads(r["input"])} for r in found)


def room_by_task(rules: list, areas: dict[int, str]) -> Callable[[Item], int]:
    """A task's breathing room in minutes, by its area's name and its kind (core/settings.breathing_room)."""
    room_of = breathing_room(rules)
    return lambda task: room_of(areas.get(task.area_id or 0), task.preset)
