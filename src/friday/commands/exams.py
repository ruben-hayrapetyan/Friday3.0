"""Exams ahead and their prep (the Projects & exams page): each upcoming exam with the work that prepares for it, how
much is done and left, when the last of it is planned, and whether that is before the exam."""

import json
from collections.abc import Mapping

from friday.api.commands import ExamFocusForInput
from friday.api.types import Empty
from friday.api.views import ExamFocusFor, ExamOut, ExamPrepOut
from friday.commands.fields import item_out
from friday.commands.horizon import finishes
from friday.commands.registry import Ctx, query
from friday.core import guess
from friday.core.db import rows
from friday.core.guess import EXAM, course_code
from friday.core.items import Item
from friday.core.rows import item_from_row
from friday.core.settings import exam_focus_days, exam_focus_of, exam_focus_start
from friday.core.time import UNIT_MIN, format_utc, parse_utc
from friday.planner.progress import NOTHING, Done, done_by_item, left_of, stand
from friday.planner.store import current_plan

AHEAD_DAYS = 120  # a term's worth of what's like an exam, and of a repeating one: finals included, not next year's
# An exam you made is listed however far off it is (24 Dec, the audit: a licensing exam five months off was added, then
# on no page). A calendar's comes once Friday reads that far ahead (ahead.window_end).
AN_EXAM = "series_id IS NULL AND (event_kind = 'exam' OR preset = 'Exam')"
NEAR_MIN = 3 * 1440  # exam prep due within three days of an exam is for it (planner/build.exam_due reads it so too)


@query("exams")
def exams(ctx: Ctx, inp: Empty) -> list[ExamOut]:
    """Upcoming exams, soonest first, each with its prep: what it waits on, and exam prep for its course due at it."""
    events, work, waits = gathered(ctx)
    prep = linked_prep(events, work, waits)
    # An event named like an exam counts once something prepares for it; a class waiting on a reading doesn't.
    found = [e for e in events if is_exam(e) or (EXAM.search(e.title) and prep.get(e.id or 0))]
    done = done_by_item(ctx.conn, ctx.user_id)
    left = {i: left_of(it, done[i]) or 0 for i, it in work.items() if it.status == "todo"}
    finish = finishes(ctx, left)
    saved = current_plan(ctx.conn, ctx.user_id)
    report = json.loads(saved["report"]) if saved else {}
    late = {int(k): float(v) for k, v in report.get("late_hours", {}).items()}
    ends = last_ends(ctx)
    cut = report.get("even_cut") or {}
    # prep with no room before its due, and how much (minutes): inside the plan's days and past them alike
    no_room = {int(k): round(h * 60) for k, h in (report.get("no_room_hours") or {}).items()}
    no_room |= {i: no_room.get(i, 0) for i in report.get("no_room") or []}
    return [
        exam_out(ctx, e, [work[i] for i in prep.get(e.id or 0, [])], done, left, finish, late, ends, cut, no_room)
        for e in found
    ]


@query("exam_focus_for")
def exam_focus_for(ctx: Ctx, inp: ExamFocusForInput) -> ExamFocusFor:
    """What your exam focus rule gives an exam of this name: its days, or None."""
    return ExamFocusFor(days=rule_days(ctx, inp.title))


def rule_days(ctx: Ctx, title: str) -> int | None:
    """The rule's days for an exam of this name, its own days aside (core/settings.exam_focus_days without them)."""
    focus = exam_focus_of(ctx.settings)
    return focus.days_before if focus.on and focus.finds(title) else None


def last_ends(ctx: Ctx) -> dict[int, int]:
    """Each item's last planned minute in the saved plan (UTC minutes)."""
    plan = current_plan(ctx.conn, ctx.user_id)
    if not plan:
        return {}
    found = rows(
        ctx.conn, "SELECT item_id, max(end_utc) AS last FROM blocks WHERE plan_id = ? GROUP BY item_id", [plan["id"]]
    )
    return {r["item_id"]: parse_utc(r["last"]) for r in found}


def unfit_minutes(
    prep: list[Item], late: dict[int, float], ends: dict[int, int], no_room: Mapping[int, int] | None = None
) -> int:
    """Prep minutes the plan has no room for: what the plan says has no room before its due (`no_room`, minutes: past
    the plan's days too, where nothing is late yet), else each late prep's late hours, less the part that's only late
    because its last block ends after its own due (that part is planned, just after)."""
    out, no_room = 0.0, no_room or {}
    for p in prep:
        if no_room.get(p.id or 0):
            out += no_room[p.id or 0]
            continue
        hours = late.get(p.id or 0, 0.0)
        if not hours:
            continue
        after_due = max(0, ends[p.id or 0] - parse_utc(p.due_utc)) if p.due_utc and (p.id or 0) in ends else 0
        out += max(0.0, hours * 60 - after_due)
    return round(out)


def prep_of(ctx: Ctx, exam: Item) -> list[Item]:
    """An exam's prep, as the page shows it: what it waits on, and exam prep for its course due at it."""
    events, work, waits = gathered(ctx)
    if all(e.id != exam.id for e in events):
        events = sorted([*events, exam], key=lambda e: (e.start_utc or "", e.id or 0))
    return [work[i] for i in linked_prep(events, work, waits).get(exam.id or 0, [])]


def before_its_exam(ctx: Ctx, item: Item) -> bool:
    """Whether what an item prepares for, an exam or a quiz, hasn't begun yet."""
    events, work, waits = gathered(ctx)
    prep = linked_prep(events, work, waits)
    return any(item.id in prep[e.id or 0] for e in events if e.start_utc and parse_utc(e.start_utc) > ctx.now_utc)


def gathered(ctx: Ctx) -> tuple[list[Item], dict[int, Item], dict[int, list[int]]]:
    """The events ahead, the work done or to do, and what each waits on."""
    now = format_utc(ctx.now_utc)
    until = format_utc(ctx.now_utc + AHEAD_DAYS * 1440)
    events = [  # not a hidden calendar's (planner/hidden.py)
        item_from_row(r)
        for r in rows(
            ctx.conn,
            "SELECT * FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status = 'todo' AND end_utc > ? "
            f"AND (start_utc < ? OR ({AN_EXAM})) ORDER BY start_utc, id",  # noqa: S608 (no value in it)
            [ctx.user_id, now, until],
        )
        if not ctx.hidden.calendar(r["id"])
    ]
    work = {
        r["id"]: item_from_row(r)
        for r in rows(
            ctx.conn,
            "SELECT * FROM items WHERE user_id = ? AND when_kind != 'fixed' AND status IN ('todo', 'done')",
            [ctx.user_id],
        )
    }
    waits: dict[int, list[int]] = {}
    for r in rows(ctx.conn, "SELECT item_id, depends_on_id FROM dependencies WHERE user_id = ?", [ctx.user_id]):
        waits.setdefault(r["item_id"], []).append(r["depends_on_id"])
    return events, work, waits


def is_exam(event: Item) -> bool:
    return event.event_kind == "exam" or event.preset == "Exam"


def linked_prep(events: list[Item], work: dict[int, Item], waits: dict[int, list[int]]) -> dict[int, list[int]]:
    """Each event's prep: the work it waits on (prep made `before` it), then exam prep for the same course or tag due
    within three days of an exam's start, given to the nearest such exam."""
    out: dict[int, list[int]] = {}
    taken: set[int] = set()
    for event in events:
        mine = [i for i in waits.get(event.id or 0, []) if i in work]
        out[event.id or 0] = mine
        taken.update(mine)
    for item_id, item in sorted(work.items()):
        if item_id in taken or item.preset != "Exam prep" or not item.due_utc:
            continue
        due = parse_utc(item.due_utc)
        near = [
            (abs(parse_utc(e.start_utc) - due), e.id or 0)
            for e in events
            if e.start_utc and (is_exam(e) or EXAM.search(e.title)) and same_course(e, item)
            and abs(parse_utc(e.start_utc) - due) <= NEAR_MIN
        ]  # fmt: skip
        if near:
            out[min(near)[1]].append(item_id)
    return out


def same_course(event: Item, item: Item) -> bool:
    """Whether prep is for this exam's course: by their numbers when both give one, whatever tag they share, else by a
    shared tag, else as the plan tells courses apart (core/guess.py). 23 Dec, the audit: by the department alone, MATH
    2940's prep was listed under MATH 1920's exam, and dropped with it."""
    numbered = course_code(event.title) is not None and course_code(item.title) is not None
    shared_tag = event.area_id is not None and event.area_id == item.area_id
    return (shared_tag and not numbered) or guess.same_course(event.title, item.title)


def exam_out(
    ctx: Ctx,
    exam: Item,
    prep: list[Item],
    done: Mapping[int, Done],
    left: dict[int, int],
    finish: dict[int, str],
    late: dict[int, float] | None = None,
    ends: dict[int, int] | None = None,
    cut: dict | None = None,
    no_room: Mapping[int, int] | None = None,
) -> ExamOut:
    """`no_room`: prep the plan has no room for all of before its due, and the minutes that don't fit."""
    late, no_room = late or {}, no_room or {}
    prep = sorted(prep, key=lambda p: (p.due_utc or "9999", p.id or 0))
    open_prep = [p for p in prep if p.status == "todo" and left.get(p.id or 0, 0) > 0]
    planned = [finish[p.id or 0] for p in open_prep if (p.id or 0) in finish]
    # nothing of it planned, and not for want of room (that doesn't fit: the plan says so, and it's late)
    nothing = [p for p in open_prep if (p.id or 0) not in finish and (p.id or 0) not in no_room]
    start = ctx.local(exam.start_utc) or ""
    last = max(planned) if planned and not nothing else None
    if not prep:
        status = "no_prep"
    elif not open_prep:
        status = "ready"
    elif nothing:
        status = "unplanned"
    else:
        # late as the plan says (audit, 8 Nov: a finish known only by its day sorted before the exam's time that day,
        # so prep that didn't fit read as on track while the status said it would be late); prep with no room for all
        # of it is late too, past the plan's days as well (8 Dec: there nothing is late yet, and the rest of it
        # finishing before the exam read as on track)
        status = (
            "late"
            if (last is not None and last > start) or len(planned) < len(open_prep)
            or any((p.id or 0) in late or (p.id or 0) in no_room for p in open_prep)
            else "on_track"
        )  # fmt: skip
    each = ctx.settings["exam_focus_each"] or {}
    # cut by your rule (planner/even_cut.py): its hours before and after, by prep, as the plan cut them
    hours = (cut or {}).get("hours", {}) if (cut or {}).get("share", 1) < 1 else {}
    cuts = [hours[str(p.id)] for p in open_prep if str(p.id) in hours]
    return ExamOut(
        item=item_out(ctx, exam),
        prep=[
            ExamPrepOut(item=item_out(ctx, p, done.get(p.id or 0, NOTHING)), planned_finish=finish.get(p.id or 0))
            for p in prep
        ],
        done_min=sum(done_minutes(p, done) for p in prep),
        remaining_min=sum(left.get(p.id or 0, 0) for p in open_prep),
        planned_finish=last,
        status=status,  # type: ignore[arg-type]
        focus_from=focus_from(ctx, exam),
        focus_days=each.get(str(exam.id), exam_focus_days(ctx.settings, exam.id, exam.title)),
        focus_own=str(exam.id) in each,
        rule_days=rule_days(ctx, exam.title),
        unfit_min=unfit_minutes(open_prep, late, ends or {}, no_room) if status == "late" else 0,
        unplanned_min=sum(left.get(p.id or 0, 0) for p in nothing),
        cut_share=round(sum(now for _, now in cuts) / sum(was for was, _ in cuts), 3) if cuts else None,  # this exam's
        cut_from_min=round(sum(was for was, _ in cuts) * 60),
        cut_to_min=round(sum(now for _, now in cuts) * 60),
    )


def done_minutes(prep: Item, done: Mapping[int, Done]) -> int:
    """Time put in: what was logged, and at least its length once it's ticked off."""
    logged = stand(prep, done.get(prep.id or 0, NOTHING)).done
    return max(logged, (prep.duration_units or 0) * UNIT_MIN) if prep.status == "done" else logged


def focus_from(ctx: Ctx, exam: Item) -> str | None:
    """When exam focus starts for this exam: its own days before it, else the rule's (19 Nov: each exam its own)."""
    days = exam_focus_days(ctx.settings, exam.id, exam.title)
    if days is None or not exam.start_utc:
        return None
    return ctx.local(format_utc(exam_focus_start(parse_utc(exam.start_utc), days, ctx.settings)))
