"""Progress (DESIGN §8): progress, start, stop, log, review_submit, close_day."""

import json
import re
from datetime import date, timedelta
from typing import Any

from friday.api.commands import (
    Changed,
    DateInput,
    ItemResult,
    LogInput,
    MealStartInput,
    ProgressInput,
    ReviewSubmitInput,
    ReviewTaskInput,
    SettleInput,
    SittingEditInput,
    SittingInput,
    StartedAtInput,
    StartInput,
    StopInput,
    StuckInput,
    TimerOut,
)
from friday.api.views import ReviewGap
from friday.commands.fields import insert_item, item_out, new_item, require_item
from friday.commands.items import finish
from friday.commands.owners import shown
from friday.commands.refit import refit
from friday.commands.registry import Ctx, command
from friday.commands.timer import (
    MAX_AT_ONCE,
    all_running,
    begun_seconds,
    came_late,
    count_so_far,
    done_said,
    drop_assumed,
    record_work,
    running,
    start_said,
    started_text,
    stop_said,
    stop_timer,
    timer_out,
    write_progress,
)
from friday.core.dates import day_words
from friday.core.db import one, rows
from friday.core.items import FieldError, Item
from friday.core.time import (
    UNIT_MIN,
    clock_time,
    format_utc,
    local_midnight,
    parse_local,
    parse_utc,
    planning_date,
    to_utc,
)
from friday.core.vacations import load as load_breaks
from friday.core.vacations import on as on_break
from friday.learn.order import KEPT
from friday.planner.prepare import block_key
from friday.planner.progress import minutes_by_item, slid_since
from friday.planner.store import current_plan, kv_get
from friday.planner.timed import IS_SITTING, OTHER, background_ids, sittings_between, timed_over, uncovered

SHORT_START = re.compile(r"^([A-Za-z]{3})(\d{1,2}:\d{2})$")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def amount_minutes(item: Item) -> int:
    units = {"fixed": item.duration_units, "elastic": item.ideal_units, "target": item.target_units}.get(item.amount)
    if units is None:
        raise FieldError("id", f"T{item.id} has no amount to take a share of")
    return units * UNIT_MIN


@command("progress", affects_plan=True)
def progress(ctx: Ctx, inp: ProgressInput) -> ItemResult:
    """Set progress as a share of the amount ("about half done").

    It's the total as of now: what's being timed of it so far is in that number, and its timer goes on from here."""
    if not 0 <= inp.share <= 1:
        raise FieldError("share", "must be between 0 and 1")
    item = require_item(ctx, inp.id)
    minutes = round(inp.share * amount_minutes(item))
    count_so_far(ctx, inp.id)
    write_progress(ctx, inp.id, minutes, "slider")
    return ItemResult(item=item_out(ctx, item, minutes_by_item(ctx.conn, ctx.user_id).get(inp.id, 0)))


@command("start")  # no replan: the timer is an overlay on the plan, and a replan on every Start split it into pieces
def start(ctx: Ctx, inp: StartInput) -> TimerOut:
    """Start the timer on an item. The plan is left as it is; the session is recorded when you stop (§8 rule 2).
    What was being timed stops, unless you start this `alongside` it: two things at once, each timed in full. Of
    several being timed, started in place of one (`replaces`), only that one stops. A phone's tap (`at`) ends it at the
    tap too (23 Dec, the audit: switched on the phone while the Mac slept, the first task got every hour until the Mac
    woke, on top of the second's); what was started after a tap that came late goes on."""
    item, begun = require_item(ctx, inp.id), start_said(ctx, inp.at)
    kind, late = meal_of(ctx, item), came_late(ctx, begun)
    # a tap from before the night, which skipped the meal as not eaten (24 Dec, the audit)
    eaten_late = kind is not None and item.status == "skipped" and late
    if (item.status != "todo" and not eaten_late) or item.when == "fixed":
        raise FieldError("id", f"T{inp.id} isn't something to work on now")
    if kind is not None:
        # a meal's routine started is that meal eaten, as Eating now records it (25 Nov, the user: "when i hit start
        # on dinner it doesn't log it as a meal ... very confusing"): one way to eat, whichever button you press. From
        # the tap, as Eating now is (24 Dec, the audit: dinner at 6:10pm was "since 8am" once the Mac woke)
        from friday.commands.eating import meal_start

        if eaten_late:  # to do again, for the meal to tick off
            ctx.db.update("items", {"id": inp.id}, {"status": "todo", "updated_utc": ctx.now_text})
        said = meal_start(ctx, MealStartInput(kind=kind, at=inp.at)).message
        return TimerOut(item_id=None, started=None, message=said)

    def after_the_tap(timer: dict[str, Any]) -> bool:
        return begun is not None and begun_seconds(timer) > begun

    others = [t for t in all_running(ctx) if t["item_id"] != inp.id]
    beside = others
    if not inp.alongside:
        beside = [t for t in others if (late and after_the_tap(t)) or inp.replaces not in (None, t["item_id"])]
    if len(beside) >= MAX_AT_ONCE:
        raise FieldError("alongside", f"{MAX_AT_ONCE} things are being timed already; stop one first")
    mine = running(ctx, inp.id)
    if mine is not None and after_the_tap(mine):  # one sitting, begun at the tap
        ctx.db.delete("timer", {"user_id": ctx.user_id, "item_id": inp.id})
    elif mine is not None:  # started again: its session so far is kept, and it's the timer now
        stop_timer(ctx, begun, inp.id)
    for other in others:
        if other not in beside:
            stop_timer(ctx, begun, other["item_id"])
            # never before what it takes the place of (24 Dec): the Mac's clock, which began that, can be ahead
            begun = begun and max(begun, begun_seconds(other))
    if item.certainty == "tentative":
        ctx.db.update("items", {"id": inp.id}, {"certainty": "planned", "updated_utc": ctx.now_text})
    ctx.db.insert("timer", {"item_id": inp.id, "start_utc": started_text(ctx, begun)})
    if not inp.alongside:  # beside what you're on, it isn't a choice of one over another
        chose_over(ctx, item, ctx.now_text if begun is None else format_utc(int(begun // 60)))
    also = f", alongside {', '.join(require_item(ctx, o['item_id']).title for o in beside)}" if beside else ""
    return timer_out(ctx, running(ctx, inp.id) or {}, f"Timing {item.title}{also}")


def meal_of(ctx: Ctx, item: Item) -> str | None:
    """The meal an item is the routine for (that day's Dinner), when you track meals; else None."""
    if not ctx.settings["meal_tracking"].on or item.preset != "Routine" or item.series_id is None:
        return None
    from friday.commands.eating import PLANNED, routine_of

    for kind in PLANNED:
        routine = routine_of(ctx, kind, date.fromisoformat(item.occurrence_date)) if item.occurrence_date else None
        if routine is not None and routine["id"] == item.id:
            return kind
    return None


def chose_over(ctx: Ctx, item: Item, at: str) -> None:
    """Starting something other than what's planned then is a choice Friday learns from (26 Oct): which kind you chose
    over which (`learn/order.py`), and, like a block you dragged, your plan winning over its own. `at`: when you started
    it, not when a late tap came (24 Dec, the audit: what you started in its own time was learned as chosen over
    whatever was planned when the Mac woke)."""
    planned = one(
        ctx.conn,
        "SELECT b.item_id, i.preset FROM blocks b JOIN plans p ON p.id = b.plan_id JOIN items i ON i.id = b.item_id "
        "WHERE p.user_id = ? AND p.status = 'current' AND b.start_utc <= ? AND b.end_utc > ? AND i.status = 'todo' "
        "AND i.when_kind != 'fixed' ORDER BY b.start_utc LIMIT 1",
        [ctx.user_id, at, at],
    )
    if planned is None or planned["item_id"] == item.id:
        return
    kept = kv_get(ctx.conn, "order_choices", [], ctx.user_id) or []
    chose = {"at": at, "command_id": ctx.command_id, "chose": item.id, "chose_kind": item.preset,
             "over": planned["item_id"], "over_kind": planned["preset"]}  # fmt: skip
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "order_choices"}, {"value": json.dumps([*kept, chose][-KEPT:])})


FRICTION_KEPT = 200


@command("stuck")  # no replan: the plan stands; the friction is kept, and shows in the item's history (DESIGN §18)
def stuck(ctx: Ctx, inp: StuckInput) -> Changed:
    """Say you're stuck on an item: it goes in its history, and the app offers what else fits now."""
    item = require_item(ctx, inp.id)
    if item.when == "fixed":
        raise FieldError("id", f"T{inp.id} is an event, not something you work on")
    kept = kv_get(ctx.conn, "friction", [], ctx.user_id)
    kept = [*kept, {"item_id": inp.id, "at": ctx.now_text, "note": inp.note}][-FRICTION_KEPT:]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "friction"}, {"value": json.dumps(kept)})
    return Changed(message=f"Noted that you're stuck on {item.title}")


@command("stop", affects_plan=True)
def stop(ctx: Ctx, inp: StopInput) -> TimerOut:
    """Stop the timer (`id`'s, or the one started last; the others go on); with `done`, also complete its item; with
    `at`, as of when you really stopped."""
    timer = running(ctx, inp.id)
    if inp.done and inp.id is not None and timer is None:
        # Done tapped on the phone once the timer had been stopped on the Mac: the id says what's done (23 Dec, the
        # audit: it answered "isn't being timed", as if done, and the task was still open and planned again)
        item = require_item(ctx, inp.id)
        if item.status != "done":
            finish(ctx, inp.id, when=done_said(ctx, inp.at))
        said = f"Marked {shown(ctx, item)} done" if item.status != "done" else f"{shown(ctx, item)} is done already"
        return TimerOut(item_id=inp.id, title=shown(ctx, item), started=None, message=said)
    ended = stop_said(ctx, inp.at, timer)  # a phone's tap, or a time you said (18 Dec)
    out = stop_timer(ctx, ended, inp.id)
    if inp.done and timer is not None:
        finish(ctx, timer["item_id"], when=ended)  # when it stopped (23 Dec, the audit: when the Mac next opened)
        out.message += " and marked it done"
    return out


@command("started_at")  # no replan, as Start: the timer is an overlay on the plan
def started_at(ctx: Ctx, inp: StartedAtInput) -> TimerOut:
    """Say when you really started what's being timed, as "Forgot to stop?" says when you stopped (8 Dec, the user:
    "can you also add changing the start time during the work session"): earlier, when you began before pressing
    Start; later, when you pressed it before you began. It times on from then, and the sitting it records when it
    stops counts from then. Never later than now, nor more than a day back, nor over its own last sitting, timed or
    logged (that time would count twice)."""
    timer = running(ctx, inp.id)
    if timer is None:
        raise FieldError("id", "nothing is being timed" if inp.id is None else f"T{inp.id} isn't being timed")
    at = parse_utc(ctx.utc(inp.at, "at"))
    if at > ctx.now_utc:
        raise FieldError("at", "must not be later than now")
    if at < ctx.now_utc - 1440:
        raise FieldError("at", "must be within the last day")
    last = one(
        ctx.conn,
        f"SELECT source, end_utc FROM progress WHERE user_id = ? AND item_id = ? AND {IS_SITTING} "
        "ORDER BY end_utc DESC LIMIT 1",
        [ctx.user_id, timer["item_id"]],
    )
    if last is not None and parse_utc(last["end_utc"]) > at:
        ended = clock_time(ctx.local(last["end_utc"]) or "")
        what = "its last timed sitting" if last["source"] == "timer" else "the time you logged on it"
        raise FieldError("at", f"must be after {what} ended, at {ended}")
    ctx.db.update("timer", {"user_id": ctx.user_id, "item_id": timer["item_id"]}, {"start_utc": format_utc(at)})
    title = require_item(ctx, timer["item_id"]).title
    since = clock_time(ctx.local(format_utc(at)) or "")
    return timer_out(ctx, running(ctx, timer["item_id"]) or {}, f"Timing {title} since {since}")


def timed_in(ctx: Ctx, inp: SittingInput) -> list[dict[str, Any]]:
    """The timer's records of an item within a sitting the calendar shows (touching ones are shown as one)."""
    found = timer_records(ctx, inp.id, parse_utc(ctx.utc(inp.start, "start")), parse_utc(ctx.utc(inp.end, "end")))
    if not found:
        raise FieldError("start", "no timed sitting of that there then")
    return found


def timer_records(ctx: Ctx, item_id: int, start: int, end: int) -> list[dict[str, Any]]:
    """The timer's records of an item with any time between two moments, in order."""
    return [r for r in recorded_sittings(ctx, item_id, start, end) if r["source"] == "timer"]


def recorded_sittings(ctx: Ctx, item_id: int, start: int, end: int) -> list[dict[str, Any]]:
    """An item's sittings, timed or logged, with any time between two moments, in order."""
    return rows(
        ctx.conn,
        f"SELECT * FROM progress WHERE user_id = ? AND item_id = ? AND {IS_SITTING} AND start_utc < ? "
        "AND end_utc > ? ORDER BY start_utc",
        [ctx.user_id, item_id, format_utc(end), format_utc(start)],
    )


@command("sitting_edit", affects_plan=True)
def sitting_edit(ctx: Ctx, inp: SittingEditInput) -> ItemResult:
    """Change when a timed sitting began and ended (28 Oct: "what if i forgot to turn the timer off"): the time
    counted as done, and what Friday learns of how long that takes, are the corrected time."""
    timed = timed_in(ctx, inp)
    start, end = ctx.span(inp.new_start, inp.new_end, "new_start", "new_end")
    if end <= start:
        raise FieldError("new_end", "must be after the start")
    if end > ctx.now_utc:
        raise FieldError("new_end", "must not be later than now")
    # Drawn over another sitting of the same task ("I never really stopped"), the two are one: the time they share was
    # counted twice (23 Dec, the audit). Hours you logged too (24 Dec).
    over = [r for r in recorded_sittings(ctx, inp.id, start, end) if r not in timed]
    start = min([start, *(parse_utc(r["start_utc"]) for r in over)])
    end = max([end, *(parse_utc(r["end_utc"]) for r in over)])
    retime(ctx, inp.id, timed + over, start, end)
    item = require_item(ctx, inp.id)
    return ItemResult(item=item_out(ctx, item, minutes_by_item(ctx.conn, ctx.user_id).get(inp.id, 0)))


def retime(ctx: Ctx, item_id: int, found: list[dict[str, Any]], start: int, end: int) -> None:
    """One sitting's records made to run from `start` to `end`, changed where they stand rather than written anew: the
    progress slider (and Start over) sets the total as of when you moved it, so what was recorded before it is in that
    number, and a record written again now came on top of it (23 Dec, the audit: 60 minutes corrected to 45 turned "half
    done", 120, into 165). With the slider moved between them, each side keeps its part of the time."""
    last = one(ctx.conn, "SELECT max(created_utc || printf('/%012d', id)) AS moved FROM progress WHERE item_id = ? "
                         "AND source = 'slider'", [item_id])  # fmt: skip
    moved = (last or {}).get("moved") or ""
    before = [r for r in found if f"{r['created_utc']}/{r['id']:012d}" < moved]
    after = [r for r in found if r not in before]
    cut = end if not after else start if not before else max(parse_utc(r["end_utc"]) for r in before)
    for part, lo, hi in ((before, start, min(end, cut)), (after, max(start, cut), end)):
        kept = part[0]["id"] if part and hi > lo else None
        for r in part:
            if r["id"] != kept:
                ctx.db.delete("progress", {"id": r["id"]})
        if kept is not None:
            times = {"start_utc": format_utc(lo), "end_utc": format_utc(hi), "minutes": hi - lo, "source": "timer"}
            ctx.db.update("progress", {"id": kept}, times)
    drop_assumed(ctx, start, end)


@command("sitting_delete", affects_plan=True)
def sitting_delete(ctx: Ctx, inp: SittingInput) -> Changed:
    """Take a timed sitting away (timed by mistake): it no longer counts as done, nor as how long the work takes."""
    found = timed_in(ctx, inp)
    for r in found:
        ctx.db.delete("progress", {"id": r["id"]})
    minutes = sum(r["minutes"] for r in found)
    return Changed(message=f"Removed {minutes} min timed on {require_item(ctx, inp.id).title}")


@command("log", affects_plan=True)
def log(ctx: Ctx, inp: LogInput) -> ItemResult:
    """Record past work on an item, or something that happened (made a fixed item). It must have ended by now: work
    logged ahead would count as done before it was (C68's open list, 9 Nov). Logged over a block of it, it's what
    happened there, as a timed sitting is (24 Dec, the audit)."""
    start, end = ctx.span(inp.start, inp.end)
    if end <= start:
        raise FieldError("end", "must be after the start")
    if end > ctx.now_utc:
        raise FieldError("end", "must not be later than now: log work once it's done")
    if inp.id is not None:
        item = require_item(ctx, inp.id)
        if not record_work(ctx, inp.id, start, end, "retro"):
            raise FieldError("start", f"you already recorded that time on {item.title}")
        return ItemResult(item=item_out(ctx, item, minutes_by_item(ctx.conn, ctx.user_id).get(inp.id, 0)))
    if not inp.title:
        raise FieldError("title", "give an item id, or a title for something that happened")
    event = new_item(
        ctx,
        {
            "title": inp.title,
            "preset": "Event",
            "when": "fixed",
            "start_utc": format_utc(start),
            "end_utc": format_utc(end),
        },
    )
    item_id = insert_item(ctx, event)
    return ItemResult(item=item_out(ctx, require_item(ctx, item_id)))


def parse_block_key(ctx: Ctx, key: str) -> tuple[int, int]:
    """`T42@2026-10-20T14:00` or the CLI's `T42@Tue14:00` (local) → item id and start in UTC minutes."""
    item_part, _, start = key.partition("@")
    try:
        return int(item_part.lstrip("Tt")), to_utc(parse_local(start), ctx.tz)
    except ValueError:
        pass
    short = SHORT_START.match(start)
    if not item_part.lstrip("Tt").isdecimal() or short is None or short[1].lower() not in WEEKDAYS:
        raise FieldError("block_key", f"{key!r} isn't a block like T42@2026-10-20T14:00 or T42@Tue14:00")
    # The nearest such weekday: the review looks back a few days, the plan ahead.
    weekday = WEEKDAYS.index(short[1].lower())
    day = next(d for d in (ctx.today + timedelta(days=n) for n in range(-3, 4)) if d.weekday() == weekday)
    hour, minute = map(int, short[2].split(":"))
    return int(item_part.lstrip("Tt")), to_utc(local_midnight(day) + timedelta(hours=hour, minutes=minute), ctx.tz)


def day_bounds(ctx: Ctx, day: date) -> tuple[int, int]:
    begins = local_midnight(day) + timedelta(minutes=ctx.day_start)
    return to_utc(begins, ctx.tz), to_utc(begins + timedelta(days=1), ctx.tz)


def day_blocks(ctx: Ctx, day: date, answering: bool = False) -> list[dict[str, Any]]:
    """The current plan's blocks of that planning day that have started, except those the timer accounts for: one a
    sitting of the same item overlaps, finished or still running, which the sitting replaces (§8 rule 1), and one
    mostly under other things you timed, which didn't happen (5 Nov: "CS A4 Complete" was asked about while its
    timer ran). Hours you logged are sittings too. `answering`: the latter too, for an answer you give of one, which
    says what happened (24 Dec: "I did it" on such a block was refused as no block)."""
    plan = current_plan(ctx.conn, ctx.user_id)
    if plan is None or on_break(day, load_breaks(ctx.conn, ctx.user_id, ctx.settings["breaks"])):
        return []  # a break day is a list, not times: its blocks are never asked about or assumed done
    lo, hi = day_bounds(ctx, day)
    found = rows(
        ctx.conn,
        "SELECT * FROM blocks WHERE plan_id = ? AND start_utc >= ? AND start_utc < ? "
        "AND start_utc < ? ORDER BY start_utc",
        [plan["id"], format_utc(lo), format_utc(hi), ctx.now_text],
    )
    sittings = sittings_between(ctx.conn, ctx.user_id, lo, hi, ctx.now_utc)
    background = background_ids(ctx.conn, ctx.user_id)
    blocks = [r | {"start": parse_utc(r["start_utc"]), "end": min(parse_utc(r["end_utc"]), ctx.now_utc)} for r in found]
    over = (None, OTHER) if answering else (None,)
    return [b for b in blocks if timed_over(b["item_id"], b["start"], b["end"], sittings, background) in over]


@command("review_submit", affects_plan=True)
def review_submit(ctx: Ctx, inp: ReviewSubmitInput) -> Changed:
    """Settle a day: each block done, partial or not done, plus anything that happened (§8 rule 4)."""
    day = date.fromisoformat(inp.date) if inp.date else ctx.today
    settled = {(b["item_id"], b["start"]) for b in day_blocks(ctx, day) if reviewed_minutes(ctx, b) is not None}
    for entry in sorted(inp.entries, key=lambda e: e.block_key is None):  # the blocks, then what else happened
        if entry.block_key is not None:
            block = find_day_block(ctx, day, entry.block_key)
            write_review(ctx, block, entry.status, entry.share)
            settled.add((block["item_id"], block["start"]))
        elif entry.item_id is not None and entry.start and entry.end:
            # as `log` checks it (audit, 12 Nov: one ending before it began, or after now, or of nothing, was taken)
            require_item(ctx, entry.item_id)
            s, e = ctx.span(entry.start, entry.end)
            if e <= s:
                raise FieldError("end", "must be after the start")
            if e > ctx.now_utc:
                raise FieldError("end", "must not be later than now: log work once it's done")
            record_work(ctx, entry.item_id, s, e, "review")
    assume = ctx.settings["planner"].assume_unreviewed == "done"
    drop_assumed(ctx, *day_bounds(ctx, day), all_of_it=not assume)
    if assume:
        sliders = slider_rows(ctx)
        for block in day_blocks(ctx, day):
            slid = slid_since(sliders.get(block["item_id"], ()), block["start"])
            if (block["item_id"], block["start"]) not in settled and not slid:
                write_review(ctx, block, "done", 1.0)
    ctx.db.upsert("reviews", {"user_id": ctx.user_id, "date": day.isoformat()}, {"submitted_utc": ctx.now_text})
    refit(ctx)  # the review is where comparisons are answered (§21.2)
    return Changed(message=f"Reviewed {day_words(day)}")


def ended_blocks(ctx: Ctx, day: date, item_id: int | None = None) -> list[dict[str, Any]]:
    """`day_blocks` that are over (one under way isn't asked about yet), of one item when given. Not one begun before
    you moved the task's progress slider, unless answered: that number says it already (23 Dec, the audit: "a quarter
    done" said in the evening, and "All of it" to the question after came on top of it)."""
    sliders = slider_rows(ctx)
    return [
        b
        for b in day_blocks(ctx, day)
        if parse_utc(b["end_utc"]) <= ctx.now_utc
        and (item_id is None or b["item_id"] == item_id)
        and (not slid_since(sliders.get(b["item_id"], ()), b["start"]) or reviewed_minutes(ctx, b) is not None)
    ]


def day_gaps(ctx: Ctx, day: date) -> list[ReviewGap]:
    """The day's time Friday can't account for, by task, in the order it was planned (27 Oct: "only the gaps, by
    task"): ended blocks with no timer, no answer and the task still open, and what you said of those answered.
    Routines (lunch, dinner) are the meal taps' to record, not the Review's. With untimed blocks planned again
    (`assume_unreviewed = not_done`) Friday already knows what happened, so it asks nothing (7 Nov: "these
    notifications can get a little annoying especially of when there was no timer, i didnt do anything"); a missed
    block's "I did it" on the calendar says otherwise."""
    found = ended_blocks(ctx, day)
    if not found:
        return []
    untimed_is_missed = ctx.settings["planner"].assume_unreviewed == "not_done"
    ids = sorted({b["item_id"] for b in found})
    items = {r["id"]: r for r in rows(ctx.conn, f"SELECT * FROM items WHERE id IN ({', '.join('?' * len(ids))})", ids)}
    plan = current_plan(ctx.conn, ctx.user_id)
    ahead = (
        {
            r["item_id"]
            for r in rows(
                ctx.conn,
                "SELECT DISTINCT item_id FROM blocks WHERE plan_id = ? AND start_utc >= ?",
                [plan["id"], ctx.now_text],
            )
        }
        if plan
        else set()
    )
    by_item: dict[int, list[dict[str, Any]]] = {}
    for b in found:
        by_item.setdefault(b["item_id"], []).append(b)
    out = []
    for item_id, blocks in by_item.items():
        item = items.get(item_id)
        if item is None or item["preset"] == "Routine":
            continue
        shown, open_ = asked_about(ctx, blocks)
        if open_ and item["status"] != "todo":
            continue  # checked off: done is what happened
        if open_ and untimed_is_missed:
            continue  # no timer ran, so it wasn't done: planned again, nothing to ask ("i didnt do anything")
        planned = sum(b["end"] - b["start"] for b in shown)
        said = [reviewed_minutes(ctx, b) for b in shown]
        answer = None
        if not open_:
            told = sum(m or 0 for m in said)
            answer = "not_done" if told == 0 else "done" if told >= planned else "partial"
        out.append(
            ReviewGap(
                item_id=item_id,
                title=item["title"],
                planned_min=planned,
                spans=[[ctx.local(format_utc(s)) or "", ctx.local(format_utc(e)) or ""] for s, e in joined(shown)],
                blocks=[block_key(item_id, b["start"]) for b in shown],
                due=ctx.local(item["due_utc"]),
                last=item_id not in ahead,
                answer=answer,
                done_min=None if answer is None else sum(m or 0 for m in said),
                finished=item["status"] == "done",
            )
        )
    return out


def asked_about(ctx: Ctx, blocks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """The part of a task's time that day the Review asks about, and whether it's still open: what you haven't said
    yet, else all of it (an answer can be changed). The answer is for these alone (23 Dec, the audit: "None" for the
    afternoon hour took back the morning's you had confirmed on the calendar)."""
    unanswered = [b for b in blocks if reviewed_minutes(ctx, b) is None]
    return (unanswered, True) if unanswered else (blocks, False)


def joined(blocks: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """The blocks' times with touching ones as one: each replan cuts the block under way, so one sitting's worth of
    planned time was "9:30–9:45, 9:45–10pm"."""
    out: list[tuple[int, int]] = []
    for b in sorted(blocks, key=lambda b: b["start"]):
        if out and b["start"] <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b["end"]))
        else:
            out.append((b["start"], b["end"]))
    return out


@command("review_task", affects_plan=True)
def review_task(ctx: Ctx, inp: ReviewTaskInput) -> Changed:
    """Answer the Review for one task's time that day: all done, some (`minutes`), none, or the whole task finished."""
    day = date.fromisoformat(inp.date) if inp.date else ctx.today
    blocks, _ = asked_about(ctx, ended_blocks(ctx, day, inp.item_id))
    if not blocks:
        raise FieldError("item_id", f"T{inp.item_id} has no time on {day} to answer for")
    planned = sum(b["end"] - b["start"] for b in blocks)
    status, share = ("done" if inp.status == "finished" else inp.status), 1.0
    if inp.status == "partial":
        if inp.minutes is None:
            raise FieldError("minutes", "say how much you did")
        share = min(1.0, max(0.0, inp.minutes / planned))
    for block in blocks:
        write_review(ctx, block, status, share)
    item = require_item(ctx, inp.item_id)
    if inp.status == "finished" and item.status != "done":
        finish(ctx, inp.item_id)
    if all(g.answer is not None for g in day_gaps(ctx, day)):
        ctx.db.upsert("reviews", {"user_id": ctx.user_id, "date": day.isoformat()}, {"submitted_utc": ctx.now_text})
        refit(ctx)  # the review is where comparisons are answered (§21.2)
    said = {
        "done": "all done",
        "partial": f"{round(share * planned)} min done",
        "not_done": "Friday plans it again",
        "finished": "finished",
    }[inp.status]
    return Changed(message=f"{item.title}: {said}")


def find_day_block(ctx: Ctx, day: date, key: str) -> dict[str, Any]:
    item_id, start = parse_block_key(ctx, key)
    found = day_blocks(ctx, day, answering=True)
    block = next((b for b in found if b["item_id"] == item_id and b["start"] == start), None)
    if block is None:
        raise FieldError("block_key", f"no block {key} on {day}")
    return block


def reviewed_minutes(ctx: Ctx, block: dict[str, Any]) -> int | None:
    """What a review (or `settle`) recorded for this block, or None when it isn't settled yet."""
    found = rows(
        ctx.conn,
        "SELECT minutes FROM progress WHERE user_id = ? AND source = 'review' AND block_key = ?",
        [ctx.user_id, block_key(block["item_id"], block["start"])],
    )
    return found[-1]["minutes"] if found else None


def write_review(ctx: Ctx, block: dict[str, Any], status: str, share: float) -> None:
    """Settle one block: its share of the block's minutes, in place of what an earlier answer recorded for it or the
    night assumed (23 Dec: yesterday's hour, assumed done at night and answered "All of it" in the morning, counted
    twice, and "None" left it done). Changed where it stands: a slider moved since still says the total (`retime`)."""
    if not 0 <= share <= 1:
        raise FieldError("share", "must be between 0 and 1")
    key = block_key(block["item_id"], block["start"])
    minutes = round({"done": 1.0, "partial": share, "not_done": 0.0}[status] * (block["end"] - block["start"]))
    earlier = rows(
        ctx.conn,
        "SELECT id FROM progress WHERE user_id = ? AND source IN ('review', 'assumed') AND block_key = ? ORDER BY id",
        [ctx.user_id, key],
    )
    if not earlier:
        write_progress(ctx, block["item_id"], minutes, "review", block["start"], block["end"], key)
        return
    said = {"start_utc": format_utc(block["start"]), "end_utc": format_utc(block["end"]), "minutes": minutes}
    ctx.db.update("progress", {"id": earlier[0]["id"]}, said | {"source": "review"})
    for row in earlier[1:]:
        ctx.db.delete("progress", {"id": row["id"]})


@command("settle", affects_plan=True)
def settle(ctx: Ctx, inp: SettleInput) -> Changed:
    """Settle one of the past blocks the plan still holds (today's, or a missed one from the day before) before the
    review ("did you finish it?"); the review keeps the answer."""
    item_id, start = parse_block_key(ctx, inp.block_key)
    day = planning_date(start, ctx.tz, ctx.day_start)
    if day > ctx.today:
        raise FieldError("block_key", "that block hasn't happened yet")
    until = parse_utc(ctx.utc(inp.until, "until")) if inp.until else None
    unlog(ctx, item_id, start, until or planned_end(ctx, item_id, start))
    block = find_day_block(ctx, day, inp.block_key)
    write_review(ctx, block, inp.status, inp.share)
    if until:  # the calendar joins a block's pieces (each replan cuts one): the rest of the span goes with it
        for piece in day_blocks(ctx, day, answering=True):
            if piece["item_id"] == item_id and start < piece["start"] < until:
                write_review(ctx, piece, inp.status, inp.share)
    return Changed(
        message={"done": "Marked done", "partial": "Marked partly done", "not_done": "Marked not done"}[inp.status]
    )


def planned_end(ctx: Ctx, item_id: int, start: int) -> int:
    """When the current plan's block of an item that began at `start` ends; `start` when it has none."""
    plan = current_plan(ctx.conn, ctx.user_id)
    found = one(
        ctx.conn,
        "SELECT end_utc FROM blocks WHERE plan_id = ? AND item_id = ? AND start_utc = ?",
        [plan["id"] if plan else None, item_id, format_utc(start)],
    )
    return parse_utc(found["end_utc"]) if found else start


def unlog(ctx: Ctx, item_id: int, start: int, end: int) -> None:
    """The hours you logged of an item between two moments taken back, as a new answer for its block there says what
    happened: "Didn't do it? Plan it again" on a block logged by mistake. Cut where they stand, for the slider's sake
    (`retime`); what you logged before and after stays."""
    for r in recorded_sittings(ctx, item_id, start, end):
        if r["source"] == "timer":
            continue
        kept = uncovered(parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), [(start, end)])
        parts = [{"start_utc": format_utc(lo), "end_utc": format_utc(hi), "minutes": hi - lo} for lo, hi in kept]
        if not parts:
            ctx.db.delete("progress", {"id": r["id"]})
        for n, part in enumerate(parts):
            if n == 0:
                ctx.db.update("progress", {"id": r["id"]}, part)
            else:
                ctx.db.insert("progress", {k: v for k, v in (r | part).items() if k not in ("id", "user_id")})


def skip_missed_routines(ctx: Ctx, before: int) -> None:
    """A lunch whose window has passed is skipped, not owed: it stayed in To-do for weeks, "not planned"."""
    for r in rows(
        ctx.conn,
        "SELECT id FROM items WHERE user_id = ? AND status = 'todo' AND preset = 'Routine' AND series_id IS NOT NULL "
        "AND due_utc <= ?",
        [ctx.user_id, format_utc(before)],
    ):
        ctx.db.update("items", {"id": r["id"]}, {"status": "skipped", "updated_utc": ctx.now_text})


@command("close_day", affects_plan=True)
def close_day(ctx: Ctx, inp: DateInput) -> Changed:
    """Write `assumed` progress for a past day's unreviewed blocks (§8). The nightly job runs this with no day: every
    day that ended since it last ran, yesterday on most nights, each day of a week the computer was off (23 Dec: only
    yesterday was closed, so the first plan back counted the week's work done, and the next one planned it again)."""
    yesterday = ctx.today - timedelta(days=1)
    day = date.fromisoformat(inp.date) if inp.date else yesterday
    if day >= ctx.today:
        raise FieldError("date", "only a day that has ended can be closed")
    skip_missed_routines(ctx, day_bounds(ctx, ctx.today)[0])
    if inp.date is None:
        before = [close(ctx, d) for d in planned_days(ctx) if d < yesterday]
        if any(before):
            return Changed(message=f"Assumed {sum(before) + close(ctx, day)} blocks done since you were last here")
    if closed_by_you(ctx, day):
        return Changed(message=f"Nothing to assume for {day}")
    return Changed(message=f"Assumed {close(ctx, day)} blocks done on {day}")


def planned_days(ctx: Ctx) -> list[date]:
    """The days the current plan has blocks on, in order."""
    plan = current_plan(ctx.conn, ctx.user_id)
    if plan is None:
        return []
    starts = rows(ctx.conn, "SELECT start_utc FROM blocks WHERE plan_id = ?", [plan["id"]])
    return sorted({planning_date(parse_utc(r["start_utc"]), ctx.tz, ctx.day_start) for r in starts})


def closed_by_you(ctx: Ctx, day: date) -> bool:
    """Whether a day's Review was sent, or nothing is assumed done at all (your setting)."""
    reviewed = rows(ctx.conn, "SELECT 1 FROM reviews WHERE user_id = ? AND date = ?", [ctx.user_id, day.isoformat()])
    return bool(reviewed) or ctx.settings["planner"].assume_unreviewed != "done"


def close(ctx: Ctx, day: date) -> int:
    """A past day's unanswered blocks written as done; returns how many."""
    if closed_by_you(ctx, day):
        return 0
    lo, hi = day_bounds(ctx, day)
    recorded = rows(
        ctx.conn,
        "SELECT * FROM progress WHERE user_id = ? AND start_utc < ? AND end_utc > ?",
        [ctx.user_id, format_utc(hi), format_utc(lo)],
    )
    written, sliders = 0, slider_rows(ctx)
    for block in day_blocks(ctx, day):
        key = block_key(block["item_id"], block["start"])
        settled = any(r["block_key"] == key for r in recorded)
        slid = slid_since(sliders.get(block["item_id"], ()), block["start"])  # in what the slider said already
        if not settled and not slid and not block["tentative"]:
            write_progress(
                ctx, block["item_id"], block["end"] - block["start"], "assumed", block["start"], block["end"], key
            )
            written += 1
    return written


def slider_rows(ctx: Ctx) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {}
    for r in rows(ctx.conn, "SELECT * FROM progress WHERE user_id = ? AND source = 'slider'", [ctx.user_id]):
        out.setdefault(r["item_id"], []).append(r)
    return out
