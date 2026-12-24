"""The timer and progress rows, shared by the progress and item commands. The timer keeps seconds, so the bar can
tick; everything else in Friday is whole minutes. It is an overlay on the plan, never a change to it (§8 rule 2).

Several things can be timed at once (2 Nov: "working on two things at once even if friday didn't originally plan
to"): laundry running while you read. The one started last is "the timer", the one the plan holds at now and the
Now bar shows first; the others run alongside it, and each gets the whole time it ran."""

import time
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from friday.api.commands import TimerOut
from friday.commands.fields import require_item
from friday.commands.owners import shown
from friday.commands.registry import Ctx
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.core.time import EPOCH, clock_time, format_utc, parse_local, parse_utc, to_utc
from friday.planner.timed import background_ids, recorded_spans, sittings_between, timed_over, uncovered


def write_progress(
    ctx: Ctx,
    item_id: int,
    minutes: int,
    source: str,
    start: int | None = None,
    end: int | None = None,
    key: str | None = None,
) -> None:
    ctx.db.insert(
        "progress",
        {
            "item_id": item_id,
            "start_utc": format_utc(start) if start is not None else None,
            "end_utc": format_utc(end) if end is not None else None,
            "minutes": max(0, minutes),
            "source": source,
            "block_key": key,
            "created_utc": ctx.now_text,
        },
    )


def record_work(ctx: Ctx, item_id: int, start: int, end: int, source: str) -> int:
    """Time worked on an item, timed, logged or said in a review: what of it isn't recorded already, in place of what
    the night assumed there. Returns the minutes that adds. One rule for them all, so a minute worked is counted once,
    however Friday hears of it (24 Dec, the audit: hours logged twice, or timed on the Mac and then come from the
    phone, were added up)."""
    had = recorded_spans(rows(ctx.conn, "SELECT * FROM progress WHERE item_id = ? AND start_utc < ? AND end_utc > ?",
                              [item_id, format_utc(end), format_utc(start)]))  # fmt: skip
    timer = running(ctx, item_id)
    if timer is not None:  # what it has so far is recorded when it stops
        had.append((parse_utc(timer["start_utc"]), ctx.now_utc))
    new = uncovered(start, end, had)
    for lo, hi in new:
        write_progress(ctx, item_id, hi - lo, source, lo, hi)
    drop_assumed(ctx, start, end)
    return sum(hi - lo for lo, hi in new)


def drop_assumed(ctx: Ctx, lo: int, hi: int, all_of_it: bool = False) -> None:
    """What the night assumed done between two moments, where what you timed says otherwise: a block of the timed task,
    or one mostly under other things you timed (§8 rule 1, planner/timed.py). 23 Dec: work timed on the phone while the
    Mac slept came in after the night had closed that day, and counted beside what was assumed of it. `all_of_it`:
    nothing is assumed any more (your setting)."""
    sittings = sittings_between(ctx.conn, ctx.user_id, lo - 1440, hi + 1440, ctx.now_utc)
    background = background_ids(ctx.conn, ctx.user_id)
    for r in rows(
        ctx.conn,
        "SELECT * FROM progress WHERE user_id = ? AND source = 'assumed' AND start_utc < ? AND end_utc > ?",
        [ctx.user_id, format_utc(hi), format_utc(lo)],
    ):
        span = parse_utc(r["start_utc"]), parse_utc(r["end_utc"])
        if all_of_it or timed_over(r["item_id"], *span, sittings, background) is not None:
            ctx.db.delete("progress", {"id": r["id"]})


MAX_AT_ONCE = 3  # things timed at once: laundry and the dishwasher while you read


def running(ctx: Ctx, item_id: int | None = None) -> dict[str, Any] | None:
    """The timer on `item_id`; without one, the one started last."""
    if item_id is not None:
        return one(ctx.conn, "SELECT * FROM timer WHERE user_id = ? AND item_id = ?", [ctx.user_id, item_id])
    return one(ctx.conn, "SELECT * FROM timer WHERE user_id = ? ORDER BY start_utc DESC, rowid DESC LIMIT 1",
               [ctx.user_id])  # fmt: skip


def all_running(ctx: Ctx) -> list[dict[str, Any]]:
    """Every timer, the first started first."""
    return rows(ctx.conn, "SELECT * FROM timer WHERE user_id = ? ORDER BY start_utc, rowid", [ctx.user_id])


def on_the_wall_clock(ctx: Ctx) -> bool:
    """Whether the command's clock is the real one (a test's or the demo's has no seconds)."""
    return ctx.now_utc == int(time.time() // 60)


def now_seconds(ctx: Ctx) -> float:
    """Now as seconds since 1970, to the second when it can be."""
    return time.time() if on_the_wall_clock(ctx) else ctx.now_utc * 60


def begun_seconds(timer: dict[str, Any]) -> float:
    """When a timer was started, as seconds since 1970."""
    return (datetime.fromisoformat(timer["start_utc"]).replace(tzinfo=None) - EPOCH).total_seconds()


TAP_LATE_S = 60  # a tap this long in coming came late: what was begun after it stands; and a time you chose is now
TAP_AHEAD_S = 5 * 60  # a phone's clock may run this far ahead of this one: such a tap is now, not another hour's


def tapped(ctx: Ctx, at: str | None) -> float | None:
    """When a phone's tap was (`at`, local, to the second), as seconds since 1970; None for now. Always the tap's own
    time (24 Dec, the user's answer; from 18 Dec one that came within the minute was from when it came). One that seems
    later than now is now (19 Dec: the clocks differ, it wasn't tapped in the future). However long ago (23 Dec, the
    audit: with the Mac shut for a weekend, everything tapped was refused as "more than a day ago", and a timer stopped
    on Friday ran until Monday)."""
    if not at or chosen(at):
        return None
    when = tapped_seconds(ctx, at)
    return when if when <= now_seconds(ctx) else None


def came_late(ctx: Ctx, tap: float | None) -> bool:
    """Whether a tap was a minute or more in coming (the Mac asleep, iCloud slow), so things may have happened since:
    what was begun after it isn't what it was tapped on. Within the minute, what looks later is only the clocks."""
    return tap is not None and now_seconds(ctx) - tap >= TAP_LATE_S


def just_after(ctx: Ctx, moment: int, since: int) -> int:
    """A tap's minute, for what was under way `since`: from up to a minute before it, a minute into it. The phone's
    clock runs a little apart from the Mac's (24 Dec: counted from the tap, a meal ended or changed within its first
    minute would be refused as before it, and a nap left running at Going to bed)."""
    return min(ctx.now_utc, since + 1) if since - 1 <= moment <= since else moment


def start_said(ctx: Ctx, at: str | None) -> float | None:
    """When a Start said it was, as seconds since 1970, or None for now: a phone's tap, or a time you chose, by now and
    within the last day."""
    if not chosen(at):
        return tapped(ctx, at)
    when = parse_utc(ctx.utc(at or "", "at")) * 60
    if when > now_seconds(ctx) + 5:
        raise FieldError("at", "that's later than now")
    if now_seconds(ctx) - when > 86_400:
        raise FieldError("at", "that's more than a day ago")
    return when if now_seconds(ctx) - when >= TAP_LATE_S else None


def started_text(ctx: Ctx, begun: float | None = None) -> str:
    """When a timer begins, as stored: `begun`, else now, to the second when it can be (a timer that ticked only in
    whole minutes looked dead for a minute)."""
    if begun is None and not on_the_wall_clock(ctx):
        return format_utc(ctx.now_utc)
    return datetime.fromtimestamp(now_seconds(ctx) if begun is None else begun, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def stop_said(ctx: Ctx, at: str | None, timer: dict[str, Any] | None) -> float | None:
    """When a Stop said it was, as seconds since 1970, or None for now: a phone's tap, or a time you chose to the minute
    ("Forgot to stop?"), after the timer's start, as many whole minutes later as you said."""
    if not chosen(at) or timer is None:
        return tapped(ctx, at)
    ended, began = parse_utc(ctx.utc(at or "", "at")), parse_utc(timer["start_utc"])
    if ended <= began:
        raise FieldError("at", f"must be after you started, at {clock_time(ctx.local(timer['start_utc']))}")
    if ended > ctx.now_utc:
        raise FieldError("at", "must not be later than now")
    return begun_seconds(timer) + (ended - began) * 60


def done_said(ctx: Ctx, at: str | None) -> float | None:
    """When a Done said it was, as seconds since 1970, or None for now: a phone's tap, or a time you chose, by now."""
    if not at or not chosen(at):
        return tapped(ctx, at)
    when = parse_utc(ctx.utc(at, "at")) * 60
    return when if now_seconds(ctx) - when >= TAP_LATE_S else None


def chosen(at: str | None) -> bool:
    """A time you chose, to the minute (the Mac's "ended at", Forgot to stop?), not a phone's tap, to the second."""
    return at is not None and len(at) <= 16


def moment_said(ctx: Ctx, local: str | None, field: str = "at", since: int | None = None) -> int:
    """When a meal, nap or sleep tap was, as UTC minutes: a phone's tap, then (18 Dec); a time you chose as said, never
    later than now; none, now. `since`: when what the tap ends began (`just_after`)."""
    if local and not chosen(local):
        when = tapped(ctx, local)
        moment = ctx.now_utc if when is None else int(when // 60)
        return moment if since is None else just_after(ctx, moment, since)
    moment = parse_utc(ctx.utc(local, field)) if local else ctx.now_utc
    if moment > ctx.now_utc + 5:
        raise FieldError(field, "that's later than now")
    return moment


def moment_in(ctx: Ctx, local: str, zone: str, field: str = "at") -> int:
    """A time you chose for a record kept on another zone's clock, as UTC minutes: read on that clock, as its popup
    shows it (19 Dec: a New York lunch edited from Los Angeles was read on Los Angeles' clock, three hours off); never
    later than now."""
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise FieldError("zone", f"{zone!r} isn't a time zone like America/New_York") from error
    try:
        moment = to_utc(parse_local(local), zone)
    except ValueError as error:
        raise FieldError(field, f"{local!r} isn't a time like 2026-10-19T08:50") from error
    if moment > ctx.now_utc + 5:
        raise FieldError(field, "that's later than now")
    return moment


def tapped_seconds(ctx: Ctx, at: str) -> float:
    """A phone's tap, a local time to the second, as seconds since 1970. It says no zone, so it's read on the clock
    Friday had when it was tapped, the latest moment it can have been (23 Dec, the audit: a Start tapped at 1pm in Los
    Angeles, read once Friday had moved to New York, began three hours early; and in the hour that comes twice as the
    clocks go back, a tap was always read as the first)."""
    try:
        said = datetime.strptime(at, "%Y-%m-%dT%H:%M:%S")
    except ValueError as error:
        raise FieldError("at", f"{at!r} isn't a time like 2026-10-19T08:50:05") from error
    latest = now_seconds(ctx) + TAP_AHEAD_S
    readings = [
        (zone, said.replace(tzinfo=ZoneInfo(zone), fold=fold).timestamp())
        for zone in {ctx.tz, *(z for _, z in ctx.zones)}
        for fold in (0, 1)
    ]
    could_be = [when for zone, when in readings if when <= latest and ctx.zone_at(int(when // 60)) == zone]
    return max(could_be, default=said.replace(tzinfo=ZoneInfo(ctx.tz)).timestamp())


def elapsed_seconds(ctx: Ctx, timer: dict[str, Any]) -> int:
    return max(0, int(now_seconds(ctx) - begun_seconds(timer)))


def timer_out(ctx: Ctx, timer: dict[str, Any], message: str = "") -> TimerOut:
    seconds = elapsed_seconds(ctx, timer)
    return TimerOut(
        item_id=timer["item_id"],
        title=shown(ctx, require_item(ctx, timer["item_id"])),
        started=ctx.local(timer["start_utc"]),
        began=f"{datetime.fromtimestamp(begun_seconds(timer), UTC):%Y-%m-%dT%H:%M:%SZ}",
        minutes=seconds // 60,
        elapsed_s=seconds,
        message=message,
    )


def ran(seconds: int) -> str:
    """4 min 40 s, not "5 min": a sitting too short to count, said as long as it really was."""
    m, s = divmod(seconds, 60)
    return f"{m} min {s} s" if m and s else f"{m} min" if m else f"{s} s"


def stop_when_done(ctx: Ctx, item_id: int, when: float | None) -> None:
    """The timer on something now done stops with it, any other goes on: when it was ticked off (`when`, seconds since
    1970; None, now), or now if it began after that (on the Mac, before the phone's Done came)."""
    timer = running(ctx, item_id)
    if timer is None:
        return
    stop_timer(ctx, None if when is None or when < begun_seconds(timer) else when, item_id)


def stop_timer(ctx: Ctx, at: float | None = None, item_id: int | None = None) -> TimerOut:
    """Write a running session as `timer` progress (to the nearest minute; under `shortest_sitting_min`, nothing)
    and clear its timer: `item_id`'s, else the one started last; the others go on. `at`: when you really stopped,
    earlier than now, as seconds since 1970 (28 Oct: a timer left running counted, and taught Friday, hours you didn't
    work). To the second, so a Start taken back within its minute ends with nothing counted (23 Dec, the audit: it was
    refused as not after the start, and the timer went on); before the start, it was started again since, and goes
    on. Before it by no more than a minute, it's that Start's own: the phone's clock runs a little apart from the
    Mac's, where it may have been started (24 Dec, the audit: such a Pause was refused)."""
    timer = running(ctx, item_id)
    if timer is None:
        said = "No timer running" if item_id is None else f"T{item_id} isn't being timed"
        return TimerOut(item_id=None, started=None, message=said)
    seconds = elapsed_seconds(ctx, timer)
    start = parse_utc(timer["start_utc"])
    if at is not None:
        if at < begun_seconds(timer) - TAP_LATE_S:
            raise FieldError("at", f"must be after you started, at {clock_time(ctx.local(timer['start_utc']))}")
        seconds = max(0, min(seconds, int(at - begun_seconds(timer))))
    minutes = round(seconds / 60)
    shortest = ctx.settings["planner"].shortest_sitting_min
    before = same_sitting(ctx, timer["item_id"], start)
    # 4 min 40 s is under five, though it rounds to it
    counts = seconds + 60 * sum(r["minutes"] for r in before) >= shortest * 60
    ctx.db.delete("timer", {"user_id": ctx.user_id, "item_id": timer["item_id"]})
    recorded = record_work(ctx, timer["item_id"], start, start + minutes, "timer") if counts else 0
    if not counts:
        for r in before:
            ctx.db.delete("progress", {"id": r["id"]})
    title = shown(ctx, require_item(ctx, timer["item_id"]))
    said = f"{minutes} min" if counts else f"{ran(seconds)}, too short to count (under {shortest} min)"
    return TimerOut(
        item_id=timer["item_id"],
        title=title,
        started=ctx.local(timer["start_utc"]),
        minutes=recorded,
        elapsed_s=seconds,
        message=f"Stopped {title} after {said}",
    )


def same_sitting(ctx: Ctx, item_id: int, start: int) -> list[dict[str, Any]]:
    """The earlier parts of the sitting an item's timer is in, which was cut each time a progress bar was moved
    (`count_so_far`): its records that run up to `start`, one after another. Start pressed again begins another."""
    out: list[dict[str, Any]] = []
    while (
        row := one(
            ctx.conn,
            "SELECT p.* FROM progress p JOIN progress moved ON moved.user_id = p.user_id AND moved.source = 'slider' "
            "AND moved.created_utc = p.end_utc WHERE p.user_id = ? AND p.item_id = ? AND p.source = 'timer' "
            "AND p.end_utc = ? AND p.start_utc < p.end_utc",
            [ctx.user_id, item_id, format_utc(start)],
        )
    ) is not None:
        out.append(row)
        start = parse_utc(row["start_utc"])
    return out


def count_so_far(ctx: Ctx, item_id: int) -> None:
    """What's timed of an item so far recorded now, its timer going on from here: before its progress bar moves, which
    says the total as of then (24 Dec, the audit: half done set at 9:58 and Pause at 10 counted the hour before it
    again, and the rest of the essay left the plan). The timers started after it are cut with it, so the one started
    last is still the timer."""
    going = all_running(ctx)
    first = next((n for n, t in enumerate(going) if t["item_id"] == item_id), len(going))
    if first == len(going) or parse_utc(going[first]["start_utc"]) >= ctx.now_utc:
        return
    for timer in going[first:]:
        ctx.db.delete("timer", {"user_id": ctx.user_id, "item_id": timer["item_id"]})
        record_work(ctx, timer["item_id"], parse_utc(timer["start_utc"]), ctx.now_utc, "timer")
        ctx.db.insert("timer", {"item_id": timer["item_id"], "start_utc": started_text(ctx)})
