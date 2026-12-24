"""Projects and the months ahead (DESIGN §6.4, §13.3): projects, load, template_apply, template_save."""

import json
import math
from collections import defaultdict
from collections.abc import Collection
from datetime import date, timedelta
from typing import Any

from friday.api.commands import (
    AddInput,
    Changed,
    ItemResult,
    LoadInput,
    ReorderInput,
    StepAnyTimeInput,
    StepWaitsInput,
    TemplateApplyInput,
    TemplateSaveInput,
)
from friday.api.types import Empty, ItemOut
from friday.api.views import ProjectOut, WeekLoad
from friday.commands.calendar import dues
from friday.commands.fields import item_out, kind_to_make, require_item, waiting_on
from friday.commands.items import add, add_dependency
from friday.commands.project_steps import REST
from friday.commands.registry import Ctx, command, query
from friday.commands.settings import write_setting
from friday.commands.timer import all_running
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.core.rows import item_from_row
from friday.core.steps import KEY as STEP_WAITS
from friday.core.steps import listed, waits_of
from friday.core.steps import read as read_waits
from friday.core.time import UNIT_MIN, format_utc, parse_utc, planning_date
from friday.planner.prep import PREP
from friday.planner.progress import minutes_by_item, remaining_minutes
from friday.planner.store import current_plan, kv_get


def saved_plan(ctx: Ctx) -> tuple[int | None, dict[str, Any]]:
    saved = current_plan(ctx.conn, ctx.user_id)
    return (saved["id"], json.loads(saved["report"])) if saved else (None, {})


def finishes(ctx: Ctx, remaining: dict[int, int]) -> dict[int, str]:
    """Each item's last planned work: its last block when the plan holds all it means to do of it, else the
    allocator's last day for it, as a date (the allocator plans whole days). All it means to do: what's left, less what
    your rule cut (exam prep cut evenly, planner/even_cut.py), less what has no room before its due (work it never
    plans after its due). Measured against all that's left, a cut prep was never wholly planned and fell to the
    allocator's day, which work with no room has none of, and which could be after the exam: an exam with most of its
    prep planned said "35h 4m of prep isn't planned yet" (8 Dec, a tester's notes: "If this isn't planned, idk what
    is"), and another that its prep ran past it. Due past the plan's days, its blocks are only those days' share, so
    the allocator's last day it is, which is never after its due (allocator.wall_of).

    What runs by itself (laundry) is planned by its first quarter hour, the only one that's yours, and ends when its
    run does (24 Dec, the audit: that quarter hour looked like part of it planned, and its project's planned finish was
    the last day of the week); begun, it's in no plan, and ends as long after that, whether its timer goes on or not."""
    plan_id, report = saved_plan(ctx)
    hours = (report.get("even_cut") or {}).get("hours") or {}
    cut = {int(k): round(now * 60) for k, (_, now) in hours.items()}
    short = {int(k): round(h * 60) for k, h in (report.get("no_room_hours") or {}).items()}
    # a plan saved before it said how much has no room: its blocks are all it has room for
    before = set(report.get("no_room") or []) if "no_room_hours" not in report else set()
    alone = runs_by_itself(ctx)
    out: dict[int, str] = {}
    for item_id, began in begun(ctx, alone).items():
        out[item_id] = ctx.local(format_utc(max(ctx.now_utc, began + alone[item_id]))) or ""
    for r in rows(
        ctx.conn,
        "SELECT item_id, max(start_utc) AS begins, max(end_utc) AS last, "
        "sum((julianday(end_utc) - julianday(start_utc)) * 1440) AS minutes "
        "FROM blocks WHERE plan_id = ? GROUP BY item_id",
        [plan_id],
    ):
        if r["item_id"] in alone:
            out.setdefault(r["item_id"], ctx.local(format_utc(parse_utc(r["begins"]) + alone[r["item_id"]])) or "")
            continue
        left = remaining.get(r["item_id"], 0)
        meant = min(left, cut.get(r["item_id"], left)) - short.get(r["item_id"], 0)
        if round(r["minutes"]) >= meant or r["item_id"] in before:
            out[r["item_id"]] = ctx.local(r["last"]) or ""
    if "allocation_start" in report:
        first = date.fromisoformat(report["allocation_start"])
        for item_id, day in report.get("allocation_finish", {}).items():
            out.setdefault(int(item_id), (first + timedelta(days=day)).isoformat())
    return out


def begun(ctx: Ctx, items: Collection[int]) -> dict[int, int]:
    """When each of these was first timed, if it was: the time recorded, and the timer running."""
    marks = ",".join("?" * len(items))
    timed = rows(ctx.conn, f"SELECT item_id, start_utc FROM progress WHERE item_id IN ({marks})", list(items))  # noqa: S608 (only ?s)
    out: dict[int, int] = {}
    for r in [*timed, *all_running(ctx)]:
        if r["item_id"] in items and r["start_utc"]:
            at = parse_utc(r["start_utc"])
            out[r["item_id"]] = min(at, out.get(r["item_id"], at))
    return out


def runs_by_itself(ctx: Ctx) -> dict[int, int]:
    """What runs by itself and isn't done, with how long it runs, in minutes."""
    found = rows(
        ctx.conn,
        "SELECT id, duration_units FROM items WHERE user_id = ? AND background = 1 AND status = 'todo' "
        "AND duration_units > 0",
        [ctx.user_id],
    )
    return {r["id"]: r["duration_units"] * UNIT_MIN for r in found}


@query("projects")
def projects(ctx: Ctx, inp: Empty) -> list[ProjectOut]:
    """Open projects with their descendants, rolled-up progress, planned finish and whether they're on track."""
    found = rows(ctx.conn, "SELECT * FROM items WHERE user_id = ? AND status IN ('todo', 'done')", [ctx.user_id])
    items = {r["id"]: item_from_row(r) for r in found}
    children: dict[int, list[int]] = defaultdict(list)
    for item in items.values():
        if item.parent_id is not None:
            children[item.parent_id].append(item.id or 0)
    # Steps in the order you gave them (`reorder`), the rest after them as they were made.
    order = kv_get(ctx.conn, "project_order", {}, ctx.user_id) or {}
    for parent, kids in children.items():
        kids[:] = listed(kids, order.get(str(parent), []))
    chosen, alone = read_waits(kv_get(ctx.conn, STEP_WAITS, {}, ctx.user_id)), any_time_steps(ctx)
    done = minutes_by_item(ctx.conn, ctx.user_id)
    left = {i: remaining_minutes(it, done.get(i, 0)) or 0 for i, it in items.items() if it.when != "fixed"}
    finish = finishes(ctx, left)
    waiting = waiting_on(ctx)
    behind = {step: root for root, found in waiting_behind(ctx).items() for step, _ in found}
    notes = step_notes(ctx, behind)
    out = []
    for item in items.values():
        is_project = children.get(item.id or 0) or item.preset == "Project"
        if not is_project or item.status != "todo" or (item.parent_id in items and item.preset != "Project"):
            continue
        # each step with what it waits on, as the items query has it (12 Nov: a step's "Waits on" never showed)
        tree = [
            item_out(ctx, items[i], done.get(i, 0)).model_copy(update={"waiting_on": waiting.get(i, [])})
            for i in descendants(children, item.id or 0)
        ]
        made = project_out(ctx, item_out(ctx, item, done.get(item.id or 0, 0)), tree, finish, no_room(ctx))
        mine = {str(c.id) for c in tree}
        out.append(
            made.model_copy(
                update={
                    # what each step waits for, as the plan has it (core/steps.py): among its siblings, as listed
                    "waits": {
                        str(step): before
                        for parent in {item.id or 0, *(c.id for c in tree)}
                        for step, before in waits_of(children.get(parent, []), chosen, alone).items()
                    },
                    "waits_for": {str(c.id): behind[c.id] for c in tree if c.id in behind},
                    "step_note": {k: v for k, v in notes.items() if k in mine},
                }
            )
        )
    return sorted(out, key=lambda p: (p.item.due or "9999", p.item.id))


def descendants(children: dict[int, list[int]], root: int) -> list[int]:
    out, stack = [], list(reversed(children.get(root, [])))
    while stack:
        at = stack.pop()
        out.append(at)
        stack.extend(reversed(children.get(at, [])))
    return out


def project_out(
    ctx: Ctx, project: ItemOut, tree: list[ItemOut], finish: dict[int, str], short: set[int] | None = None
) -> ProjectOut:
    """`short`: work with no room for all of it before its due, which the plan never puts after it (no_room): planned
    as far as it goes, so it isn't "Not planned yet", and behind (8 Dec)."""
    parents = {c.parent_id for c in tree}
    leaves = [c for c in tree if c.id not in parents] or [project]
    now = ctx.local(ctx.now_text) or ""
    # Yours to finish: a step not ticked off is open though its time is used up (23 Dec, the audit: timed past its
    # estimate, it left its project "Done" beside "1 of 2 steps done"). An event is, until it's over.
    todo = [c for c in leaves if c.status == "todo" and not (c.when == "fixed" and (c.end or "") <= now)]
    open_leaves = [c for c in todo if (c.remaining_min or 0) > 0]
    # one that runs by itself and was begun goes on without you, in no plan: not waiting for a place (24 Dec, the audit:
    # laundry started left its project "Not planned yet", "Some steps don't fit before the due", until it was done)
    placed = [c for c in open_leaves if c.id in finish or not (c.background and c.done_min > 0)]
    planned = [finish[c.id] for c in placed if c.id in finish]
    late = any(
        c.id in finish and (c.due or project.due) and finish[c.id] > (c.due or project.due or "") for c in open_leaves
    ) or any(c.id in (short or set()) for c in open_leaves)
    used_up = [c for c in todo if c not in open_leaves and c.when != "fixed"]  # late once its due has gone by
    late = late or any((c.due or project.due or now) < now for c in used_up)
    if not todo:
        status = "done"
    elif any(c.id not in finish and c.id not in (short or set()) for c in placed):
        status = "unplanned"  # nothing of it planned, and not for want of room
    else:
        status = "late" if late else "on_track"
    return ProjectOut(
        item=project,
        children=tree,
        # a step ticked off counts its whole length however quickly it went, as an exam's prep does (20 Nov, a user's
        # notes: "if you complete one of the due dates, the progress bar should fill until the diamond regardless of
        # how long it took ... finished in 10 mins compared to a projected 30")
        done_min=sum(max(c.done_min, c.duration_min or 0) if c.status == "done" else c.done_min for c in leaves),
        remaining_min=sum(c.remaining_min or 0 for c in open_leaves),
        planned_finish=max(planned) if planned and len(planned) == len(placed) else None,
        status=status,  # type: ignore[arg-type]
        step_finish={str(c.id): finish[c.id] for c in open_leaves if c.id in finish and c.id != project.id},
        any_time=sorted(c.id for c in tree if c.id in any_time_steps(ctx)),
    )


def waiting_behind(ctx: Ctx) -> dict[int, list[tuple[int, str]]]:
    """What waits behind work with no room before its due, by that work: (id, title), in their project's order. As the
    plan has it (planner/graph.py, saved in its report), never worked out again here: worked out here, the project page
    said "No room" of a step the planner had planned around, and planned the next one (23 Nov, a user's notes)."""
    _, report = saved_plan(ctx)
    waiting = {int(k): int(v) for k, v in (report.get("waiting") or {}).items()}
    if not waiting:
        return {}
    found = rows(ctx.conn, "SELECT id, title, parent_id FROM items WHERE user_id = ?", [ctx.user_id])
    titles = {r["id"]: r for r in found}
    order = kv_get(ctx.conn, "project_order", {}, ctx.user_id) or {}

    def place(step: int) -> tuple[int, int]:
        given = order.get(str((titles.get(step) or {"parent_id": None})["parent_id"]), [])
        return (given.index(step) if step in given else len(given), step)

    out: dict[int, list[tuple[int, str]]] = {}
    for step in sorted(waiting, key=place):
        if step in titles:
            out.setdefault(waiting[step], []).append((step, titles[step]["title"]))
    return out


# Why work the plan has no room for has none, said of it and of what waits behind it: its due, or the last day a rule of
# yours gives it once late, over or still ahead (planner/graph.py; 23 Dec, the audit: nothing was said of those).
NO_ROOM = {
    "due": ("No room before its due", "has no room before its due"),
    "past": ("Its last day under your rule has passed", "is past its last day under your rule"),
    "ahead": ("No room before the last day your rule gives it", "has no room before the last day your rule gives it"),
    # an exam's prep past its own due, open until the exam starts (24 Dec: planner/prep.py)
    "exam": ("No room before its exam", "has no room before its exam"),
}


def step_notes(ctx: Ctx, behind: dict[int, int]) -> dict[str, str]:
    """Why work has no time, in the plan's words: no room before its due, waiting behind such work (named, wherever it
    is), or in a loop of waits. The page shows these and nothing it works out itself (23 Nov: it said "No room" of any
    step without time, so of steps the planner had planned around)."""
    _, report = saved_plan(ctx)
    loops = {i: loop for loop in report.get("wait_loops") or [] for i in loop}
    wanted = set(behind) | set(behind.values()) | no_room(ctx) | set(loops)
    if not wanted:
        return {}
    marks = ",".join("?" * len(wanted))
    asked = f"SELECT id, title, preset, due_utc FROM items WHERE id IN ({marks})"  # noqa: S608 (only ?s)
    found = rows(ctx.conn, asked, list(wanted))
    titles = {r["id"]: r["title"] for r in found}
    last_day = {r["id"]: "exam" for r in found if r["preset"] in PREP and (r["due_utc"] or "9") <= ctx.now_text}
    last_day |= {int(k): str(v) for k, v in (report.get("last_day") or {}).items()}  # its rule's (late_cutoff.py)
    out = {str(i): NO_ROOM[last_day.get(i, "due")][0] for i in no_room(ctx)}
    for i, loop in loops.items():
        others = [f"“{titles.get(j, 'another step')}”" for j in loop if j != i]
        out[str(i)] = f"Waits for {' and '.join(others)}, which waits for it in turn: remove one of the waits"
    reasons = waiting_why(ctx)
    for step, root in behind.items():
        why = "which waits for it in turn" if root in loops else f"which {NO_ROOM[last_day.get(root, 'due')][1]}"
        if reasons.get(step) == "short_term":
            # not a step of it: your setting holds long-term work back (4 Dec, the user: "why do they have anything to
            # do with a project")
            out[str(step)] = (
                "Long-term work waits for this week's short-term work (Short term before long term, in Settings → "
                f"Tags/Kinds): “{titles.get(root, 'some of it')}” {NO_ROOM[last_day.get(root, 'due')][1]}"
            )
            continue
        out[str(step)] = f"Waits for “{titles.get(root, 'another step')}”, {why}"
    return out


def waiting_why(ctx: Ctx) -> dict[int, str]:
    """Why each held item waits, as the plan saved it: "short_term", "step", "part", "spacing" or "yours"."""
    _, report = saved_plan(ctx)
    return {int(k): str(v) for k, v in (report.get("waiting_why") or {}).items()}


def no_room(ctx: Ctx) -> set[int]:
    """Work the plan has no room for before its due, and never plans after it: as the plan says (23 Nov)."""
    return set(saved_plan(ctx)[1].get("no_room") or [])


def any_time_steps(ctx: Ctx) -> set[int]:
    """Steps that don't wait for the one above: yours ("Any time"), and every "More on" step."""
    rest = kv_get(ctx.conn, "project_rest", {}, ctx.user_id) or {}
    return set(kv_get(ctx.conn, "steps_any_time", [], ctx.user_id) or []) | {v for v in rest.values() if v}


@command("step_any_time", affects_plan=True)
def step_any_time(ctx: Ctx, inp: StepAnyTimeInput) -> Changed:
    """A project's step done any time, alongside the others, or after the step above it as steps are (17 Nov, your
    choice: a project's order is its chain, "↓ then" between steps, a step made "any time" leaves it)."""
    step = require_item(ctx, inp.id)
    if step.parent_id is None:
        raise FieldError("id", "only a project's step waits for the one above it")
    mine = set(kv_get(ctx.conn, "steps_any_time", [], ctx.user_id) or [])
    mine = mine | {inp.id} if inp.any_time else mine - {inp.id}
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "steps_any_time"}, {"value": json.dumps(sorted(mine))})
    forget_picks(ctx, inp.id)  # the switch says it all: what you'd picked goes
    return Changed(message="Any time" if inp.any_time else "After the step above")


def forget_picks(ctx: Ctx, step: int) -> None:
    chosen = read_waits(kv_get(ctx.conn, STEP_WAITS, {}, ctx.user_id))
    if chosen.pop(step, None) is not None:
        ctx.db.upsert(
            "kv",
            {"user_id": ctx.user_id, "key": STEP_WAITS},
            {"value": json.dumps({str(k): v for k, v in chosen.items()})},
        )


@command("step_waits", affects_plan=True)
def step_waits(ctx: Ctx, inp: StepWaitsInput) -> Changed:
    """What a project's step waits for: any of the steps above it, or none (28 Nov: one step waiting on several,
    several on one; your choice: "any steps above it", so the list always reads top to bottom). Picking just the step
    above is the chain as it was, so it's kept as no pick at all."""
    step = require_item(ctx, inp.id)
    if step.parent_id is None:
        raise FieldError("id", "only a project's step waits for steps above it")
    found = rows(
        ctx.conn,
        "SELECT id, title FROM items WHERE user_id = ? AND parent_id = ? AND status != 'dropped'",
        [ctx.user_id, step.parent_id],
    )
    titles = {r["id"]: r["title"] for r in found}
    given = (kv_get(ctx.conn, "project_order", {}, ctx.user_id) or {}).get(str(step.parent_id), [])
    order = listed(titles, given)
    above = order[: order.index(inp.id)] if inp.id in order else []
    for other in inp.after:
        if other == inp.id:
            raise FieldError("after", f"“{step.title}” can't wait for itself")
        if other not in titles:
            raise FieldError("after", f"T{other} isn't a step of “{step.title}”'s project")
        if other not in above:
            raise FieldError(
                "after",
                f"“{titles[other]}” is below “{step.title}”: a step waits only for steps above it; move it up first",
            )
    picked = [s for s in above if s in set(inp.after)]
    chosen = read_waits(kv_get(ctx.conn, STEP_WAITS, {}, ctx.user_id))
    alone = set(kv_get(ctx.conn, "steps_any_time", [], ctx.user_id) or [])
    if above and picked == [above[-1]]:
        chosen.pop(inp.id, None)  # the chain as it was
        if inp.id in alone:
            ctx.db.upsert(
                "kv", {"user_id": ctx.user_id, "key": "steps_any_time"}, {"value": json.dumps(sorted(alone - {inp.id}))}
            )
    else:
        chosen[inp.id] = picked
    ctx.db.upsert(
        "kv", {"user_id": ctx.user_id, "key": STEP_WAITS}, {"value": json.dumps({str(k): v for k, v in chosen.items()})}
    )
    if not picked:
        return Changed(message=f"{step.title} doesn't wait")
    return Changed(message=f"{step.title}: after {' and '.join(titles[s] for s in picked)}")


@query("load")
def load(ctx: Ctx, inp: LoadInput) -> list[WeekLoad]:
    """Planned hours against room, week by week: the plan inside the horizon, the allocator's forecast past it."""
    plan_id, report = saved_plan(ctx)
    if "allocation_start" not in report:
        raise FieldError("plan", "there's no plan yet; run `replan`")
    first = date.fromisoformat(report["allocation_start"])
    forecast, capacity = report["allocation_hours"], report["allocation_capacity_hours"]
    # The blocks from when the plan was made, as the room is (15 Nov: a client's week read 1 h over with nothing
    # late; today's blocks already behind you counted among the hours, and the room only from the plan's time).
    made = one(ctx.conn, "SELECT created_utc FROM plans WHERE id = ?", [plan_id])
    since = parse_utc(made["created_utc"]) if made else ctx.now_utc
    scheduled: dict[date, float] = defaultdict(float)
    for r in rows(ctx.conn, "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ?", [plan_id]):
        start, end = max(since, parse_utc(r["start_utc"])), parse_utc(r["end_utc"])
        if end > start:
            scheduled[planning_date(start, ctx.tz, ctx.day_start)] += (end - start) / 60
    horizon = first + timedelta(days=ctx.settings["time"].horizon_days - 1)
    forecast = less_done_early(forecast, sum(scheduled.values()), (horizon - first).days + 1)
    week_start = ctx.settings["time"].grid_spec().week_start
    weeks: dict[date, WeekLoad] = {}
    for d in range(min(len(forecast), inp.weeks * 7)):
        day = first + timedelta(days=d)
        monday = day - timedelta(days=(day.weekday() - week_start) % 7)
        week = weeks.setdefault(monday, WeekLoad(start=monday.isoformat(), hours=0, capacity=0, forecast=False, due=[]))
        week.hours += scheduled.get(day, 0.0) if day <= horizon else forecast[d]
        week.capacity += capacity[d]
        week.forecast |= day > horizon
    for monday, week in weeks.items():
        week.hours, week.capacity = round(week.hours, 1), round(week.capacity, 1)
        week.due = dues(ctx, monday, monday + timedelta(days=7), hard_only=True)
    return list(weeks.values())


def less_done_early(forecast: list[float], scheduled: float, horizon_days: int) -> list[float]:
    """The forecast past the horizon less what the plan does early (more than the allocator put inside the
    horizon), so it isn't counted twice; taken off the latest days, where the allocator leaves distant work."""
    # ponytail: totals, not per item; per-item allocations in the plan report would make it exact.
    extra = max(0.0, scheduled - sum(forecast[:horizon_days]))
    out = list(forecast)
    for d in range(len(out) - 1, horizon_days - 1, -1):
        taken = min(out[d], extra)
        out[d], extra = out[d] - taken, extra - taken
    return out


@command("template_apply", affects_plan=True)
def template_apply(ctx: Ctx, inp: TemplateApplyInput) -> ItemResult:
    """Create a project from a template: one child per step, each after the one before."""
    steps = ctx.settings["templates"].get(inp.template)
    if steps is None:
        raise FieldError(
            "template", f"no template called {inp.template}; saved: {', '.join(ctx.settings['templates'])}"
        )
    common: dict[str, Any] = {"due": inp.due, "release": inp.release, "area": inp.area}
    if inp.due is None:
        common["firmness"] = "none"  # a hard item needs a due date
    kind = kind_to_make(ctx, "Project")
    parent = add(ctx, AddInput(title=inp.title, preset=kind, duration_min=round(inp.hours * 60), **common)).item
    assert parent is not None
    total = sum(s.share for s in steps)
    aims = step_aims(ctx, inp, [s.share / total for s in steps])
    previous = None
    for step, aim in zip(steps, aims, strict=True):
        minutes = max(UNIT_MIN, math.ceil(inp.hours * 60 * step.share / total / UNIT_MIN) * UNIT_MIN)
        fields = {
            "title": step.title,
            # never a school kind out of school
            "preset": kind_to_make(ctx, step.preset or ("Assignment" if ctx.settings["school"] else "Work task")),
            "duration_min": minutes,
            "parent_id": parent.id,
        }
        child = add(ctx, AddInput(**fields, **(common | aim))).item
        assert child is not None
        if previous is not None:
            add_dependency(ctx, child.id, previous, 1.0, 0)
        previous = child.id
    return ItemResult(item=item_out(ctx, require_item(ctx, parent.id)))


def step_aims(ctx: Ctx, inp: TemplateApplyInput, shares: list[float]) -> list[dict[str, Any]]:
    """Each step but the last aims to be done when its share of the time to the due has passed, as a soft due:
    with only the project's due, every step was left for its last three days (M15)."""
    if inp.due is None:
        return [{} for _ in shares]
    start = parse_utc(ctx.utc(inp.release, "release")) if inp.release else ctx.now_utc
    end = parse_utc(ctx.utc(inp.due, "due"))
    aims: list[dict[str, Any]] = []
    done = 0.0
    for share in shares[:-1]:
        done += share
        day = (ctx.local(format_utc(start + round((end - start) * done))) or "")[:10]
        aims.append({"due": min(f"{day}T23:59", inp.due), "firmness": "soft"})  # the end of that day
    return [*aims, {}]


@command("template_save")
def template_save(ctx: Ctx, inp: TemplateSaveInput) -> Changed:
    """Save a project's children, in order, as a template; each step's share is its part of the hours. A step you
    deleted isn't one (15 Nov, a client: an Essay with its Outline deleted saved Outline, Draft, Revise)."""
    kids = [item_from_row(r) for r in rows(
        ctx.conn, "SELECT * FROM items WHERE user_id = ? AND parent_id = ? AND status != 'dropped' ORDER BY id",
        [ctx.user_id, inp.project_id],
    )]  # fmt: skip
    # In the order the project shows them, as you put them (`reorder`); steps added since go after (3 Nov: a saved
    # template ignored the order you had dragged the steps into)
    order = (kv_get(ctx.conn, "project_order", {}, ctx.user_id) or {}).get(str(inp.project_id), [])
    rank = {item_id: n for n, item_id in enumerate(order)}
    kids.sort(key=lambda k: (rank.get(k.id, len(rank)), k.id))
    made_by_friday = set((kv_get(ctx.conn, REST, {}, ctx.user_id) or {}).values())
    kids = [k for k in kids if k.id not in made_by_friday]  # its "More on" step is Friday's, not one of yours
    if not kids:
        raise FieldError("project_id", f"T{inp.project_id} has no items inside it")
    units = [k.duration_units or 1 for k in kids]
    steps = [
        {"title": k.title, "share": round(u / sum(units), 3), "preset": k.preset}
        for k, u in zip(kids, units, strict=True)
    ]
    templates = {name: [s.model_dump() for s in v] for name, v in ctx.settings["templates"].items()}
    write_setting(ctx, "templates", templates | {inp.name: steps})
    return Changed(message=f"Saved template {inp.name} ({len(steps)} steps)")


@command("reorder", affects_plan=True)
def reorder(ctx: Ctx, inp: ReorderInput) -> Changed:
    """Put a project's steps in this order: it shows them so, and the plan does them so (planner in_listed_order)."""
    require_item(ctx, inp.parent_id)
    order = kv_get(ctx.conn, "project_order", {}, ctx.user_id) or {}
    order[str(inp.parent_id)] = inp.ids
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "project_order"}, {"value": json.dumps(order)})
    # a step waits only for steps above it (core/steps.py): one moved above what it waited for no longer waits for it,
    # and the message says so (28 Nov, your choice), so Undo is there for it
    chosen = read_waits(kv_get(ctx.conn, STEP_WAITS, {}, ctx.user_id))
    kids = [
        r["id"]
        for r in rows(
            ctx.conn, "SELECT id FROM items WHERE user_id = ? AND parent_id = ?", [ctx.user_id, inp.parent_id]
        )
    ]
    now = listed(kids, inp.ids)
    titles = {
        r["id"]: r["title"]
        for r in rows(
            ctx.conn, "SELECT id, title FROM items WHERE user_id = ? AND parent_id = ?", [ctx.user_id, inp.parent_id]
        )
    }
    dropped = []
    for step in now:
        if step in chosen:
            above = set(now[: now.index(step)])
            gone = [s for s in chosen[step] if s in titles and s not in above]
            if gone:
                chosen[step] = [s for s in chosen[step] if s not in gone]
                dropped += [f"{titles[step]} no longer waits for {titles[g]}" for g in gone]
    if dropped:
        ctx.db.upsert(
            "kv",
            {"user_id": ctx.user_id, "key": STEP_WAITS},
            {"value": json.dumps({str(k): v for k, v in chosen.items()})},
        )
        return Changed(message=f"Reordered. {'; '.join(dropped)}: a step waits only for steps above it")
    return Changed(message="Reordered")
