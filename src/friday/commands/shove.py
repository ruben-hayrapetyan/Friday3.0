"""Shove: clear time for yourself (DESIGN §15.4). Nothing is created if it would make something later, unless you
choose to: the answer is the must-do list, and `decision` says what to do about it."""

import dataclasses
import json
from dataclasses import dataclass, field
from datetime import date, timedelta

from friday.api.commands import Changed, MustDo, ShoveInput, ShoveOutput, UnshoveInput
from friday.commands.fields import insert_item, new_item
from friday.commands.registry import Ctx, command
from friday.commands.series import delete_item
from friday.core.dates import WEEKDAY_NAMES, day_words, next_weekday, parse_duration, parse_time, read_date
from friday.core.db import one
from friday.core.items import FieldError, Item
from friday.core.time import clock_time, format_utc, local_midnight, to_local, to_utc
from friday.engine.executor import edf, subtract
from friday.planner.build import BuildInput, Pin, build_problem, id_of
from friday.planner.inputs import executor_input
from friday.planner.prepare import build_input
from friday.planner.service import what_if
from friday.planner.snapshot import Snapshot, read_snapshot, take_snapshot
from friday.planner.store import current_plan

Range = tuple[int, int]
NEW_LOCK = 1 << 40  # a lock not made yet counts as the newest: later than every pin's number


def parse_range(ctx: Ctx, text: str) -> list[Range]:
    """`30m`, `1h`, `12:00-13:30` (today, or `12:00-13:30 wed`), `rest`, `day fri` or `day fri sat`: one range per
    day."""
    words = text.lower().split()
    if not words:
        raise FieldError("range", "say how long, or which times or days")
    if words[0] == "rest":
        return [(ctx.now_utc, day_start_utc(ctx, ctx.today + timedelta(days=1)))]
    if words[0] == "day":
        return [whole_day(ctx, day) for day in days_named(ctx, words[1:])]
    if "-" in words[0]:
        first, _, last = words[0].partition("-")
        a, b = parse_time(first), parse_time(last)
        if a is not None and b is not None and b <= a and b <= ctx.day_start:
            b += 24 * 60  # `11pm-12am`, `11pm-1am`: on into that night, not a backwards range
        if a is None or b is None or b <= a:
            raise FieldError("range", f"{text!r} isn't a time range like 12:00-13:30")
        # Times on a day, by the calendar: at 1am Tuesday "12:00-13:30" is Tuesday's noon, though the planning day
        # (which starts at 4am) is still Monday's.
        calendar_today = to_local(ctx.now_utc, ctx.tz).date()
        on = read_date(words, 1, calendar_today) if len(words) > 1 else None
        if len(words) > 1 and (on is None or on[1] != len(words) - 1):
            raise FieldError("range", f"{' '.join(words[1:])!r} isn't a day")
        midnight = local_midnight(on[0] if on else calendar_today)
        return [(to_utc(midnight + timedelta(minutes=a), ctx.tz), to_utc(midnight + timedelta(minutes=b), ctx.tz))]
    minutes = parse_duration(words[0])
    if minutes is None:
        raise FieldError("range", f"{text!r} isn't a length, a time range, `rest` or `day …`")
    return [(ctx.now_utc, ctx.now_utc + minutes)]


def day_start_utc(ctx: Ctx, day: date) -> int:
    return to_utc(local_midnight(day) + timedelta(minutes=ctx.day_start), ctx.tz)


def whole_day(ctx: Ctx, day: date) -> Range:
    start = max(ctx.now_utc, day_start_utc(ctx, day))  # today's starts now
    return start, day_start_utc(ctx, day + timedelta(days=1))


def days_named(ctx: Ctx, words: list[str]) -> list[date]:
    out, i = [], 0
    while i < len(words):
        found = read_date(words, i, ctx.today)
        if found is None:
            raise FieldError("range", f"{words[i]!r} isn't a day")
        out.append(found[0])
        i += found[1]
    return out or [next_weekday(ctx.today, WEEKDAY_NAMES["mon"])]


def shove_item(ctx: Ctx, span: Range, fake_id: int | None = None) -> Item:
    item = new_item(
        ctx,
        {
            "title": "Shoved",
            "preset": "Event",
            "when": "fixed",
            "event_kind": "shove",
            "start_utc": format_utc(span[0]),
            "end_utc": format_utc(span[1]),
        },
    )
    return dataclasses.replace(item, id=fake_id) if fake_id is not None else item


@dataclass
class Clearing:
    """What a shove does, worked out before the database is taken to write (registry.Spec.work_out): the plan is tried
    for it, seconds on a full week."""

    spans: list[Range]  # what it clears; none: `message` says why
    must_do: list[MustDo] = field(default_factory=list)
    locks: list[tuple[int, int, int]] = field(default_factory=list)  # item, from, to: must-dos kept where they are
    message: str = ""


def nothing_late_now(ctx: Ctx) -> bool:
    plan = current_plan(ctx.conn, ctx.user_id)
    return plan is None or json.loads(plan["stage_values"])["deadlines"] == 0


def must_dos(ctx: Ctx, snapshot: Snapshot, inp: BuildInput, spans: list[Range]) -> list[MustDo]:
    """Items that would get later with the range cleared, and the hours each had planned in it."""
    fakes = [shove_item(ctx, span, -(n + 1)) for n, span in enumerate(spans)]
    extra = what_if(inp, lambda i: dataclasses.replace(i, items=[*i.items, *fakes]), with_fallback=True)
    titles = {i.id: i.title for i in snapshot.items}
    out = []
    for item_id, hours in sorted(extra.items()):
        planned = sum(b - a for _, a, b in blocks_inside(snapshot, {item_id}, spans)) / 60
        out.append(
            MustDo(
                item_id=item_id,
                title=titles.get(item_id, ""),
                extra_late_hours=hours,
                planned_hours_in_range=round(planned, 2),
            )
        )
    return out


def blocks_inside(snapshot: Snapshot, items: set[int], spans: list[Range]) -> list[tuple[int, int, int]]:
    """Those items' planned time inside the range: item, from, to."""
    return [
        (block.item_id, max(block.start_utc, lo), min(block.end_utc, hi))
        for block in snapshot.plan_blocks
        if block.item_id in items
        for lo, hi in spans
        if max(block.start_utc, lo) < min(block.end_utc, hi)
    ]


def executor_says_fine(inp: BuildInput, spans: list[Range]) -> bool:
    deadlines = executor_input(inp, build_problem(inp))
    return edf(deadlines.jobs, subtract(deadlines.free, spans)).feasible


def must_dos_if_any(ctx: Ctx, snapshot: Snapshot, planning: BuildInput, spans: list[Range]) -> list[MustDo]:
    # The quick answer counts locked work as done where it's locked, so it can't say what clearing that time costs
    # (23 Dec, the audit: time you had locked for an essay was cleared without a question, and the essay went late).
    locked = any(p.kind == "locked" and p.start_utc < hi and p.end_utc > lo for p in planning.pins for lo, hi in spans)
    if not locked and nothing_late_now(ctx) and executor_says_fine(planning, spans):
        return []
    return must_dos(ctx, snapshot, planning, spans)


def work_out(ctx: Ctx, inp: ShoveInput) -> Clearing:
    if inp.decision == "cancel":
        return Clearing([], message="Nothing changed")
    if inp.decision == "shove_anyway":
        return Clearing(spans_of(ctx, inp.range))
    # inside another command's transaction (kept from What if), it's read in that one
    read = read_snapshot if ctx.conn.in_transaction else take_snapshot
    return clearing(ctx, read(ctx.conn, ctx.now_utc, ctx.user_id), inp.range, inp.decision)


def spans_of(ctx: Ctx, given: str) -> list[Range]:
    spans = [(a, b) for a, b in parse_range(ctx, given) if b > a]
    if not spans:
        raise FieldError("range", f"{given!r} is no time at all")
    return spans


def clearing(ctx: Ctx, snapshot: Snapshot, given: str, decision: str) -> Clearing:
    """What clearing a range asks, or clears around the must-dos kept, with things as they are in `snapshot`: yours, or
    what What if is trying (commands/whatif.py whatif_shove)."""
    spans = spans_of(ctx, given)
    planning = build_input(snapshot)
    late = must_dos_if_any(ctx, snapshot, planning, spans)
    if decision == "keep_must_dos":
        return keeping(ctx, snapshot, planning, spans, late)
    if not late:
        return Clearing(spans)
    names = ", ".join(f"{m.title} (+{m.extra_late_hours:g} h)" for m in late)
    return Clearing([], late, message=f"Clearing that would make these later: {names}")


def keeping(
    ctx: Ctx, snapshot: Snapshot, planning: BuildInput, spans: list[Range], late: list[MustDo]
) -> Clearing:  # fmt: skip
    """The range without the must-dos planned in it, which are locked there. Keeping them never makes one late (23
    Dec, the audit), so the gaps left are checked again before anything is cleared: what goes late is often not what
    sits in the range (clearing the problem set's hour pushes the essay after it past its due), and then all the work
    there with a hard due is kept, not only what was named."""
    locked = [(p.start_utc, p.end_utc) for p in planning.pins if p.kind == "locked"]
    named = {m.item_id for m in late}
    with_dues = {
        id_of(k) for k, i in build_problem(planning).items.items() if i.firmness == "hard" and i.due_utc is not None
    }
    for keep in (named, named | with_dues):
        kept = blocks_inside(snapshot, keep, spans)
        gaps = subtract(spans, [*locked, *((a, b) for _, a, b in kept)])
        if not gaps:
            return Clearing([], message="All of that time is must-dos, so nothing was cleared")
        locks = [(item, a, b) for item, lo, hi in kept for a, b in subtract([(lo, hi)], locked)]
        pins = [*planning.pins, *(Pin(item, a, b, created=NEW_LOCK) for item, a, b in locks)]
        still = must_dos_if_any(ctx, snapshot, dataclasses.replace(planning, pins=pins), gaps)
        if not still:
            return Clearing(gaps, late, locks)
    return Clearing([], message=f"Can't clear that without making {listed([m.title for m in still])} late")


def listed(titles: list[str]) -> str:
    return titles[0] if len(titles) == 1 else f"{', '.join(titles[:-1])} and {titles[-1]}"


@command("shove", affects_plan=True, work_out=work_out)
def shove(ctx: Ctx, inp: ShoveInput) -> ShoveOutput:
    """Clear time: `30m`, `12:00-13:30`, `rest`, `day fri`. Nothing is made later without your say."""
    clearing = ctx.worked or work_out(ctx, inp)
    if not clearing.spans:
        return ShoveOutput(must_do=clearing.must_do, message=clearing.message)
    for item_id, start, end in clearing.locks:
        ctx.db.insert(
            "pins",
            {
                "item_id": item_id,
                "start_utc": format_utc(start),
                "end_utc": format_utc(end),
                "kind": "locked",
                "created_utc": ctx.now_text,
            },
        )
    created = [insert_item(ctx, shove_item(ctx, span)) for span in clearing.spans]
    cleared = "; ".join(spoken(ctx, a, b) for a, b in clearing.spans)
    day = planning_day(ctx, clearing.spans[0][0])
    return ShoveOutput(created=created, must_do=clearing.must_do, message=f"Cleared {cleared}", day=day)


def planning_day(ctx: Ctx, at: int) -> str:
    """The calendar column a moment falls in: 1am is still the night before, until the day starts."""
    return (to_local(at, ctx.tz) - timedelta(minutes=ctx.day_start)).date().isoformat()


def spoken(ctx: Ctx, start: int, end: int) -> str:
    """A cleared stretch as you'd say it: "today 4–5pm", "Mon, Oct 26, 4–5pm"."""
    a, b = to_local(start, ctx.tz), to_local(end, ctx.tz)
    day = "today" if a.date() == ctx.today else day_words(a)
    if end - start >= 20 * 60:  # a whole planning day, 4am to 4am: not "4–4am" (audit, 8 Nov)
        return f"all of {day}"
    first = clock_time(a)
    if (a.hour < 12) == (b.hour < 12):
        first = first.removesuffix("am").removesuffix("pm")  # "4–5pm", not "4pm–5pm"
    times = f"{first}–{clock_time(b)}"
    return f"today {times}" if day == "today" else f"{day}, {times}"


@command("unshove", affects_plan=True)
def unshove(ctx: Ctx, inp: UnshoveInput) -> Changed:
    """Remove the most recent shove, or a given one."""
    found = one(
        ctx.conn,
        "SELECT id FROM items WHERE user_id = ? AND event_kind = 'shove' AND status = 'todo' "
        "AND (? IS NULL OR id = ?) ORDER BY created_utc DESC, id DESC LIMIT 1",
        [ctx.user_id, inp.id, inp.id],
    )
    if found is None:
        raise FieldError("id", "no shove to remove")
    delete_item(ctx, found["id"])
    return Changed(message=f"Removed shove T{found['id']}")
