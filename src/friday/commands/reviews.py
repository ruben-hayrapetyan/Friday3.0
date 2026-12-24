"""Looking at a day or a week (DESIGN §8, §18.9, §20.4): review, brief, week_review."""

import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from friday.api.commands import Changed, DateInput, RangeInput, WeekNoteInput
from friday.api.types import Empty
from friday.api.views import (
    AreaWeek,
    BriefOut,
    DeadlineWeek,
    ItemOut,
    ReviewOut,
    Rock,
    TimeGroup,
    TimeItem,
    VacationDay,
    WeekItem,
    WeekOut,
)
from friday.commands.fields import item_out
from friday.commands.insights import NOT_WORK
from friday.commands.progress import day_blocks, day_bounds, day_gaps, reviewed_minutes
from friday.commands.queries import block_out, now, paces, plan
from friday.commands.registry import Ctx, command, query
from friday.commands.sleeping import missing, planned_min, recorded
from friday.commands.vacations import all_of, planned_minutes, vacation_day_of, vacation_things
from friday.core import vacations as breaks
from friday.core.dates import day_words
from friday.core.db import one, rows
from friday.core.guess import subject_of, subjects
from friday.core.rows import item_from_row
from friday.core.time import UNIT_MIN, event_day, event_on_day, format_utc, parse_utc, starts_local
from friday.planner.progress import minutes_by_item, remaining_minutes
from friday.planner.snapshot import day_overrides, pace_periods, with_steps
from friday.planner.store import area_names, current_plan, kv_get


@query("review")
def review(ctx: Ctx, inp: DateInput) -> ReviewOut:
    """A day's review sheet: its blocks, timer sessions and logged work, and items that look finished."""
    day = date.fromisoformat(inp.date) if inp.date else ctx.today
    lo, hi = day_bounds(ctx, day)
    found = day_blocks(ctx, day)
    blocks = [block_out(ctx, b["item_id"], b["start"], b["end"]) for b in found]
    answered = {out.key: reviewed_minutes(ctx, b) for out, b in zip(blocks, found, strict=True)}
    sessions = [
        {
            "item_id": r["item_id"],
            "source": r["source"],
            "start": ctx.local(r["start_utc"]),
            "end": ctx.local(r["end_utc"]),
            "minutes": r["minutes"],
            "block_key": r["block_key"],
        }
        for r in rows(
            ctx.conn,
            "SELECT * FROM progress WHERE user_id = ? AND start_utc >= ? AND start_utc < ?",
            [ctx.user_id, format_utc(lo), format_utc(hi)],
        )
    ]
    done = minutes_by_item(ctx.conn, ctx.user_id)
    finished = []
    for r in rows(
        ctx.conn,
        "SELECT * FROM items WHERE user_id = ? AND status = 'todo' AND when_kind != 'fixed' AND amount != 'open'",
        [ctx.user_id],
    ):
        it = item_from_row(r)
        if done.get(it.id or 0) and remaining_minutes(it, done[it.id or 0]) == 0:
            finished.append(item_out(ctx, it, done[it.id or 0]))
    reviewed = bool(
        rows(ctx.conn, "SELECT 1 FROM reviews WHERE user_id = ? AND date = ?", [ctx.user_id, day.isoformat()])
    )
    settled = {k: v for k, v in answered.items() if v is not None}
    return ReviewOut(
        date=day.isoformat(),
        reviewed=reviewed,
        blocks=blocks,
        sessions=sessions,
        finished=finished,
        settled=settled,
        sleep=missing(ctx, day),
        gaps=day_gaps(ctx, day),
    )


@query("brief")
def brief(ctx: Ctx, inp: Empty) -> BriefOut:
    """Today's big rocks, fixed items, alerts and pace, with a one-line summary, as data and plain text.

    On a break day the rocks are the day's list and there's no pace: a break plans no times and has no pace."""
    lo, hi = day_bounds(ctx, ctx.today)
    today = plan(ctx, RangeInput(start=ctx.local(format_utc(lo)), end=ctx.local(format_utc(hi))))
    # not one you said you're not going to, nor one a break pauses: crossed out on the Plan, with no alert (23 Dec, the
    # audit: the brief counted and listed them)
    fixed = [f for f in today.fixed if f.left_out not in ("skipped", "paused") and fixed_today(ctx, f)]
    vacation = breaks.on(ctx.today, all_of(ctx))
    if vacation is not None:
        return break_brief(ctx, vacation, fixed)
    # what's done, or dropped, is neither what matters today nor work still planned (23 Dec, the audit: opened at 11:30,
    # the brief listed the essay finished at 10)
    still = rows(ctx.conn, "SELECT id FROM items WHERE user_id = ? AND status = 'todo'", [ctx.user_id])
    todo = {r["id"] for r in still}
    planned: dict[int, int] = defaultdict(int)
    left: dict[int, int] = defaultdict(int)  # of it, from now on
    for b in today.blocks:
        if b.item_id not in todo or b.state in ("missed", "gone"):  # missed, it's planned again (24 Dec, the audit)
            continue
        start, end = parse_utc_local(ctx, b.start), parse_utc_local(ctx, b.end)
        if b.background:  # a task that runs by itself asks only its first quarter hour of you
            end = start + UNIT_MIN
        planned[b.item_id] += end - start
        left[b.item_id] += max(0, end - max(start, ctx.now_utc))
    saved = current_plan(ctx.conn, ctx.user_id)
    slack = json.loads(saved["report"]).get("slack_minutes", {}) if saved else {}
    soon = format_utc(ctx.now_utc + 48 * 60)
    # A step with no due of its own is due when its project is, as the planner has it; the project itself is its
    # steps, never a rock of its own ("CDJ Article", not today, beside its steps planned today: 13 Nov)
    candidates = rows(
        ctx.conn,
        "SELECT i.id FROM items i LEFT JOIN items p ON p.id = i.parent_id AND i.due_utc IS NULL "
        "WHERE i.user_id = ? AND i.status = 'todo' AND i.when_kind != 'fixed' "
        "AND COALESCE(p.firmness, i.firmness) = 'hard' AND COALESCE(i.due_utc, p.due_utc) <= ?",
        [ctx.user_id, soon],
    )
    routines = {
        r["id"] for r in rows(ctx.conn, "SELECT id FROM items WHERE user_id = ? AND preset = 'Routine'", [ctx.user_id])
    }
    # lunch isn't what matters most today
    ids = (set(planned) | {r["id"] for r in candidates}) - routines - with_steps(ctx.conn, ctx.user_id)
    rocks = [rock(ctx, item_id, planned.get(item_id, 0), soon) for item_id in ids]
    rocks = sorted(
        (r for r in rocks if r is not None),
        key=lambda r: (
            not (r.hard and (r.due or "") <= ctx.local(soon)),
            slack.get(str(r.item_id), 10**6),
            -r.planned_min,
        ),
    )[:5]
    # lunch isn't work planned either (30 Nov)
    work, ahead = (sum(m for i, m in found.items() if i not in routines) for found in (planned, left))
    head = f"{round(ahead / 60, 1):g} h of work {'planned' if ahead == work else 'left today'}"
    return told(ctx, rocks, fixed, head, pace_line(ctx), short_night(ctx))


def things_to_do(n: int) -> str:
    return f"{n} thing{'' if n == 1 else 's'} to do" if n else "Nothing to do"


def told(
    ctx: Ctx,
    rocks: list[Rock],
    fixed: list[ItemOut],
    head: str,
    pace: str | None,
    slept: str | None,
    vacation: VacationDay | None = None,
) -> BriefOut:
    """The brief from its parts, with its summary line (`head` first: the work planned, or a break day's things) and
    its plain text."""
    alerts = now(ctx, Empty()).alerts
    summary = " · ".join(
        [head, f"{len(fixed)} fixed"]
        + ([pace] if pace else [])
        + [f"{len(alerts)} alert{'' if len(alerts) == 1 else 's'}"] * bool(alerts)
    )
    lines = [summary] + [
        f"• {r.title} ({spoken(r.planned_min)} today{', due ' + r.due[5:16].replace('T', ' ') if r.due else ''})"
        for r in rocks
    ]
    return BriefOut(
        rocks=rocks,
        fixed=fixed,
        alerts=alerts,
        pace=pace,
        sleep=slept,
        summary=summary,
        text="\n".join(lines),
        vacation=vacation,
    )


def break_brief(ctx: Ctx, vacation: breaks.Vacation, fixed: list[ItemOut]) -> BriefOut:
    """A break day's brief: its rocks are the day's list, the same things in the same order (26 Nov, a tester's
    notes: four in the brief, three on the list), with no times and no pace; how many things, not hours."""
    things = vacation_things(ctx, ctx.today)
    planned = planned_minutes(ctx, ctx.today)
    soon = format_utc(ctx.now_utc + 48 * 60)
    rocks = [
        due_rock(ctx, t.item_id, planned.get(t.item_id, (0, 0))[0], soon).model_copy(update={"ticked": t.ticked})
        for t in things
    ]
    day = vacation_day_of(vacation, ctx.today).model_copy(
        update={"things": len(things), "ticked": sum(t.ticked for t in things)}
    )
    # things, never minutes (30 Nov, a tester: "8.2 h planned" when a few hours were; 18 Nov: "users focus on task
    # completion, not the minutes Friday says")
    return told(ctx, rocks, fixed, things_to_do(len(rocks)), None, short_night(ctx, easy=False), day)


def fixed_today(ctx: Ctx, f: ItemOut) -> bool:
    """Whether one of the plan's fixed items in today's hours is today's: an all-day event only on its own dates
    (core/time.py `event_on_day`)."""
    if not f.start:
        return True
    start = parse_utc(ctx.utc(f.start))
    return event_on_day(start, parse_utc(ctx.utc(f.end)) if f.end else None, ctx.today, ctx.tz, ctx.day_start)


def short_night(ctx: Ctx, easy: bool = True) -> str | None:
    """Last night, when you tracked it and it fell an hour or more short of the sleep you plan for; with `easy`, the
    Easy day to answer it with (not on a break: a break has no pace)."""
    if not ctx.settings["sleep_tracking"].on or ctx.settings["sleep"] is None:
        return None
    evening = ctx.today - timedelta(days=1)
    night = recorded(ctx, 2).get(evening)
    if night is None or night.slept_min is None:
        return None
    short = planned_min(ctx, day_overrides(ctx.conn, ctx.user_id), evening) - night.slept_min
    if short < 60:
        return None
    said = f"You slept {spoken(night.slept_min)} last night, {spoken(short)} less than you plan for."
    return f"{said} An Easy day?" if easy else said


def spoken(minutes: int) -> str:
    """7h45, 2h, 30m."""
    hours, rest = divmod(minutes, 60)
    return f"{hours}h{rest:02d}" if hours and rest else f"{hours}h" if hours else f"{rest}m"


def parse_utc_local(ctx: Ctx, local: str) -> int:
    return parse_utc(ctx.utc(local))


def rock(ctx: Ctx, item_id: int, planned_min: int, soon: str) -> Rock | None:
    found = one(ctx.conn, "SELECT when_kind FROM items WHERE id = ?", [item_id])
    if found is None or found["when_kind"] == "fixed":
        return None
    out = due_rock(ctx, item_id, planned_min, soon)
    return out if planned_min or out.hard else None


def due_rock(ctx: Ctx, item_id: int, planned_min: int, soon: str) -> Rock:
    """An item as a rock, with its due: a step with none of its own is due when its project is."""
    found = one(ctx.conn, "SELECT * FROM items WHERE id = ?", [item_id]) or {}
    due, firmness = found.get("due_utc"), found.get("firmness")
    parent = found.get("parent_id")
    if due is None and parent is not None and (project := one(ctx.conn, "SELECT * FROM items WHERE id = ?", [parent])):
        due, firmness = project["due_utc"], project["firmness"]
    hard = firmness == "hard" and due is not None and due <= soon
    return Rock(item_id=item_id, title=found.get("title", ""), planned_min=planned_min, due=ctx.local(due), hard=hard)


def pace_line(ctx: Ctx) -> str | None:
    """The pace when it isn't the default, or that a period ended yesterday. Never on a break day: see `brief`."""
    now_pace = paces(ctx, Empty())
    if now_pace.now_label != now_pace.default:
        back = f" until {back_on(date.fromisoformat(now_pace.period_end), ctx.today)}" if now_pace.period_end else ""
        return f"{now_pace.now_label} pace{back}"
    yesterday = ctx.today - timedelta(days=1)
    if any(p.end_date == yesterday for p in pace_periods(ctx.conn, ctx.user_id)):
        return f"Back to {now_pace.default} today"
    return None


def back_on(last: date, today: date) -> str:
    """The day a pace period gives way, in words: the day after its last (16 Nov: "Easy today" read "until 2026-11-16",
    today, where it lasts until tomorrow)."""
    back = last + timedelta(days=1)
    if back == today + timedelta(days=1):
        return "tomorrow"
    return f"{back:%A}" if (back - today).days < 7 else day_words(back)


@query("week_review")
def week_review(ctx: Ctx, inp: DateInput) -> WeekOut:
    """The week holding a date (this week when left out): planned against actual by area, deadlines hit and moves
    made."""
    day = date.fromisoformat(inp.date) if inp.date else ctx.today
    first = day - timedelta(days=(day.weekday() - ctx.settings["time"].grid_spec().week_start) % 7)
    days = [first + timedelta(days=n) for n in range(7)]
    lo, hi = day_bounds(ctx, first)[0], day_bounds(ctx, days[-1])[1]
    areas = area_names(ctx.conn, ctx.user_id)
    every = rows(
        ctx.conn, "SELECT id, area_id, title, preset, when_kind, status FROM items WHERE user_id = ?", [ctx.user_id]
    )
    area_of = {r["id"]: areas.get(r["area_id"], "No area") for r in every}
    item_planned: dict[int, float] = defaultdict(float)
    intended: set[int] = set()
    for d in days:
        if d > ctx.today:
            break
        for b in morning_blocks(ctx, d):
            item_planned[b["item_id"]] += (parse_utc(b["end_utc"]) - parse_utc(b["start_utc"])) / 60
            intended.add(b["item_id"])
    item_actual: dict[int, float] = defaultdict(float)
    for r in rows(
        ctx.conn,
        "SELECT item_id, minutes FROM progress WHERE user_id = ? AND start_utc >= ? AND start_utc < ?",
        [ctx.user_id, format_utc(lo), format_utc(hi)],
    ):
        item_actual[r["item_id"]] += r["minutes"] / 60
    planned: dict[str, float] = defaultdict(float)
    actual: dict[str, float] = defaultdict(float)
    for item_id, h in item_planned.items():
        planned[area_of.get(item_id, "No area")] += h
    for item_id, h in item_actual.items():
        actual[area_of.get(item_id, "No area")] += h
    fixed: dict[str, float] = defaultdict(float)
    for r in events_from(ctx, "status != 'dropped'", days):
        fixed[r["event_kind"] or "other"] += (parse_utc(r["end_utc"]) - parse_utc(r["start_utc"])) / 60
    following = [d + timedelta(days=7) for d in days]
    notes = kv_get(ctx.conn, "week_notes", {}, ctx.user_id) or {}
    return WeekOut(
        start=first.isoformat(),
        end=days[-1].isoformat(),
        areas=[
            AreaWeek(area=a, planned_h=round(planned[a], 1), actual_h=round(actual[a], 1))
            for a in sorted(set(planned) | set(actual))
        ],
        groups=time_groups(every, areas, item_planned, item_actual),
        fixed_h={k: round(v, 1) for k, v in fixed.items()},
        deadlines=deadlines(ctx, lo, hi),
        moves=count(ctx, "command_log", "actor = 'you' AND command IN ('pin', 'unpin', 'shove')", "at_utc", lo, hi),
        finished=week_items(ctx, work_in(ctx, "status = 'done'", "completed_utc", days)),
        carried=carried(ctx, intended),
        coming=week_items(
            ctx, work_in(ctx, "status = 'todo'", "due_utc", following) + events_from(ctx, "status = 'todo'", following)
        ),
        note=notes.get(first.isoformat(), {}),
        last_note=notes.get((first - timedelta(days=7)).isoformat(), {}),
    )


# Kinds that are their own row, whatever their titles say: they aren't for a course.
KIND_ROWS = {"Routine": "Meals & routines", "Errand": "Errands", "Habit": "Habits", "Side project": "Side projects"}


def time_groups(
    every: list[dict[str, Any]], areas: dict[int, str], planned: dict[int, float], actual: dict[int, float]
) -> list[TimeGroup]:
    """The week's planned and recorded hours, a row each: by tag when it has one, else the course its title names
    ("Chem 2090 Problem Set 9", "CS read Sorting"), else its kind (meals, errands), else "Everything else". The
    biggest to-dos in each, so a row says what the hours were (31 Oct: "it doesn't provide any info", of a lone "No
    tag" row holding nearly the whole week)."""
    to_dos = (r for r in every if r["when_kind"] != "fixed" and r["status"] != "dropped")
    known = subjects(r["title"] for r in to_dos if r["preset"] not in KIND_ROWS)
    by_id = {r["id"]: r for r in every}
    rows_: dict[tuple[str, str], dict[str, Any]] = {}
    for item_id in set(planned) | set(actual):
        r = by_id.get(item_id)
        if r is None:
            continue
        area = areas.get(r["area_id"]) if r["area_id"] is not None else None
        subject = subject_of(r["title"], known)
        key = (
            ("tag", area)
            if area
            else ("kind", KIND_ROWS[r["preset"]])
            if r["preset"] in KIND_ROWS
            else ("subject", subject)
            if subject
            else ("other", "Everything else")
        )
        row = rows_.setdefault(key, {"planned": 0.0, "actual": 0.0, "items": {}, "presets": Counter(), "area": area})
        row["planned"] += planned.get(item_id, 0.0)
        row["actual"] += actual.get(item_id, 0.0)
        row["presets"][r["preset"]] += 1
        # the same title once, its hours together: "Dinner ×5", not five dinners
        same = row["items"].setdefault(r["title"], {"item_id": item_id, "planned": 0.0, "actual": 0.0, "count": 0})
        same["item_id"] = min(same["item_id"], item_id)
        same["planned"] += planned.get(item_id, 0.0)
        same["actual"] += actual.get(item_id, 0.0)
        same["count"] += 1
    out = [
        TimeGroup(
            name=name,
            by=by,  # type: ignore[arg-type]
            area=row["area"],
            preset=row["presets"].most_common(1)[0][0],
            planned_h=round(row["planned"], 1),
            actual_h=round(row["actual"], 1),
            items=sorted(
                (
                    TimeItem(
                        item_id=i["item_id"],
                        title=title,
                        planned_h=round(i["planned"], 1),
                        actual_h=round(i["actual"], 1),
                        count=i["count"],
                    )
                    for title, i in row["items"].items()
                ),
                key=lambda i: (-max(i.planned_h, i.actual_h), i.title),
            ),
        )
        for (by, name), row in rows_.items()
    ]
    # the most time first; everything else last, whatever its size
    return sorted(out, key=lambda g: (g.by == "other", -max(g.planned_h, g.actual_h), g.name))


def work_in(ctx: Ctx, condition: str, at: str, days: list[date]) -> list[dict[str, Any]]:
    """Work with its `at` in those days: not meals and habits, as Trends (23 Dec, the audit: a week's "Coming up" was
    fourteen lunches and dinners, and a lunch ticked off was a thing finished here and not there)."""
    lo, hi = day_bounds(ctx, days[0])[0], day_bounds(ctx, days[-1])[1]
    return rows(
        ctx.conn,
        f"SELECT *, {at} AS at FROM items WHERE user_id = ? AND {condition} AND when_kind != 'fixed' "
        f"AND coalesce(preset, '') NOT IN {NOT_WORK} AND {at} >= ? AND {at} < ?",
        [ctx.user_id, format_utc(lo), format_utc(hi)],
    )


def events_from(ctx: Ctx, condition: str, days: list[date]) -> list[dict[str, Any]]:
    """The events that begin on those days, an all-day one by its date (23 Dec, the audit: a day runs from 4am, so
    Monday's, from midnight, was in the week before). Not a hidden calendar's (planner/hidden.py)."""
    lo, hi = day_bounds(ctx, days[0])[0] - 1440, day_bounds(ctx, days[-1])[1] + 1440
    found = rows(
        ctx.conn,
        f"SELECT *, start_utc AS at FROM items WHERE user_id = ? AND {condition} AND when_kind = 'fixed' "
        "AND start_utc >= ? AND start_utc < ?",
        [ctx.user_id, format_utc(lo), format_utc(hi)],
    )

    def begins(r: dict[str, Any]) -> date:
        end = parse_utc(r["end_utc"]) if r["end_utc"] else None
        return event_day(parse_utc(r["start_utc"]), end, ctx.tz, ctx.day_start)

    return [r for r in found if begins(r) in days and not ctx.hidden.calendar(r["id"])]


def week_items(ctx: Ctx, found: list[dict[str, Any]]) -> list[WeekItem]:
    """Those items for the week's lists, soonest first."""
    areas = area_names(ctx.conn, ctx.user_id)

    def when(r: dict[str, Any]) -> str:
        if r["when_kind"] == "fixed" and r["end_utc"]:
            return starts_local(parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), ctx.tz)
        return ctx.local(r["at"]) or ""

    return [
        WeekItem(
            item_id=r["id"],
            title=r["title"],
            area=areas.get(r["area_id"]),
            when=when(r),
            note="fixed" if r["when_kind"] == "fixed" else ("due" if r["due_utc"] else ""),
        )
        for r in sorted(found, key=lambda r: r["at"])
    ]


def carried(ctx: Ctx, intended: set[int]) -> list[WeekItem]:
    """Work this week's plans held that is still open, with what's left (not tonight's dinner: `work_in`)."""
    areas = area_names(ctx.conn, ctx.user_id)
    done = minutes_by_item(ctx.conn, ctx.user_id)
    out = []
    for item_id in sorted(intended):
        found = one(
            ctx.conn,
            "SELECT * FROM items WHERE user_id = ? AND id = ? AND status = 'todo' "
            f"AND coalesce(preset, '') NOT IN {NOT_WORK}",
            [ctx.user_id, item_id],
        )
        if found is None or found["when_kind"] == "fixed":
            continue
        item = item_from_row(found)
        left = remaining_minutes(item, done.get(item_id, 0))
        due = ctx.local(found["due_utc"])
        note = f"{round((left or 0) / 60, 1)} h left"
        out.append(
            WeekItem(item_id=item_id, title=found["title"], area=areas.get(found["area_id"]), when=due or "", note=note)
        )
    return out


@command("week_note")
def week_note(ctx: Ctx, inp: WeekNoteInput) -> Changed:
    """How the week felt and anything to remember, kept with the week."""
    notes = kv_get(ctx.conn, "week_notes", {}, ctx.user_id) or {}
    entry = notes.get(inp.week, {})
    for key, value in (("feel", inp.feel), ("notes", inp.notes)):
        if value is not None:
            entry[key] = value
    notes[inp.week] = entry
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "week_notes"}, {"value": json.dumps(notes)})
    return Changed(message="Saved")


def count(ctx: Ctx, table: str, condition: str, at: str, lo: int, hi: int) -> int:
    """Rows of `table` meeting `condition` with `at` in [lo, hi)."""
    sql = f"SELECT count(*) AS n FROM {table} WHERE user_id = ? AND {condition} AND {at} >= ? AND {at} < ?"
    found = one(ctx.conn, sql, [ctx.user_id, format_utc(lo), format_utc(hi)])
    return found["n"] if found else 0


def morning_blocks(ctx: Ctx, day: date) -> list[dict[str, Any]]:
    """That day's blocks in the plan in effect when the day began: what the morning intended."""
    lo, hi = day_bounds(ctx, day)
    found = one(
        ctx.conn,
        "SELECT id FROM plans WHERE user_id = ? AND created_utc <= ? ORDER BY id DESC LIMIT 1",
        [ctx.user_id, format_utc(lo)],
    )
    found = found or one(
        ctx.conn,
        "SELECT id FROM plans WHERE user_id = ? AND created_utc >= ? ORDER BY id LIMIT 1",
        [ctx.user_id, format_utc(lo)],
    )
    if found is None:
        return []
    return rows(
        ctx.conn,
        "SELECT * FROM blocks WHERE plan_id = ? AND start_utc >= ? AND start_utc < ?",
        [found["id"], format_utc(lo), format_utc(hi)],
    )


def deadlines(ctx: Ctx, lo: int, hi: int) -> list[DeadlineWeek]:
    out = []
    for r in rows(
        ctx.conn,
        "SELECT * FROM items WHERE user_id = ? AND firmness = 'hard' AND when_kind != 'fixed' "
        "AND status IN ('todo', 'done') AND due_utc >= ? AND due_utc < ? ORDER BY due_utc",
        [ctx.user_id, format_utc(lo), format_utc(hi)],
    ):
        if r["status"] == "done":
            outcome = "on_time" if r["completed_utc"] <= r["due_utc"] else "late"
        else:
            outcome = "late" if parse_utc(r["due_utc"]) < ctx.now_utc else "open"
        out.append(DeadlineWeek(item_id=r["id"], title=r["title"], due=ctx.local(r["due_utc"]) or "", outcome=outcome))
    return out
