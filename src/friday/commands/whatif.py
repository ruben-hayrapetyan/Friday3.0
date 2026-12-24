"""What if: changes staged on the calendar (an event added or moved, a task, an optional event skipped, a shove, a
rule) tried together on a copy of your plan, and kept only when you say so.

- `whatif` applies the staged changes in one transaction that is always rolled back (`registry.tried_many`), plans
  the week with them as a replan would and without them, side by side (the plan without them is kept per plan
  generation, so staging one more change plans once), and answers with the calendar as it would be (the plan query
  itself, run on the trial plan written in a second rolled-back transaction) and what the changes cost together:
  work that would end later past its due, days whose work ends later, optional events given up, blocks that move.
  Each change also gets the quick deadline check on top of the ones before it, so you can see which one does it.
- `whatif_shove` is what a shove asks before it's tried, the changes tried so far counted; your answer is what is
  tried, said on its line, and kept.
- `whatif_keep` makes them all, in order, as one command: one Undo takes them all back.

An item a staged change makes has no id until it's made, so a later change naming it (moving the event you just
added) uses a placeholder: -(1000 × that change's place + the item's place + 1), resolved each time they're tried.
"""

import json
import sqlite3
import threading
import time
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import numpy as np

from friday.api.commands import (
    MustDo,
    RangeInput,
    WhatIfChange,
    WhatIfInput,
    WhatIfKeepInput,
    WhatIfKept,
    WhatIfShoveInput,
    WhatIfShoveOut,
)
from friday.api.types import Empty
from friday.api.views import FitLate, PlanOut, WhatIfChangeOut, WhatIfDay, WhatIfOut, WhatIfReadyOut
from friday.commands.fitting import (
    best_case,
    deadlines,
    dues_ahead,
    hours,
    late_hours,
    late_words,
    later_by,
    nothing_later,
    shorter,
    soft_past,
)
from friday.commands.registry import REGISTRY, Ctx, Tried, as_tried, command, query, tried_many
from friday.commands.series import is_external, rule_from
from friday.commands.shove import clearing, listed, parse_range, spans_of, spoken
from friday.commands.writer import Writer
from friday.core.dates import day_words, moment_words
from friday.core.db import rows
from friday.core.items import FieldError, Item
from friday.core.recurrence import describe
from friday.core.rule_text import read, sentence
from friday.core.settings import minutes_of
from friday.core.time import clock_time, clock_times, format_local, parse_utc, planning_date, to_local
from friday.planner.assemble import AssembledPlan, PlannedBlock
from friday.planner.build import id_of
from friday.planner.service import plan_snapshot, trying, write_plan
from friday.planner.snapshot import BlockRow, Snapshot, read_snapshot, take_snapshot
from friday.planner.store import current_plan, load_settings

PLACE = 1000
ID_KEYS = {"id", "item_id", "depends_on_id", "ids"}
EACH_UP_TO = 8  # changes each checked on their own; more, and only all of them together
LATER_BY = 15  # minutes a day's work must end later to count
NOISE_H = 0.25  # hours a finish must move past its due to count as later (or sooner)
BEFORE: dict[tuple[str, int, int], tuple[int, AssembledPlan]] = {}  # (database, user, generation) → (now, plan)
# One try at a time, and only the newest: changes made in quick succession (drag, drag, drag) each ask, and a try
# still waiting when a newer one comes gives way rather than spend 20 seconds on an answer no one will see.
LATEST: dict[tuple[str, int], int] = {}
# and one still solving when a newer one comes stops at its next check (between the allocator's rounds, every 50k
# steps of the search): it had run to the end, minutes on a user's week, while the newer one waited (20 Nov)
STOPS: dict[tuple[str, int], np.ndarray] = {}
SOLVING = threading.Lock()
COUNTING = threading.Lock()
# what each shove would make late, as its question said it, by the changes before it: its line in What if says the same
LATE: dict[str, list[MustDo]] = {}
LATE_KEPT = 50
KEPT_MIN = 10  # how long the plan without the changes stays good for the same generation
SAVED_FRESH_MIN = 30  # your saved plan stands for the plan without the changes while it's this fresh


# What you'll do about an event: its choice, or whether you go to an optional one
REPLACED = "a newer try replaced this one"  # the page asks again by itself on these words (whatif/store.ts)
ANSWERS = {
    "going": "Go to", "through": "Work through", "skip": "Skip", True: "Go to", False: "Let Friday decide on",
}  # fmt: skip


def placeholder(change: int, item: int) -> int:
    return -(PLACE * change + item + 1)


def resolved(value: Any, made: list[list[int]], key: str = "") -> Any:
    """A staged change's input with the placeholders for items made by earlier changes put as their ids."""
    if isinstance(value, dict):
        return {k: resolved(v, made, k) for k, v in value.items()}
    if isinstance(value, list):
        return [resolved(v, made, key) for v in value]
    if key in ID_KEYS and isinstance(value, int) and value < 0:
        change, item = divmod(-value - 1, PLACE)
        if change < len(made) and item < len(made[change]):
            return made[change][item]
        raise FieldError(key, "that's an item from a change that was taken out")
    return value


def staged(changes: list[WhatIfChange]) -> list[tuple[str, dict[str, Any]]]:
    return [(c.command, c.input) for c in changes]


def resolver(payload: dict[str, Any], done: list[Tried]) -> dict[str, Any]:
    return resolved(payload, [t.created for t in done])


@query("whatif")
def whatif(ctx: Ctx, inp: WhatIfInput) -> WhatIfOut:
    """What if: the calendar with these changes, and what they'd cost together; nothing is kept."""
    began = time.perf_counter()
    who = (str(ctx.conn.execute("PRAGMA database_list").fetchone()[2]), ctx.user_id)
    with COUNTING:
        mine = LATEST[who] = LATEST.get(who, 0) + 1
        if who in STOPS:
            STOPS[who][0] = 1
    changes = staged(inp.changes)
    before = take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id)
    look = lambda conn, done: (done, read_snapshot(conn, ctx.now_utc, ctx.user_id), rules_of(conn, done))  # noqa: E731
    each = (lambda conn: read_snapshot(conn, ctx.now_utc, ctx.user_id)) if len(changes) <= EACH_UP_TO else None
    (done, after, rules), steps = tried_many(ctx.conn, changes, look, now_utc=ctx.now_utc, user_id=ctx.user_id,
                                             each=each, resolve=resolver)  # fmt: skip
    with SOLVING, trying():
        stop = np.zeros(1, dtype=np.int64)
        with COUNTING:
            if LATEST.get(who) != mine:
                raise FieldError("changes", REPLACED)
            STOPS[who] = stop
        try:
            was = without(ctx, before, stop)
            plan = planned_from(was, after, stop)
        finally:
            with COUNTING:
                if STOPS.get(who) is stop:
                    del STOPS[who]
        if stop[0]:
            raise FieldError("changes", REPLACED)
    shown, again = trial_plan(ctx, changes, after, plan, inp)
    if [t.created for t in again] != [t.created for t in done]:  # something was added meanwhile: ids moved on
        raise FieldError("changes", "your plan changed while Friday tried this; try again")
    titles = {i.id: i for i in before.items} | {i.id: i for i in after.items}
    outs = []
    # each change beside things as they were just before it, and just after
    snapshots = [before, *steps] if steps else [before, after]
    states = [{i.id: i for i in s.items} for s in snapshots]
    for n, ((name, payload), t) in enumerate(zip(changes, done, strict=True)):
        try:
            given = resolved(payload, [d.created for d in done[:n]])
        except FieldError:
            given = payload
        earlier, now = states[n : n + 2] if steps else states
        words = said(ctx, name, given, t, titles, earlier, now)
        if name == "shove" and not t.error:
            nth = n if steps else 0
            words += shove_said(ctx, before.generation, changes[:n], given, snapshots[nth], snapshots[nth + 1])
        repeat = first_time(ctx, t, now, rules) if name in ("add", "series_add") else {}
        outs.append(WhatIfChangeOut(said=words, error=t.error, created=t.created, changed=t.changed, **repeat))
    if steps:
        for out, earlier, now, t in zip(outs, [before, *steps[:-1]], steps, done, strict=True):
            out.late = [] if t.error else newly_short(earlier, now, titles)
    return summed(ctx, before, after, was, plan, shown, outs, inp, began)


@query("whatif_ready")
def whatif_ready(ctx: Ctx, inp: Empty) -> WhatIfReadyOut:
    """The plan without your changes, made as What if opens: the first change tried then plans once, not twice (20
    Nov: on a user's week the two took 22 s). The same plan a try would make (`without`), kept for it the same way;
    your saved plan when it's current, with nothing to plan."""
    with SOLVING, trying():
        before = take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id)
        key = (str(ctx.conn.execute("PRAGMA database_list").fetchone()[2]), ctx.user_id, before.generation)
        had = key in BEFORE
        saved = current_plan(ctx.conn, ctx.user_id)
        current = saved is not None and saved["status"] == "current" and saved["generation"] == before.generation
        without(ctx, before)
        return WhatIfReadyOut(planned=not had and not current and key in BEFORE)


def without(ctx: Ctx, before: Snapshot, stop: np.ndarray | None = None) -> AssembledPlan:
    """The week without the changes: your plan as it is when nothing has changed since it was made (what you see,
    and no solve), else planned now as a replan would, kept per generation."""
    saved = current_plan(ctx.conn, ctx.user_id)
    if (
        saved is not None
        and saved["status"] == "current"
        and saved["generation"] == before.generation
        and ctx.now_utc - parse_utc(saved["created_utc"]) <= SAVED_FRESH_MIN
    ):
        return as_assembled(ctx, saved)
    key = (str(ctx.conn.execute("PRAGMA database_list").fetchone()[2]), ctx.user_id, before.generation)
    found = BEFORE.get(key)
    if found is not None and abs(found[0] - ctx.now_utc) <= KEPT_MIN:
        return found[1]
    plan = plan_snapshot(before, True, stop)
    if stop is not None and stop[0]:
        return plan  # cut short by a newer try: never kept as the plan without the changes
    BEFORE.clear()  # one at a time: an older generation is no use again
    BEFORE[key] = (ctx.now_utc, plan)
    return plan


def planned_from(was: AssembledPlan, after: Snapshot, stop: np.ndarray | None = None) -> AssembledPlan:
    """`after` planned starting from `was`, the plan without the changes, so what moves is what the changes move: two
    plans made apart on a full week wandered apart on their own (one dinner "moved" 49 blocks and slid overdue
    readings by days). What if and a command's full preview (`registry.full_preview`) both plan this way.

    Blocks begun before now stay as they were: they're what counts as done (prepare.py `progress_minutes`). `was`
    holds none (a plan begins at now), and with them gone a lab writeup worked 8:30–10:30 was planned again at 3pm:
    a call added for 9pm "made Wednesday's work end later", 12pm to 5pm (19 Nov)."""
    begun = tuple(b for b in after.plan_blocks if b.start_utc < after.now_utc)
    ahead = tuple(
        BlockRow(b.item_id, b.start_utc, b.end_utc, b.tentative) for b in was.blocks if b.start_utc >= after.now_utc
    )
    if stop is not None and stop[0]:
        return was  # a newer try came: not planned again
    return plan_snapshot(replace(after, plan_blocks=begun + ahead), True, stop)


def as_assembled(ctx: Ctx, saved: dict[str, Any]) -> AssembledPlan:
    """The saved plan's blocks from now on, and its report, as a solve would give them."""
    found = rows(
        ctx.conn,
        "SELECT item_id, start_utc, end_utc, tentative FROM blocks WHERE plan_id = ? AND end_utc > ? "
        "ORDER BY start_utc",
        [saved["id"], ctx.now_text],
    )
    blocks = [
        PlannedBlock(r["item_id"], parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), {}, bool(r["tentative"]))
        for r in found
    ]
    report = json.loads(saved["report"] or "{}")
    stages = json.loads(saved["stage_values"] or "{}")
    return AssembledPlan(saved["generation"], int(report.get("settings_version", 0)), blocks, stages, report)


def trial_plan(
    ctx: Ctx, changes: list[tuple[str, dict[str, Any]]], after: Snapshot, plan: AssembledPlan, inp: WhatIfInput
) -> tuple[PlanOut, list[Tried]]:
    """The calendar as it would be: the trial plan written as the current one, and read back as the calendar reads
    it, in a second transaction rolled back like the first."""
    from friday.commands.queries import plan as calendar  # the plan query; imported here, as queries imports a lot

    def look(conn: sqlite3.Connection, done: list[Tried]) -> tuple[PlanOut, list[Tried]]:
        write_plan(conn, after, plan, "what if", current_plan(conn, ctx.user_id))
        settings = load_settings(conn, ctx.user_id)
        trial = Ctx(conn, Writer(conn, ctx.user_id), ctx.now_utc, "you", ctx.user_id, settings)
        shown = calendar(trial, RangeInput(start=inp.start, end=inp.end, with_hidden=inp.with_hidden))
        return with_far_off(trial, shown, {i for t in done for i in (*t.created, *t.changed)}, inp.with_hidden), done

    return tried_many(ctx.conn, changes, look, now_utc=ctx.now_utc, user_id=ctx.user_id, resolve=resolver)[0]


def with_far_off(trial: Ctx, shown: PlanOut, touched: set[int], with_hidden: bool) -> PlanOut:
    """The calendar with every event the changes made or moved (`touched`), however far from the days asked for: the
    page has the rest of those days as they are (24 Dec, the audit: a dentist tried for next month was on no day, and
    a weekly event tried stopped after three weeks)."""
    from friday.commands.queries import events_drawn

    here = {f.id for f in shown.fixed}
    found = rows(
        trial.conn,
        "SELECT * FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status = 'todo' "
        "AND id IN (SELECT value FROM json_each(?)) ORDER BY start_utc",
        [trial.user_id, json.dumps(sorted(touched - here))],
    )
    far, paused = events_drawn(trial, found, shown.blocks, with_hidden)
    fixed = sorted([*shown.fixed, *far], key=lambda f: f.start or "")
    return shown.model_copy(update={"fixed": fixed, "paused": [*shown.paused, *paused]})


def newly_short(earlier: Snapshot, now: Snapshot, titles: dict[int | None, Item]) -> list[str]:
    """What one change leaves short of its due, on top of those before it, in the quick check: "Essay 2 h"."""
    more = shorter(best_case(deadlines(earlier)), best_case(deadlines(now)))
    out = []
    for key, minutes in sorted(more.items(), key=lambda kv: -kv[1]):
        item = titles.get(id_of(key))
        out.append(f"{item.title if item else key} {hours(minutes)}")
    return out


def rules_of(conn: sqlite3.Connection, done: list[Tried]) -> dict[int, str]:
    """How the items these changes made repeat, by item: "FREQ=WEEKLY;BYDAY=WE"."""
    made = [i for t in done for i in t.created]
    marks = ",".join("?" * len(made))
    asked = f"SELECT i.id, s.rrule FROM items i JOIN series s ON s.id = i.series_id WHERE i.id IN ({marks})"
    return {r["id"]: r["rrule"] for r in rows(conn, asked, made)} if made else {}


def first_time(ctx: Ctx, t: Tried, now: dict[int | None, Item], rules: dict[int, str]) -> dict[str, str]:
    """An added event that repeats: its first time and its rule, as `add` takes them; nothing for anything else."""
    its = [now[i] for i in t.created if i in rules and i in now and now[i].when == "fixed" and now[i].start_utc]
    if not its:
        return {}
    first = min(its, key=lambda i: str(i.start_utc))
    start, end = (format_local(to_local(parse_utc(str(at)), ctx.tz)) for at in (first.start_utc, first.end_utc))
    return {"start": start, "end": end, "every": f"rrule:{rules[first.id]}"}


def this_week(ctx: Ctx, day: date) -> bool:
    """A day its weekday names: today or one of the next six. Any other is said with its date (24 Dec, the audit: a
    dentist weeks away was "Fri 2pm", and an event moved a week read as the time it already had)."""
    return 0 <= (day - ctx.today).days < 7


def when(ctx: Ctx, stored: str | None) -> str:
    """ "Fri 7pm" this week, "Fri, Nov 20, 7pm" else."""
    if not stored:
        return ""
    local = to_local(parse_utc(stored), ctx.tz)
    return f"{local:%a} {clock_time(local)}" if this_week(ctx, local.date()) else moment_words(local)


def due_when(ctx: Ctx, stored: str) -> str:
    """A due, as the pages say it (web/src/lib/format.ts `when`): one as your day turns is the end of the day before."""
    local = to_local(parse_utc(stored), ctx.tz)
    if local.hour * 60 + local.minute != ctx.day_start:
        return when(ctx, stored)
    return f"{on_day(ctx, local.date() - timedelta(days=1))}, end of day"


def on_day(ctx: Ctx, day: date) -> str:
    """ "Fri" this week, "Fri, Nov 20" else."""
    return f"{day:%a}" if this_week(ctx, day) else day_words(day)


def said(
    ctx: Ctx,
    name: str,
    payload: dict[str, Any],
    t: Tried,
    items: dict[int | None, Item],
    was: dict[int | None, Item],
    now: dict[int | None, Item],
) -> str:
    """A staged change in words, by what it changed of things as they `was` just before it, and as they were just after
    (`now`): "Add Dinner with Sam, Fri 7pm", "Skip Climbing Club, Wed 6pm"."""
    if name in ("series_edit", "series_delete"):
        return said_of_repeat(ctx, name, payload, items)
    made = now.get(t.created[0]) if t.created else None
    named = payload.get("id") if isinstance(payload.get("id"), int) else None
    target = now.get(named) or items.get(named)
    title = (made or target).title if (made or target) else payload.get("title") or payload.get("text") or "it"
    if name in ("add", "series_add"):
        if made is None:
            return f"Add {payload.get('text') or payload.get('title') or 'an item'}"
        repeats = " (repeating)" if name == "series_add" or made.series_id else ""
        if made.when == "fixed":
            return f"Add {title}, {when(ctx, made.start_utc)}{repeats}"
        due = f", due {due_when(ctx, made.due_utc)}" if made.due_utc else ""
        # as you typed it, and what the plan keeps for it when you usually run over (planner/cushion.py)
        planned = (made.duration_units or 0) * 15
        yours = (made.your_estimate_units or 0) * 15 if made.duration_source == "you" else 0
        length = f"{hours(yours)}, Friday plans {hours(planned)}" if 0 < yours < planned else hours(planned)
        return f"Add {title}{f' ({length})' if planned else ''}{due}{repeats}"
    if name == "edit":
        return edit_said(ctx, title, was.get(named), now.get(named))
    if name == "skip":
        return f"Skip {title}, {when(ctx, target.start_utc if target else None)}".rstrip(", ")
    if name in ("event_choice", "event_keep"):
        does = ANSWERS.get(payload.get("choice") if name == "event_choice" else bool(payload.get("going", True)))
        return f"{does or 'Change'} {title}, {when(ctx, target.start_utc if target else None)}".rstrip(", ")
    if name == "drop":
        return f"Delete {title}"
    if name == "pin":
        start = payload.get("start")
        return f"Plan {title} at {when(ctx, ctx.utc(start))}" if start else f"Pin {title}"
    if name == "unpin":
        return f"Let Friday place {title}"
    if name == "repeat":
        return f"Make {title} repeat{repeating(ctx, payload.get('every'))}"
    if name == "shove":
        return f"Keep {range_said(ctx, str(payload.get('range', '')))} free"
    if name == "rule_add":
        reading, _ = read(str(payload.get("text", "")))
        return f"Rule: {clock_times(sentence(reading)) if reading else payload.get('text', '')}"
    if name == "day_override":
        return f"Change {day_said(ctx, str(payload.get('date', '')))}'s limits"
    return name.replace("_", " ").capitalize()


@query("whatif_shove")
def whatif_shove(ctx: Ctx, inp: WhatIfShoveInput) -> WhatIfShoveOut:
    """What a shove would ask in What if (24 Dec): what it would make late, with the changes being tried counted; or,
    with its must-dos kept, why nothing would be kept free. Nothing is made."""
    changes = staged(inp.changes)
    before = snapshot = take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id)
    if changes:  # read in the try, worked out after it: seconds on a full week, with the database free
        look = lambda conn, done: read_snapshot(conn, ctx.now_utc, ctx.user_id)  # noqa: ARG005, E731
        snapshot = tried_many(ctx.conn, changes, look, now_utc=ctx.now_utc, user_id=ctx.user_id, resolve=resolver)[0]
    if inp.decision == "ask":
        return WhatIfShoveOut(must_do=made_late(ctx, before.generation, changes, snapshot, inp.range))
    kept = clearing(ctx, snapshot, inp.range, inp.decision)
    return WhatIfShoveOut(must_do=kept.must_do, nothing=None if kept.spans else kept.message)


def made_late(
    ctx: Ctx, generation: int, earlier: list[tuple[str, dict[str, Any]]], snapshot: Snapshot, given: str
) -> list[MustDo]:
    """What a shove would make late after the changes `earlier`, as `snapshot` has them: worked out once per plan."""
    database = str(ctx.conn.execute("PRAGMA database_list").fetchone()[2])
    key = json.dumps([database, ctx.user_id, generation, earlier, given], sort_keys=True)
    if key not in LATE:
        found = clearing(ctx, snapshot, given, "ask").must_do
        if len(LATE) >= LATE_KEPT:
            LATE.clear()
        LATE[key] = found
    return LATE[key]


def shove_said(
    ctx: Ctx,
    generation: int,
    earlier: list[tuple[str, dict[str, Any]]],
    payload: dict[str, Any],
    was: Snapshot,
    now: Snapshot,
) -> str:
    """What was chosen of the must-dos in a shove tried: ", Essay kept there", ", Essay 2 h late" (24 Dec, the user's
    answer: What if didn't ask, and said nothing of them)."""
    given, titles = str(payload.get("range", "")), {i.id: i.title for i in now.items}
    if as_tried("shove", payload)["decision"] == "keep_must_dos":
        there = [p for a, b in spans_of(ctx, given) for p in now.pins if p.start_utc < b and p.end_utc > a]
        kept = sorted((p.start_utc, titles.get(p.item_id, "")) for p in there if p.kind == "locked")
        names = list(dict.fromkeys(title for _, title in kept if title))
        return f", {listed(names)} kept there" if names else ""
    late = made_late(ctx, generation, earlier, was, given)
    names = [f"{m.title} {hours(m.extra_late_hours * 60)}" for m in late[:2]]
    more = [f"{len(late) - 2} more"] if len(late) > 2 else []
    return f", {listed([*names, *more])} late" if names else ""


def edit_said(ctx: Ctx, title: str, was: Item | None, now: Item | None) -> str:
    """An event moved, or made longer or shorter by one of its edges (24 Dec, the audit: its end dragged down was "Move
    Dinner to Wed 6pm", the time it already had); anything else about it is a change."""
    if was is None or now is None or now.when != "fixed" or not (was.start_utc and now.start_utc and now.end_utc):
        return f"Change {title}"
    starts, ends = was.start_utc != now.start_utc, was.end_utc != now.end_utc
    if starts and ends:
        return f"Move {title} to {when(ctx, now.start_utc)}"
    if not (starts or ends):
        return f"Change {title}"
    edge, at, beside = ("start", now.start_utc, was.start_utc) if starts else ("end", now.end_utc, now.start_utc)
    moment, other = (to_local(parse_utc(x), ctx.tz) for x in (at, beside))
    return f"Make {title} {edge} at {clock_time(moment) if moment.date() == other.date() else when(ctx, at)}"


def range_said(ctx: Ctx, given: str) -> str:
    """A shove's range as its own message says it, "today 2–5pm": it's sent as "14:00-17:00 +0d", "1h", "rest"."""
    try:
        return listed([spoken(ctx, a, b) for a, b in parse_range(ctx, given)])
    except FieldError:
        return "that time"


def day_said(ctx: Ctx, given: str) -> str:
    """ "today", "Tuesday" this week, "Thu, Nov 5" after it."""
    try:
        day = date.fromisoformat(given)
    except ValueError:
        return "a day"
    if day == ctx.today:
        return "today"
    return f"{day:%A}" if 0 < (day - ctx.today).days < 7 else day_words(day)


def said_of_repeat(ctx: Ctx, name: str, payload: dict[str, Any], items: dict[int | None, Item]) -> str:
    """The whole repeat changed or deleted, its `id` the repeat's own (23 Dec, the audit: these were saved for real
    while trying): "Delete Gym from Wed 5pm on", "Change Gym to every Tue and Thu, from Wed on"."""
    series = payload.get("id")
    title = next((i.title for i in items.values() if i.series_id == series), "a repeat")
    if name == "series_delete":
        first = items.get(payload.get("from_id"))
        words = f"Delete {title}" + (f" from {when(ctx, first.start_utc)} on" if first else ", every time to come")
        on_calendar = isinstance(series, int) and is_external(ctx, series)
        return f"{words} (it stays on your calendar)" if on_calendar else words
    to = repeating(ctx, payload.get("every"))
    start = payload.get("from_date")
    since = f", from {on_day(ctx, date.fromisoformat(start))} on" if start else ""
    return f"Change {title}{f' to{to}' if to else ''}{since}"


def repeating(ctx: Ctx, every: Any) -> str:
    """ " every Friday", from the words or the rule given; nothing for one that can't be read."""
    try:
        rule = describe(rule_from(ctx, str(every or "")))
    except FieldError:
        return ""
    return f" {rule[0].lower()}{rule[1:]}"


def work_ends(ctx: Ctx, snapshot: Snapshot, plan: AssembledPlan) -> dict[str, int]:
    """When each planning day's work ends (minutes after its midnight; past midnight runs on): routines and tasks that
    run by themselves left out."""
    kinds = {i.id: i for i in snapshot.items}
    day_start = minutes_of(snapshot.settings["time"].day_start)
    out: dict[str, int] = {}
    for b in plan.blocks:
        item = kinds.get(b.item_id)
        if item is None or item.preset == "Routine" or item.background:
            continue
        day = planning_date(b.end_utc - 1, ctx.tz, day_start)
        local = to_local(b.end_utc, ctx.tz)
        minute = local.hour * 60 + local.minute + (1440 if local.date() > day else 0)
        out[day.isoformat()] = max(out.get(day.isoformat(), 0), minute)
    return out


def clock(minutes: int | None) -> str | None:
    return None if minutes is None else f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def summed(
    ctx: Ctx,
    before: Snapshot,
    after: Snapshot,
    was: AssembledPlan,
    plan: AssembledPlan,
    shown: PlanOut,
    outs: list[WhatIfChangeOut],
    inp: WhatIfInput,
    began: float,
) -> WhatIfOut:
    """What the changes cost together, against the plan without them; days that end later, in the range shown."""
    shown_from, shown_to = inp.start[:10], inp.end[:10]
    titles = {i.id: i.title for i in after.items} | {i.id: i.title for i in before.items}
    later = later_by(was.report, plan.report, titles, NOISE_H, only=dues_ahead(after, "hard"))
    old, new, had = late_hours(was.report), late_hours(plan.report), dues_ahead(before, "hard")
    sooner = [
        FitLate(item_id=i, title=titles.get(i, f"T{i}"), before_h=round(h, 2), after_h=round(new.get(i, 0.0), 2))
        for i, h in old.items()
        if i in had and new.get(i, 0.0) < h - NOISE_H
    ]
    slipped = sorted(titles.get(i, f"T{i}") for i in soft_past(after, plan) - soft_past(before, was))
    ends_was, ends = work_ends(ctx, before, was), work_ends(ctx, after, plan)
    later_days = [
        WhatIfDay(date=d, before=clock(ends_was.get(d)), after=clock(m))
        for d, m in sorted(ends.items())
        if m > ends_was.get(d, 0) + LATER_BY and max(ctx.today.isoformat(), shown_from) <= d < shown_to
    ]
    notices = [n for n in plan.report.get("notices", []) if n not in was.report.get("notices", [])]
    blocks = lambda p: {(b.item_id, b.start_utc, b.end_utc) for b in p.blocks}  # noqa: E731
    known = {i.id for i in before.items}
    moved = len({b for b in blocks(plan) - blocks(was) if b[0] in known})
    if not [o for o in outs if not o.error]:
        verdict, words = "fits", "Nothing to try yet"
    elif later or slipped:
        verdict, words = "late", late_words(later, slipped)
    elif later_days:
        named = " and ".join(date.fromisoformat(d.date).strftime("%A") for d in later_days[:2])
        verdict, words = "tight", f"Fits, with work ending later on {named}"
    else:
        verdict, words = "fits", nothing_later(was.report, plan.report, NOISE_H)
    if sooner and verdict != "late":
        words += f"; {sooner[0].title} {'and more ' if len(sooner) > 1 else ''}less late"
    return WhatIfOut(
        plan=shown, changes=outs, verdict=verdict, said=words, later=later, sooner=sooner, slipped=slipped,
        later_days=later_days,
        notices=notices, moved=moved, seconds=round(time.perf_counter() - began, 2),
    )  # fmt: skip


@command("whatif_keep", affects_plan=True)
def whatif_keep(ctx: Ctx, inp: WhatIfKeepInput) -> WhatIfKept:
    """Keep what you tried in What if: every change made, in order, as one; one Undo takes them all back."""
    made: list[list[int]] = []
    for n, (name, payload) in enumerate(staged(inp.changes)):
        spec = REGISTRY.get(name)
        if spec is None or not spec.mutates or not spec.logged:
            raise FieldError("changes", f"{name!r} isn't a change Friday can keep")
        before = len(ctx.db.changes)
        given = spec.input_type.model_validate(resolved(as_tried(name, payload), made))
        settings = load_settings(ctx.conn, ctx.user_id)  # a rule kept before it counts for it
        try:
            spec.fn(Ctx(ctx.conn, ctx.db, ctx.now_utc, ctx.actor, ctx.user_id, settings, ctx.command_id), given)
        except FieldError as error:
            raise FieldError("changes", f"change {n + 1} ({name.replace('_', ' ')}): {error}") from error
        new = ctx.db.changes[before:]
        made.append([int(c["key"]["id"]) for c in new if c["table"] == "items" and c["op"] == "insert"])
    count = len(inp.changes)
    return WhatIfKept(message=f"Kept {count} change{'' if count == 1 else 's'} from What if", made=made)
