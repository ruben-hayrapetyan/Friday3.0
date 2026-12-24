"""Do I have time for this? A change tried on a copy of your plan and never kept (`registry.tried`): a task to add,
an event (going to an optional one is an event over its time), a shove, a rule, a day's limits.

- The quick answer (well under a second) runs the deadline check, every hard due on the time left after events and
  sleep, before the change and with it: what could no longer be done by its due, and how much free time a new task
  has before it must start. It's the best case (`best_case`: work packed into every free minute), so "late" is certain
  and "fits" means it can.
- The exact one plans the week as a replan would, without the change and with it, side by side (the engine and
  CP-SAT run outside Python's lock): what would end later past its due, whether it fits only by working later at
  night, and how many blocks would move. Planned at the same moment from the same plan, the two differ only by the
  change; against the saved plan they didn't (it may be hours old, or the night's fresh one).
- An event that makes work late is offered up to three nearby times that don't (the same day, else the next ones).
"""

import time
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Any

from friday.api.commands import FitInput
from friday.api.views import FitLate, FitOut, FitTime
from friday.commands.registry import Ctx, query, tried
from friday.core.items import Item
from friday.core.time import format_local, parse_utc, to_local
from friday.engine.executor import ExecutorInput, Interval, merge, slack, subtract
from friday.engine.problem import Problem
from friday.planner.assemble import AssembledPlan
from friday.planner.build import build_problem, firmness_of, id_of, key_of
from friday.planner.inputs import executor_input
from friday.planner.prepare import build_input
from friday.planner.service import plan_snapshot
from friday.planner.snapshot import Snapshot, read_snapshot, take_snapshot

TIGHT_MIN = 120  # a new task with less free time than this before it must start fits only just
STEP_MIN = 30  # other times for an event are tried this far apart, up to half a day either way
SHOWN = 3
LATER_H = 0.05  # hours a finish moves past its due before it counts as later


@query("fit")
def fit(ctx: Ctx, inp: FitInput) -> FitOut:
    """Do I have time for this? A change tried on a copy of your plan, never kept.

    Whether everything still fits with it (a task, an event, a shove, a rule), what would be late, and for an event
    that makes work late, times that don't."""
    began = time.perf_counter()
    before = take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id)
    after = tried(ctx.conn, inp.command, inp.input, lambda conn: read_snapshot(conn, ctx.now_utc, ctx.user_id),
                  now_utc=ctx.now_utc, user_id=ctx.user_id)  # fmt: skip
    titles = {i.id: i.title for i in after.items} | {i.id: i.title for i in before.items}
    out = exactly(before, after, titles) if inp.exact else quickly(before, after, titles)
    if out.verdict == "late" and (event := moved_event(before, after)) is not None:
        out.instead = other_times(ctx, before, event)
    out.seconds = round(time.perf_counter() - began, 2)
    return out


def deadlines(snapshot: Snapshot) -> ExecutorInput:
    return deadlines_and_problem(snapshot)[0]


def deadlines_and_problem(snapshot: Snapshot) -> tuple[ExecutorInput, Problem]:
    inp = build_input(snapshot)
    problem = build_problem(inp)
    return executor_input(inp, problem), problem


def over_caps(problem: Problem, new: set[str]) -> bool:
    """Whether the work due by a new item's due is more than your daily limits allow before it (audit, 8 Nov: the
    quick answer, by free time alone, said "Fits" to 8 h due tomorrow on a 3 h day)."""
    grid = problem.grid
    for key in new:
        item = problem.items.get(key)
        if item is None or item.due_utc is None:
            continue
        days = [d for d in range(grid.n_days) if grid.day_slots[d] and grid.start[grid.day_slots[d][0]] < item.due_utc]
        room = sum(problem.day_caps[d] for d in days)
        due = [
            i
            for i in problem.items.values()
            if i.amount == "fixed" and i.capped and i.due_utc is not None and i.due_utc <= item.due_utc
        ]
        if sum(i.need for i in due) > room:
            return True
    return False


@dataclass(frozen=True)
class BestCase:
    short: dict[str, int]  # each hard due's minutes of work that don't fit before it (all of them, once it's past)
    late: dict[str, int]  # how many minutes after its due it would end


def best_case(ex: ExecutorInput, free: list[Interval] | None = None) -> BestCase:
    """Every free minute used, the earliest due first, and what can't be done by its due left until the rest is in,
    as the plan leaves it (24 Dec, the audit: by the earliest due alone, work already overdue took every free minute
    before today's, and a dinner that left the time for it "would leave Problem set 1 h short of its due")."""
    left = merge(ex.free if free is None else free)
    jobs = sorted(ex.jobs, key=lambda j: (j.due, -j.importance, j.order))
    short, late = {}, {}
    for j in jobs:
        left, _, short[j.key] = filled(left, j.release, j.due, j.minutes)
    end = left[-1][1] if left else 0
    for j in jobs:
        if not short[j.key]:
            late[j.key] = 0
            continue
        left, last, over = filled(left, max(j.release, j.due), max(end, j.due), short[j.key])
        late[j.key] = (max(end, j.due) + over if over else last) - j.due
    return BestCase(short, late)


def filled(free: list[Interval], lo: int, hi: int, minutes: int) -> tuple[list[Interval], int, int]:
    """The first `minutes` of the free time between `lo` and `hi`, taken: what's free then, when they end, and how many
    didn't fit."""
    left: list[Interval] = []
    last = lo
    for a, b in free:
        start, last_free = max(a, lo), min(b, hi)
        if not minutes or start >= last_free:
            left.append((a, b))
            continue
        last = min(last_free, start + minutes)
        minutes -= last - start
        left += [(x, y) for x, y in ((a, start), (last, b)) if x < y]
    return left, last, minutes


def shorter(was: BestCase, now: BestCase) -> dict[str, int]:
    """What a change leaves shorter of its due than it was, and by how many minutes: the one quick check, Fit's and
    What if's."""
    more = {k: m - was.short.get(k, 0) for k, m in now.short.items()}
    return {k: m for k, m in more.items() if m > 5}


def hours(minutes: float) -> str:
    whole, rest = divmod(round(minutes / 5) * 5, 60)
    return f"{whole} h {rest} min" if whole and rest else f"{whole} h" if whole else f"{rest} min"


def listed(later: list[FitLate]) -> str:
    """What it would make late, the worst first: `Would leave Essay 2 h short of its due` (the work that no longer
    fits before it), `Would make Essay finish 9 h 30 min after its due` (planned past it), and how many more. Each is
    said for what happens to it (23 Dec, the audit: prep, never planned after its exam, was said to "finish 1 h after
    its due" when the plan had left that hour out)."""
    more = f", and {len(later) - 2} more" if len(later) > 2 else ""
    if len(later) > 1 and all(x.short_h is not None for x in later):
        named = " and ".join(f"{x.title} {hours((x.short_h or 0) * 60)}" for x in later[:2])
        return f"Would leave {named} short of their dues{more}"
    return f"Would {' and '.join(late_said(x) for x in later[:2])}{more}"


def late_said(x: FitLate) -> str:
    if x.short_h is not None:
        return f"leave {x.title} {hours(x.short_h * 60)} short of its due"
    by = hours((x.after_h - x.before_h) * 60)
    return f"make {x.title} finish {by} {'later past' if x.before_h else 'after'} its due"


def later_by(was: dict[str, Any], now: dict[str, Any], titles: dict[int, str], over: float,
             only: Collection[int] | None = None) -> list[FitLate]:  # fmt: skip
    """What a plan (its report) makes later past a hard due than another does, by more than `over` hours, worst first:
    Fit's exact answer and What if's ask this one place. Work the plan has no room for before a due it's never done
    after says how much more of it that is (`short_h`): it isn't planned late, it isn't planned."""
    before, after = late_hours(was), late_hours(now)
    lacked, lacks = by_item(was.get("no_room_hours")), by_item(now.get("no_room_hours"))
    out = []
    for i, h in after.items():
        if h > before.get(i, 0.0) + over and (only is None or i in only):
            short = lacks.get(i, 0.0) - lacked.get(i, 0.0)
            out.append(FitLate(item_id=i, title=titles.get(i, f"T{i}"), before_h=round(before.get(i, 0.0), 2),
                               after_h=round(h, 2), short_h=round(short, 2) if short > 0 else None))  # fmt: skip
    return worst_first(out)


def by_item(hours_by_key: dict[Any, float] | None) -> dict[int, float]:
    return {int(k): float(h) for k, h in (hours_by_key or {}).items()}


def late_hours(report: dict[str, Any]) -> dict[int, float]:
    return by_item(report.get("late_hours"))


def dues_ahead(snapshot: Snapshot, firmness: str) -> dict[int, int]:
    """Tasks due from now on, by firmness, each due as the planner has it: a step with none of its own is due when its
    project is, as firmly (planner/build.py `window`; 23 Dec, the audit: What if said "Fits" of a step it made late for
    its project's due). Work already overdue is left out: it's late wherever it goes, so the plan moves it freely, and
    on a full week that read as days of slipping for one dinner."""
    by_id = {i.id: i for i in snapshot.items if i.id is not None}
    out = {}
    for i in by_id.values():
        parent = by_id.get(i.parent_id) if i.parent_id is not None else None
        due = i.due_utc or (parent.due_utc if parent is not None else None)
        if not due or i.when == "fixed" or i.preset == "Routine" or parse_utc(due) <= snapshot.now_utc:
            continue
        if (firmness_of(i, by_id) == "hard") == (firmness == "hard"):
            out[i.id] = parse_utc(due)
    return out


def soft_past(snapshot: Snapshot, plan: AssembledPlan) -> set[int]:
    """Soft dues ahead the plan finishes after. Only whether: past a soft due, any time costs the plan the same, so
    how far past it lands means nothing (one dinner moved a reading "166 hours")."""
    dues = dues_ahead(snapshot, "soft")
    ends: dict[int, int] = {}
    for b in plan.blocks:
        if b.item_id in dues:
            ends[b.item_id] = max(ends.get(b.item_id, 0), b.end_utc)
    return {i for i, end in ends.items() if end > dues[i]}


def said_past(titles: list[str]) -> str:
    """ "would push Reading 16.4 past its due"."""
    named = " and ".join(titles[:2]) + (f" and {len(titles) - 2} more" if len(titles) > 2 else "")
    return f"would push {named} past {'its' if len(titles) == 1 else 'their'} due"


def late_words(later: list[FitLate], slipped: list[str]) -> str:
    """What a change makes late, hard dues first, then the soft ones it pushes work past."""
    if not later:
        return said_past(slipped)[0].upper() + said_past(slipped)[1:]
    return listed(later) + (f"; and {said_past(slipped)}" if slipped else "")


def nothing_later(was: dict[str, Any], now: dict[str, Any], over: float = LATER_H) -> str:
    """A change that makes no due ahead later, by the two plans' reports; work already overdue that ends later still is
    said (24 Dec), or the calendar beside the words would show it."""
    old = late_hours(was)
    if any(h > old.get(i, 0.0) + over for i, h in late_hours(now).items()):
        return "Fits: no deadline ahead gets later, but overdue work does"
    return "Fits: nothing gets later"


def moving(moved: int) -> str:
    return f", {moved} block{' moves' if moved == 1 else 's move'}" if moved else ""


def quickly(before: Snapshot, after: Snapshot, titles: dict[int, str]) -> FitOut:
    (ex, problem), was = deadlines_and_problem(after), best_case(deadlines(before))
    now = best_case(ex)
    later = worst_first(
        FitLate(item_id=id_of(k), title=titles.get(id_of(k), k), before_h=round(was.late.get(k, 0) / 60, 2),
                after_h=round(now.late[k] / 60, 2), short_h=round(more / 60, 2))
        for k, more in shorter(was, now).items()
    )  # fmt: skip
    room = slack(ex)
    known = {i.id for i in before.items}
    spare = [room[key_of(i.id)].free_minutes for i in after.items if i.id not in known and key_of(i.id) in room]
    spare_h = round(min(spare) / 60, 1) if spare else None
    if later:
        return FitOut(verdict="late", said=listed(later), exact=False, later=later, spare_h=spare_h)
    if over_caps(problem, {key_of(i.id) for i in after.items if i.id not in known}):
        return FitOut(verdict="tight", said="Fits in your free time, but not within your daily limits: check exactly",
                      exact=False, spare_h=spare_h)  # fmt: skip
    if spare_h is not None and spare_h * 60 < TIGHT_MIN:
        return FitOut(verdict="tight", said=f"Fits, only just: {hours(spare_h * 60)} to spare before it's due",
                      exact=False, spare_h=spare_h)  # fmt: skip
    # hard dues are all it looks at, so they're all it answers for (23 Dec, the audit)
    said = (
        f"Fits: {hours(spare_h * 60)} free before it must start"
        if spare_h is not None
        else "Fits: no deadline gets later"
    )
    return FitOut(verdict="fits", said=said, exact=False, spare_h=spare_h)


def exactly(before: Snapshot, after: Snapshot, titles: dict[int, str]) -> FitOut:
    with ThreadPoolExecutor(2) as pool:
        without, plan = pool.map(lambda snapshot: plan_snapshot(snapshot, warm=True), (before, after))
    # dues ahead, as What if's answer (24 Dec, the audit: of work already overdue it said "would make Old essay finish
    # 14 h 30 min later past its due", late wherever it goes, while What if said the same dinner fits)
    later = later_by(without.report, plan.report, titles, LATER_H, only=dues_ahead(after, "hard"))
    slipped = sorted(titles.get(i, f"T{i}") for i in soft_past(after, plan) - soft_past(before, without))
    blocks = lambda assembled: {(b.item_id, b.start_utc, b.end_utc) for b in assembled.blocks}  # noqa: E731
    known = {i.id for i in before.items}
    moved = sum(1 for b in blocks(plan) - blocks(without) if b[0] in known)  # yours that move, not the new one's
    later_nights = nights(plan.report) > nights(without.report)
    if later or slipped:
        return FitOut(verdict="late", said=late_words(later, slipped), exact=True, later=later, moved=moved)
    if later_nights:
        return FitOut(verdict="tight", said="Fits, but only with later nights than you have now", exact=True,
                      later_nights=True, moved=moved)  # fmt: skip
    said = nothing_later(without.report, plan.report) + moving(moved)
    return FitOut(verdict="fits", said=said, exact=True, moved=moved)


def worst_first(found) -> list[FitLate]:  # noqa: ANN001
    return sorted(found, key=lambda x: x.before_h - x.after_h)


def moved_event(before: Snapshot, after: Snapshot) -> Item | None:
    """The event the change adds or moves, if it adds or moves one that takes time."""
    was = {i.id: (i.start_utc, i.end_utc) for i in before.items}
    events = [i for i in after.items if i.when == "fixed" and i.blocks_time and i.start_utc and i.end_utc]
    changed = [i for i in events if was.get(i.id or 0) != (i.start_utc, i.end_utc)]
    return changed[0] if len(changed) == 1 else None


def other_times(ctx: Ctx, before: Snapshot, event: Item) -> list[FitTime]:
    """The event at nearby times that leave no due shorter than without it: half an hour apart on its day, nearest
    first, then the same time on the next three days; never over another event or your sleep, nor in the past. An
    event moved from its place leaves that free (23 Dec, the audit: its old time counted as busy beside its new one)."""
    base = deadlines(replace(before, items=[i for i in before.items if i.id != event.id]))
    start, end = parse_utc(event.start_utc), parse_utc(event.end_utc)  # type: ignore[arg-type]
    if end - start > 12 * 60:
        return []
    was = sum(best_case(deadlines(before)).short.values())
    shifts = sorted(range(-24 * STEP_MIN, 24 * STEP_MIN + 1, STEP_MIN), key=abs)[1:] + [d * 1440 for d in (1, 2, 3)]
    out: list[FitTime] = []
    for shift in shifts:
        lo, hi = start + shift, end + shift
        if lo < base.now or not any(a <= lo and hi <= b for a, b in base.free):
            continue
        if sum(best_case(base, subtract(base.free, [(lo, hi)])).short.values()) <= was:
            out.append(FitTime(start=format_local(to_local(lo, ctx.tz)), end=format_local(to_local(hi, ctx.tz))))
            if len(out) == SHOWN:
                break
    return out


def nights(report: dict[str, Any]) -> int:
    """How late the nights are, by the late-night rule's parts: the evening, after midnight and past bedtime
    (build.sleep_first)."""
    totals = report.get("rule_totals", {})
    return sum(totals.get(f"late_night{part}", 0) for part in ("", ":after_midnight", ":past_bed"))
