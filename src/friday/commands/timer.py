"""The timer and progress rows, shared by the progress and item commands. The timer keeps seconds, so the bar can
tick; everything else in Friday is whole minutes. It is an overlay on the plan, never a change to it (§8 rule 2).

Several things can be timed at once (2 Nov: "working on two things at once even if friday didn't originally plan
to"): laundry running while you read. The one started last is "the timer", the one the plan holds at now and the
Now bar shows first; the others run alongside it, and each gets the whole time it ran."""

import time
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from friday.api.commands import TimerOut
from friday.commands.fields import require_item
from friday.commands.owners import shown
from friday.commands.registry import Ctx
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.core.time import EPOCH, clock_time, format_utc, parse_local, parse_utc, to_utc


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


TAP_LATE_S = 60  # a Start tapped this long before its command came counts from the tap


def started_text(ctx: Ctx, at: str | None = None) -> str:
    """Now, to the second when it can be: a timer that ticked only in whole minutes looked dead for a minute. Or when
    you tapped Start (`at`, local): a minute or more before its command came, from then (18 Dec); never more than a
    day back. A tap that seems later than now is now: the phone's clock runs a little apart from this one (19 Dec: such
    Starts were refused, and the phone took them back); a time you chose later than now is refused."""
    if at:
        now = time.time() if on_the_wall_clock(ctx) else ctx.now_utc * 60
        tapped = tapped_seconds(ctx, at)
        if chosen(at) and tapped > now + 5:
            raise FieldError("at", "that's later than now")
        if now - tapped > 86_400:
            raise FieldError("at", "that's more than a day ago")
        if now - tapped >= TAP_LATE_S:
            return datetime.fromtimestamp(tapped, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if on_the_wall_clock(ctx):
        return datetime.fromtimestamp(time.time(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return format_utc(ctx.now_utc)


def tapped_minute(ctx: Ctx, at: str | None) -> int | None:
    """When a stop said it was (`at`, local), as UTC minutes, or None for now: a phone's tap, to the second, a minute or
    more before its command came, counts from the tap, and within the minute from now (18 Dec); a time to the minute
    (the Mac's "Forgot to stop?") as said. A tap never more than a day back; one that seems later than now is now (19
    Dec: the clocks differ, it wasn't tapped in the future)."""
    if not at:
        return None
    if chosen(at):
        return parse_utc(ctx.utc(at, "at"))
    tapped = tapped_before(ctx, at)
    if tapped is not None and ctx.now_utc - tapped > 1440:
        raise FieldError("at", "that's more than a day ago")
    return tapped


def tapped_before(ctx: Ctx, at: str | None) -> int | None:
    """When a phone's tap was, as UTC minutes, when that's a minute or more before its command came, however long ago
    (a Mac shut for a weekend); None for now."""
    if not at:
        return None
    now = time.time() if on_the_wall_clock(ctx) else ctx.now_utc * 60
    tapped = tapped_seconds(ctx, at)
    return None if now - tapped < TAP_LATE_S else int(tapped // 60)


def chosen(at: str | None) -> bool:
    """A time you chose, to the minute (the Mac's "ended at", Forgot to stop?), not a phone's tap, to the second."""
    return at is not None and len(at) <= 16


def moment_said(ctx: Ctx, local: str | None, field: str = "at") -> int:
    """When a meal, nap or sleep tap was, as UTC minutes: a phone's tap from then when it came a minute or more later,
    else now (18 Dec); a time you chose as said, never later than now; none, now."""
    if local and not chosen(local):
        minute = tapped_minute(ctx, local)
        return ctx.now_utc if minute is None else minute
    moment = parse_utc(ctx.utc(local, field)) if local else ctx.now_utc
    if moment > ctx.now_utc + 5:
        raise FieldError(field, "that's later than now")
    return moment


def moment_in(ctx: Ctx, local: str, zone: str, field: str = "at") -> int:
    """A time you chose for a record kept on another zone's clock, as UTC minutes: read on that clock, as its popup
    shows it (19 Dec: a New York lunch edited from Los Angeles was read on Los Angeles' clock, three hours off); never
    later than now."""
    try:
        moment = to_utc(parse_local(local), zone)
    except ValueError as error:
        raise FieldError(field, f"{local!r} isn't a time like 2026-10-19T08:50") from error
    if moment > ctx.now_utc + 5:
        raise FieldError(field, "that's later than now")
    return moment


def tapped_seconds(ctx: Ctx, at: str) -> float:
    """A local time, `2026-10-19T08:50` or to the second, in your zone, as seconds since 1970."""
    for shape in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(at, shape).replace(tzinfo=ZoneInfo(ctx.tz)).timestamp()
        except ValueError:
            continue
    raise FieldError("at", f"{at!r} isn't a time like 2026-10-19T08:50")


def elapsed_seconds(ctx: Ctx, timer: dict[str, Any]) -> int:
    start_s = (datetime.fromisoformat(timer["start_utc"]).replace(tzinfo=None) - EPOCH).total_seconds()
    now_s = time.time() if on_the_wall_clock(ctx) else ctx.now_utc * 60
    return max(0, int(now_s - start_s))


def timer_out(ctx: Ctx, timer: dict[str, Any], message: str = "") -> TimerOut:
    seconds = elapsed_seconds(ctx, timer)
    return TimerOut(
        item_id=timer["item_id"],
        title=shown(ctx, require_item(ctx, timer["item_id"])),
        started=ctx.local(timer["start_utc"]),
        minutes=seconds // 60,
        elapsed_s=seconds,
        message=message,
    )


def ran(seconds: int) -> str:
    """4 min 40 s, not "5 min": a sitting too short to count, said as long as it really was."""
    m, s = divmod(seconds, 60)
    return f"{m} min {s} s" if m and s else f"{m} min" if m else f"{s} s"


def tap_ends(ctx: Ctx, at: int | None, item_id: int | None) -> int | None:
    """A tap's minute as a timer's end: the minute after it, for one begun in that same minute (23 Dec, the audit: Start
    and Stop tapped within a minute while the Mac slept, the Stop was refused as before the Start, and the night
    counted)."""
    timer = running(ctx, item_id)
    return at + 1 if at is not None and timer is not None and at == parse_utc(timer["start_utc"]) else at


def stop_when_done(ctx: Ctx, item_id: int, when: int | None) -> None:
    """The timer on something now done stops with it, any other goes on: when it was ticked off (`when`, UTC minutes;
    None, now), or now if it began after that (on the Mac, before the phone's Done came)."""
    timer = running(ctx, item_id)
    if timer is None:
        return
    if when is not None and when < parse_utc(timer["start_utc"]):
        when = None
    stop_timer(ctx, tap_ends(ctx, when, item_id), item_id)


def stop_timer(ctx: Ctx, at: int | None = None, item_id: int | None = None) -> TimerOut:
    """Write a running session as `timer` progress (to the nearest minute; under `shortest_sitting_min`, nothing)
    and clear its timer: `item_id`'s, else the one started last; the others go on. `at`: when you really stopped,
    earlier than now (28 Oct: a timer left running counted, and taught Friday, hours you didn't work)."""
    timer = running(ctx, item_id)
    if timer is None:
        said = "No timer running" if item_id is None else f"T{item_id} isn't being timed"
        return TimerOut(item_id=None, started=None, message=said)
    seconds = elapsed_seconds(ctx, timer)
    start = parse_utc(timer["start_utc"])
    if at is not None:
        if at <= start:
            raise FieldError("at", f"must be after you started, at {clock_time(ctx.local(timer['start_utc']))}")
        if at > ctx.now_utc:
            raise FieldError("at", "must not be later than now")
        seconds = min(seconds, (at - start) * 60)
    minutes = round(seconds / 60)
    shortest = ctx.settings["planner"].shortest_sitting_min
    counts = seconds >= shortest * 60  # 4 min 40 s is under five, though it rounds to it
    if counts:
        write_progress(ctx, timer["item_id"], minutes, "timer", start, start + minutes)
    ctx.db.delete("timer", {"user_id": ctx.user_id, "item_id": timer["item_id"]})
    title = shown(ctx, require_item(ctx, timer["item_id"]))
    said = f"{minutes} min" if counts else f"{ran(seconds)}, too short to count (under {shortest} min)"
    return TimerOut(
        item_id=timer["item_id"],
        title=title,
        started=ctx.local(timer["start_utc"]),
        minutes=minutes if counts else 0,  # what was recorded
        elapsed_s=seconds,
        message=f"Stopped {title} after {said}",
    )
