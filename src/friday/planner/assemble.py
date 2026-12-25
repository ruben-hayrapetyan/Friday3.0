"""A solved plan → blocks, costs, the change list and the report (DESIGN §15.3 step 3). Pure data out, so the
worker can hand it back across processes and the API process only has to save it."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date, timedelta
from typing import Any

from friday.core.dates import day_words
from friday.core.pace import DayScales, dials_on, pace_label
from friday.core.textnorm import course_tag
from friday.core.time import (
    UNIT_MIN,
    clock_set,
    clock_time,
    format_utc,
    local_midnight,
    planning_date,
    planning_day_start_utc,
    to_local,
    to_utc,
)
from friday.engine.executor import slack
from friday.engine.explain import Block, block_costs, blocks_of
from friday.engine.problem import FixedOcc, Plan, Problem
from friday.engine.rules import RULE_TYPES, Rule, Scope
from friday.engine.rules.prices import BeforeEvent, Skippable, titled
from friday.planner import graph
from friday.planner.build import PLANNER_RULES, WAITS_ADDED, id_of, key_of, readable
from friday.planner.range_matters import range_matters
from friday.planner.snapshot import BlockRow, Snapshot
from friday.planner.solve import Solved
from friday.planner.spacing import Closer, LastDone, closer, closer_words


@dataclass(frozen=True)
class PlannedBlock:
    item_id: int
    start_utc: int
    end_utc: int
    cost: dict[str, int]
    tentative: bool = False
    pinned: str | None = None  # preferred | locked


@dataclass
class AssembledPlan:
    generation: int
    settings_version: int
    blocks: list[PlannedBlock]
    stage_values: dict[str, int]
    report: dict[str, Any] = field(default_factory=dict)
    seconds: float = 0.0
    status: str = "current"  # plans from before 27 Oct may be "waiting" (on a lock); none waits now


def pin_edges(problem: Problem) -> dict[str, set[int]]:
    """Slots where a block must start so pinned blocks stay whole, and two pins that meet stay two blocks."""
    edges: dict[str, set[int]] = {}
    for item in problem.items.values():
        if item.pin_edges:
            edges.setdefault(item.key, set()).update(item.pin_edges)
        for pinned in (item.locked, item.preferred):
            for s in pinned:
                if s - 1 not in pinned:
                    edges.setdefault(item.key, set()).add(s)
                if s + 1 not in pinned:
                    edges.setdefault(item.key, set()).add(s + 1)
    return edges


def planned_blocks(problem: Problem, plan: Plan, priced: bool = True) -> tuple[list[PlannedBlock], dict[str, int]]:
    """The plan's blocks; `priced`, with each block's cost by rule (half of a quick placement's time went on pricing
    blocks nobody reads, 27 Oct)."""
    blocks = blocks_of(plan, pin_edges(problem))
    costs, other = block_costs(problem, plan, blocks) if priced else ([{} for _ in blocks], {})
    grid = problem.grid
    trim = coarse_overshoot(problem, blocks)
    out = []
    for n, (block, cost) in enumerate(zip(blocks, costs, strict=True)):
        item = problem.items[block.key]
        slots = set(block.slots)
        pinned = "locked" if slots <= item.locked else "preferred" if slots <= item.preferred else None
        out.append(
            PlannedBlock(
                id_of(block.key),
                int(grid.start[block.slots[0]]),
                int(grid.end[block.slots[-1]]) - trim.get(n, 0) * UNIT_MIN,
                cost,
                item.tentative,
                pinned,
            )
        )
    return out, other


def coarse_overshoot(problem: Problem, blocks: list[Block]) -> dict[int, int]:
    """Work a half-hour slot holds more of than is left: the engine lets a 15-minute remainder take a whole coarse slot
    (W4), and saved whole, a 1-hour step said 1 h 15 m planned (28 Nov, the random pace tests: 45 minutes on a Friday,
    30 on the Monday after the plan's fine week). By block (its place in `blocks`), the units to take off its end: the
    item's last block ending in a slot wider than what's over."""
    grid, placed, last = problem.grid, {}, {}
    for n, block in enumerate(blocks):
        placed[block.key] = placed.get(block.key, 0) + sum(int(grid.units[s]) for s in block.slots)
        if int(grid.units[block.slots[-1]]) > 1:
            last[block.key] = n
    out = {}
    for key, units in placed.items():
        item = problem.items[key]
        most = item.need if item.amount == "fixed" else item.max if item.amount == "elastic" else None
        n = last.get(key)
        if most is not None and units > most and n is not None and int(grid.units[blocks[n].slots[-1]]) > units - most:
            out[n] = units - most
    return out


def late_hours(problem: Problem, plan: Plan, over_units: dict[str, int]) -> dict[int, float]:
    """Hours each hard item finishes after its due (its own: `EngineItem.own_due`), overflow counted as late."""
    grid, out = problem.grid, {}
    for item in problem.items.values():
        due = item.own_due
        if item.firmness != "hard" or due is None or item.amount != "fixed":
            continue
        slots = plan.get(item.key, ())
        hours = max(0.0, (int(grid.end[slots[-1]]) - due) / 60) if slots else 0.0
        if due <= grid.horizon_end:  # work on a later due waits for its weeks; it isn't late
            hours += over_units.get(item.key, 0) * UNIT_MIN / 60
        if hours > 0:
            out[id_of(item.key)] = round(hours, 2)
    return out


def on_work(rule: Rule) -> bool:
    """Whether a rule weighs work it covers: a price on its hours, hours it rules out, or a measure (a spread)."""
    return rule.has_price or rule.has_forbid or type(rule).measures is not Rule.measures


def covers_nothing(problem: Problem) -> list[str]:
    """The rules for some of your work (a kind, a course, words in its name) that no open work in this plan is."""
    return [
        r.name
        for r in problem.rules
        if r.scope is not None
        and replace(r.scope, except_preset=None) != Scope()
        and on_work(r)
        and not r.scoped_items()  # a scope that only leaves kinds out is work in general: it names none
    ]


def assemble(snapshot: Snapshot, solved: Solved) -> AssembledPlan:
    """The plan saved, its report's sentences on your clock: saved with it, they're written again by the replan a
    change of clock brings."""
    with clock_set(snapshot.settings.get("clock", "12h")):
        return assembled(snapshot, solved)


def assembled(snapshot: Snapshot, solved: Solved) -> AssembledPlan:
    problem, result = solved.problem, solved.result
    blocks, other = planned_blocks(problem, result.plan)
    evaluation = result.evaluation
    # what waits behind work with no room, read from the graph of waits (planner/graph.py): no time of theirs in the
    # plan, no later day either (20 Nov, a user's notes: "'no room before it's due' however other sub-tasks that are
    # dependent on it are scheduled, which makes no sense"; 23 Nov: one graph, in topological order)
    short = short_units(solved)
    held = graph.held(problem, short)
    out = held.out()
    blocks = [b for b in blocks if key_of(b.item_id) not in out]
    kept_closer = spaced_closer(snapshot, blocks)
    report = {
        "stage_values": evaluation.stage_values,
        "rule_totals": evaluation.rule_totals,
        "rule_totals_by_day": totals_by_day(problem, blocks, other),
        "weighed": snapshot.weighed,  # what those points' weights were multiplied by (planner/snapshot.py)
        # a rule for some work that this plan has none of: "Covers nothing", not "Kept" (30 Nov: the user's misread
        # exam prep rule said "Kept throughout this plan" while it held no exam prep at all)
        "covers_nothing": covers_nothing(problem),
        "even_cut": problem.even_cut.report() if problem.even_cut is not None else None,  # planner/even_cut.py
        "overflow_hours": {id_of(k): v * UNIT_MIN / 60 for k, v in evaluation.over_units.items() if v},
        "late_hours": late_hours(problem, result.plan, evaluation.over_units),
        "no_less_late": result.no_less_late,  # proven that no plan is less late: What gives says so
        "notices": notices(problem, result.demoted_locks, held_by(snapshot))
        + clashes(problem, snapshot.settings["time"].timezone)
        + given_way(problem, blocks, snapshot.settings["time"].timezone, snapshot.now_utc)
        + rules_off(snapshot)
        + loop_notices(problem, held.loops)
        + lock_waits(problem, result.plan, held_by(snapshot))
        + project_locks(snapshot)
        + closer_notices(snapshot, blocks, kept_closer),
        "spacing_closer": {c.item_id: asdict(c) for c in kept_closer},
        "changes": changes(snapshot, problem, blocks),
        "solve": {
            "fallback": result.fallback,
            "seconds": result.seconds,
            "steps": result.steps_per_chain,
            "chains": result.chains,
            "cancelled": result.cancelled,
        },
        "quotas": {id_of(k): v for k, v in solved.allocation.quotas.items()},
        "spacing": solved.inp.spacing.saved() if solved.inp.spacing is not None else None,
        # The forecast holds meals and goals too, and the room is before they claim their part (allocator.py `room`):
        # the load ahead counts their blocks among the planned hours, so they were counted twice against the room.
        "allocation_hours": [
            round((units + claimed) * UNIT_MIN / 60, 2)
            for units, claimed in zip(solved.allocation.day_totals(), solved.allocation.claimed(), strict=True)
        ],
        "allocation_capacity_hours": [round(units * UNIT_MIN / 60, 2) for units in solved.allocation.room],
        "allocation_start": problem.grid.slots[0].date.isoformat(),
        # no later day for what waits behind work with no room, nor for work with no room inside the plan's days (its
        # blocks are all it has room for); past them, the allocator's last day, never after its due (allocator.wall_of)
        "allocation_finish": {
            k: v
            for k, v in allocation_finish(solved).items()
            if key_of(k) not in out and not (key_of(k) in held.no_room and not past_horizon(problem, key_of(k)))
        },
        # the plan's say on what waits, so the pages read it rather than working it out again (23 Nov)
        "no_room": sorted(id_of(k) for k in held.no_room),
        # and how much of each has no room, in hours: what an exam's popup says "doesn't fit before the exam"
        "no_room_hours": {id_of(k): short[k] * UNIT_MIN / 60 for k in sorted(held.no_room) if short.get(k)},
        "last_day": {id_of(k): v for k, v in held.last_day.items()},  # a rule's last day for it, "past" or "ahead"
        "waiting": {id_of(k): id_of(root) for k, root in held.waiting.items()},
        "waiting_why": {id_of(k): why for k, why in held.why.items()},
        # each weekly goal's time done as the plan counts it (your record, and past blocks not yet reviewed): the
        # Ongoing card says the same (5 Dec: it said 0 done while the plan counted 3 hours and planned no more)
        "goal_done_min": goal_done(snapshot, problem),
        "wait_loops": [[id_of(k) for k in loop] for loop in held.loops],
        "slack_minutes": {id_of(k): s.minutes for k, s in slack(solved.executor).items()},
        # the to-dos whose length the Inbox asks for (24 Dec)
        "range_matters": [r.saved() for r in range_matters(problem, solved.executor)],
        "pace": pace_days(snapshot, problem),
        "pace_notices": pace_notices(snapshot, problem, blocks),
        "last_command_id": snapshot.last_command_id,
        "profile_version": snapshot.profile_version,
    }
    return AssembledPlan(
        snapshot.generation,
        snapshot.settings_version,
        blocks,
        evaluation.stage_values,
        report,
        result.seconds.get("total", 0.0),
    )


def past_horizon(problem: Problem, key: str) -> bool:
    """Due after the scheduler's days: the allocator plans it past them (as quotas are given: apply_quotas)."""
    due = problem.items[key].due_utc
    return due is not None and due > problem.grid.horizon_end


def short_units(solved: Solved) -> dict[str, int]:
    """Units of each item the plan has no place for: the scheduler's overflow, and for work due past its days, what the
    allocator has no room for before the item's wall either (its days stop at the due of work never planned after
    it: allocator.wall_of). One count of "no room", wherever the due is (8 Dec, "do the cutoff": the allocator had put
    an exam's prep that didn't fit on days after the exam, so its finish read after the exam)."""
    problem, over = solved.problem, solved.result.evaluation.over_units
    out = {k: v for k, v in over.items() if v}
    for key, units in solved.allocation.no_room.items():
        if key in problem.items and past_horizon(problem, key):
            out[key] = out.get(key, 0) + units
    return out


def allocation_finish(solved: Solved) -> dict[int, int]:
    """The last day (from the allocation's first) each item has work on, for "planned finish" past the horizon."""
    out = {}
    for key, units in solved.allocation.units.items():
        days = [d for d, u in enumerate(units) if u > 0.01]
        if days:
            out[id_of(key)] = days[-1]
    return out


def totals_by_day(problem: Problem, blocks: list[PlannedBlock], other: dict[str, int]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for block in blocks:
        s = problem.grid.slot_at(block.start_utc)
        day = problem.grid.slots[s].date.isoformat()
        for rule, cost in block.cost.items():
            out.setdefault(day, {})[rule] = out.get(day, {}).get(rule, 0) + cost
    if other:
        out["other"] = dict(other)
    return out


def held_by(snapshot: Snapshot) -> dict[str, str]:
    """Work whose only lock is an event's time held for it (`event_hold`, planner/holds.py: its pin's id is the event's,
    negated), and that event's title. The plan's words name the event, not "your lock": you locked nothing (1 Dec, a
    tester's LING 1100 and the random worlds: "A lock on Final Presentations couldn't be kept")."""
    titles = {i.id: i.title for i in snapshot.items}
    yours = {p.item_id for p in snapshot.pins if p.kind == "locked" and p.id > 0}
    return {
        key_of(p.item_id): titles.get(-p.id, "an event")
        for p in snapshot.pins
        if p.kind == "locked" and p.id < 0 and p.item_id not in yours
    }


def waited_for(problem: Problem, key: str) -> str | None:
    """The first open work `key` waits on, by name."""
    return next((problem.items[d.key].title for d in problem.items[key].depends_on
                 if d.required > 0 and d.key in problem.items), None)  # fmt: skip


def notices(problem: Problem, demoted: list[str], held: dict[str, str] | None = None) -> list[str]:
    """What the plan couldn't do as asked. Late work has its own line in the app (`status.late`), from late_hours."""
    tz = problem.grid.spec.timezone
    held = held or {}
    over = []
    for k, event, at in problem.locks_over_events:
        if k not in problem.items:
            continue
        title, when = problem.items[k].title, f"{to_local(at, tz):%a} {clock_time(to_local(at, tz))}"
        if k in held:
            over.append(f"{held[k]}'s time for {title} ({when}) is during {event}, so Friday planned {title} elsewhere")
            continue
        over.append(f"Your lock on {title} ({when}) is during {event}, so Friday planned it elsewhere: move the lock"
                    + ("" if event.startswith("an event") else f", or make {event} optional"))  # fmt: skip
    for k in demoted:
        title = problem.items[k].title
        if k not in held:
            over.append(f"A lock on {title} couldn't be kept and became a preferred pin")
        elif before := waited_for(problem, k):
            over.append(f"{held[k]}'s time for {title} couldn't be kept: {title} waits for {before}, not done by then")
        else:
            over.append(f"{held[k]}'s time for {title} couldn't be kept, so Friday planned {title} elsewhere")
    return over


def project_locks(snapshot: Snapshot) -> list[str]:
    """A time locked, or an event's held, for a project from before it had steps: they are its work now, so it holds
    nothing (24 Dec, the simulated crowd: the hour was planned nowhere, and nothing said so)."""
    titles = {i.id: i.title for i in snapshot.items}
    projects = {i.parent_id for i in snapshot.items}
    tz, out = snapshot.settings["time"].timezone, []
    for p in snapshot.pins:
        if p.kind != "locked" or p.item_id not in projects or p.end_utc <= snapshot.now_utc:
            continue
        title, at = titles[p.item_id], to_local(p.start_utc, tz)
        yours = p.id > 0
        time = f"Your lock on {title}" if yours else f"{titles.get(-p.id, 'an event')}'s time for {title}"
        out.append(f"{time} ({at:%a} {clock_time(at)}) doesn't count any more: {title} is planned by its steps now. "
                   + ("Lock one of them instead" if yours else "Pick one of them for it instead"))  # fmt: skip
    return out


def done_by(problem: Problem, slots: Sequence[int], units: int) -> int | None:
    """When `units` of work placed in these slots are done, or None when they hold less. A slot past the first week
    holds two (23 Dec, the audit: slots were counted as units, so a lock there was said to come before work done days
    earlier)."""
    grid, got = problem.grid, 0
    for s in sorted(slots):
        got += int(grid.units[s])
        if got >= units:
            return int(grid.end[s])
    return None


def lock_waits(problem: Problem, plan: Plan, held: dict[str, str] | None = None) -> list[str]:
    """A to-do you locked in place before what it waits on can be done (26 Nov, the random worlds: one locked at 7pm
    was made to wait for a 4-hour one, the day had two hours free before 7pm, and Friday planned the 4 hours a week
    later and said nothing). Friday keeps your lock, and plans what it waits on to be done by then when there's room
    (planner/build.py due_by_locks); when there isn't, it says so. Nothing is said of the waits Friday adds itself:
    there's none of yours to remove, and locking it was your choice (23 Dec, the audit: "let it stop waiting" was said
    of long-term work for every short-term to-do of the week); of a repeat's times kept apart, `closer_notices` says how
    close they come (24 Dec)."""
    grid, tz, out = problem.grid, problem.grid.spec.timezone, []
    for item in problem.items.values():
        if not item.locked or not item.depends_on:
            continue
        first = min(int(grid.start[s]) for s in item.locked)
        for dep in item.depends_on:
            other = problem.items.get(dep.key)
            if other is None or dep.required <= 0 or dep.why in WAITS_ADDED or dep.why == "spacing":
                continue
            done_at = done_by(problem, plan.get(dep.key, ()), dep.required)
            if done_at is not None and done_at + dep.lag_min <= first:
                continue
            at = to_local(first, tz)
            if held and item.key in held:
                out.append(f"{held[item.key]}'s time for {item.title} ({at:%a} {clock_time(at)}) comes before "
                           f"{other.title} is done, and {item.title} waits for {other.title}")  # fmt: skip
                continue
            out.append(f"Your lock on {item.title} ({at:%a} {clock_time(at)}) comes before {other.title} is done, "
                       f"and it waits on {other.title}: move the lock, or let it stop waiting")  # fmt: skip
    return out


def clashes(problem: Problem, tz: str) -> list[str]:
    """Events at the same time, like a prelim during a lab: one has to give, and only you can say which."""
    # a calendar you hid is never named (planner/hidden.py): its events clash with nothing you can see
    events = sorted((f for f in problem.fixed if f.blocks_time and f.kind != "shove" and not f.hidden),
                    key=lambda f: f.start_utc)  # fmt: skip
    out = []
    for n, a in enumerate(events):
        for b in events[n + 1 :]:
            if b.start_utc >= a.end_utc:
                break
            if b.title != a.title and not in_class_exam(a, b):
                when = to_local(max(a.start_utc, b.start_utc), tz)
                out.append(f"{a.title} and {b.title} overlap on {day_words(when)} at {clock_time(when)}")
    return out


GO_DAYS = 7  # "go" is said for the coming week's events: further out, the plan will still change


def given_way(problem: Problem, blocks: list[PlannedBlock], tz: str, now: int) -> list[str]:
    """Optional events the plan uses the time of (`skippable`), or the night before of (a night-before rule's night
    the plan lifted: planner/solve.py), because the work wouldn't fit otherwise: skip; and the coming week's events you
    go to only when you're ahead (`ahead`) whose time and night the plan leaves free: go. One you haven't chosen
    that starts before you'd be up is skipped either way: it doesn't wake you (14 Nov, "Give the sleep back")."""
    ahead = {
        (f.title, f.start_utc)
        for r in problem.rules
        if isinstance(r, Skippable) and r.p.ahead
        for f in titled(problem, r.p.titles)
    }
    nights = lifted_nights(problem)
    out = []
    for event in sorted((f for f in problem.fixed if f.skippable and not f.hidden), key=lambda f: f.start_utc):
        over = [b for b in blocks if b.start_utc < event.end_utc and b.end_utc > event.start_utc]
        night = nights.get((event.title, event.start_utc))
        late = [b for b in blocks if night and b.start_utc < night[1] and b.end_utc > night[0]]
        when = to_local(event.start_utc, tz)
        if problem.asleep_at(event.start_utc):  # unchosen, it didn't wake you (14 Nov: "Give the sleep back")
            if now <= event.start_utc < now + GO_DAYS * 1440:
                out.append(f"Skip {event.title} on {when:%a} at {clock_time(when)}: it’s before you’d be up, so "
                           "you sleep; say you’re going and Friday wakes you for it")  # fmt: skip
            continue
        if over or late:
            work = problem.items.get(key_of((over or late)[0].item_id))
            needs = work.title if work else "work"
            eve = to_local(night[0], tz) if night else when
            said = "the time" if over else f"{eve:%A} night"
            out.append(f"Skip {event.title} on {when:%a} at {clock_time(when)}: {needs} needs {said}")
        elif (event.title, event.start_utc) in ahead and now <= event.start_utc < now + GO_DAYS * 1440:
            out.append(f"Go to {event.title} on {when:%a} at {clock_time(when)}: you’re ahead")
    return out


def lifted_nights(problem: Problem) -> dict[tuple[str, int], tuple[int, int]]:
    """The optional events whose night before the plan was free to use (a night-before rule's `skip_days`), and that
    night: from the rule's hour until the event's day starts, in UTC minutes."""
    spec = problem.grid.spec
    out = {}
    for rule in problem.rules:
        if not isinstance(rule, BeforeEvent) or not rule.p.skip_days:
            continue
        days = {date.fromisoformat(d) for d in rule.p.skip_days}
        for f in titled(problem, rule.p.titles):
            day = planning_date(f.start_utc, spec.timezone, spec.day_start)
            if day in days:
                eve = day - timedelta(days=1)
                after = rule.p.after + (1440 if rule.p.after < spec.day_start else 0)
                start = to_utc(local_midnight(eve) + timedelta(minutes=after), spec.timezone)
                out[(f.title, f.start_utc)] = (start, planning_day_start_utc(day, spec.timezone, spec.day_start))
    return out


def in_class_exam(a: FixedOcc, b: FixedOcc) -> bool:
    """A midterm in its own lecture's time replaces the lecture; that isn't a clash to point out."""
    course = course_tag(a.title, [])
    return "exam" in (a.kind, b.kind) and course is not None and course == course_tag(b.title, [])


def loop_notices(problem: Problem, loops: list[list[str]]) -> list[str]:
    """Waits that go round in a circle: none of them can be first, so none is planned until one wait goes."""
    out = []
    for loop in loops:
        names = [f"“{problem.items[k].title}”" for k in loop]
        listed = ", ".join(names[:-1]) + f" and {names[-1]}" if len(names) > 1 else names[0]
        out.append(f"{listed} wait for each other, so none of them is planned: remove one of the waits")
    return out


def rules_off(snapshot: Snapshot) -> list[str]:
    """Rules of yours the plan is made without: of a kind that isn't loaded, or that this version can't read."""
    rules = snapshot.settings["rules"]
    return [
        f"Rule {r.name} is off: no rule type {r.type!r} is loaded"
        for r in rules
        if r.type not in RULE_TYPES and r.type not in PLANNER_RULES
    ] + [
        f"Rule {r.reason or r.name} is off: this version of Friday can't read it"
        for r in rules
        if r.enabled and not readable(r)
    ]


def changes(snapshot: Snapshot, problem: Problem, blocks: list[PlannedBlock]) -> dict[str, Any]:
    """Added, moved and removed work against the previous plan's future blocks. Open items fill whatever is left,
    so their moves aren't news and aren't listed. The old plan's from where the new one begins, the next quarter hour:
    a block under way isn't moved by having begun (23 Dec, the audit: "Essay: 9am → 10am" of the one you were in)."""
    now = problem.grid.now
    is_open = {id_of(k) for k, item in problem.items.items() if item.amount == "open"}
    before = per_item(
        replace(b, start_utc=max(b.start_utc, now))
        for b in snapshot.plan_blocks
        if b.end_utc > now and b.item_id not in is_open
    )
    after = per_item(BlockRow(b.item_id, b.start_utc, b.end_utc) for b in blocks if b.item_id not in is_open)
    out: dict[str, Any] = {"added": [], "moved": [], "removed": []}
    for item_id in sorted(set(before) | set(after)):
        old, new = before.get(item_id, []), after.get(item_id, [])
        if old == new:
            continue
        kind = "added" if not old else "removed" if not new else "moved"
        out[kind].append({"item_id": item_id, "before": spans(old), "after": spans(new)})
    out["inputs"] = [
        {"command_id": r["id"], "actor": r["actor"], "command": r["command"], "input": r["input"]}
        for r in snapshot.log_since_plan
    ]
    return out


def per_item(blocks: Any) -> dict[int, list[tuple[int, int]]]:
    """Each item's time as stretches: sessions back to back are one, so the same time cut another way isn't a change
    (23 Nov, Friday Notes: Pace listed "HW 12: Sun 19:45 → Sun 19:45" among "9 items change")."""
    out: dict[int, list[tuple[int, int]]] = {}
    for b in blocks:
        out.setdefault(b.item_id, []).append((b.start_utc, b.end_utc))
    return {k: joined(sorted(v)) for k, v in out.items()}


def joined(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in spans:
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def spans(found: list[tuple[int, int]]) -> list[list[str]]:
    return [[format_utc(a), format_utc(b)] for a, b in found]


def first_starts(blocks: list[PlannedBlock]) -> dict[int, int]:
    starts: dict[int, int] = {}
    for b in blocks:
        starts[b.item_id] = min(b.start_utc, starts.get(b.item_id, b.start_utc))
    return starts


def spaced_closer(snapshot: Snapshot, blocks: list[PlannedBlock]) -> list[Closer]:
    """Repeats kept apart whose planned times are closer than asked (C50), so the plan can say so."""
    if not snapshot.series_gaps:
        return []
    last = {k: LastDone(*v) for k, v in snapshot.series_last.items()}
    return closer(list(snapshot.items), snapshot.series_gaps, last, first_starts(blocks))


def closer_notices(snapshot: Snapshot, blocks: list[PlannedBlock], found: list[Closer]) -> list[str]:
    """One line per repeat: 'Laundry on Sun Nov 15 at 9:30pm: 5.6 days after the one before, closer than the 7 days
    you asked, so it isn't late', and how many more are closer ('and 11 more like it') rather than a line each."""
    tz = snapshot.settings["time"].timezone
    titles = {i.id: i.title for i in snapshot.items}
    starts = first_starts(blocks)
    by_series: dict[int, list[Closer]] = {}
    for c in found:
        by_series.setdefault(c.series_id, []).append(c)
    out = []
    for times in by_series.values():
        first = min(times, key=lambda c: starts[c.item_id])
        when = to_local(starts[first.item_id], tz)
        more = f"; {len(times) - 1} more of them are closer too" if len(times) > 1 else ""
        out.append(f"{titles[first.item_id]} on {day_words(when)} at {clock_time(when)}: {closer_words(first)}{more}")
    return out


def pace_days(snapshot: Snapshot, problem: Problem) -> dict[str, str]:
    settings = snapshot.settings
    out = {}
    for day in problem.grid.day_date:
        dials = dials_on(
            day, list(snapshot.pace_periods), settings["paces"], settings["pace"].default, settings["pace"].weekly
        )
        out[day.isoformat()] = pace_label(dials, settings["paces"])
    return out


def pace_notices(snapshot: Snapshot, problem: Problem, blocks: list[PlannedBlock]) -> list[str]:
    """Days off the default pace where hard deadlines force more work than the day's dialled-down load limit."""
    threshold = next((r.p.threshold for r in problem.rules if r.type == "daily_load"), None)
    default = snapshot.settings["pace"].default
    labels = pace_days(snapshot, problem)
    out = []
    for d, day in enumerate(problem.grid.day_date):
        if threshold is None or labels[day.isoformat()] == default:
            continue
        scales: DayScales = problem.scales[d]
        limit = threshold * scales.daily_load_threshold * UNIT_MIN / 60
        hard = [b for b in blocks if day_index(problem, b) == d and item_of(problem, b).firmness == "hard"]
        hours = sum(b.end_utc - b.start_utc for b in hard) / 60
        if hours > limit:
            due = sorted({item_of(problem, b).title for b in hard})
            out.append(
                f"{labels[day.isoformat()]} pace can't keep {day:%a} under {limit:.1f} h: "
                f"{' and '.join(due)} {'is' if len(due) == 1 else 'are'} due"
            )
    return out


def item_of(problem: Problem, block: PlannedBlock) -> Any:
    return problem.items[key_of(block.item_id)]


def day_index(problem: Problem, block: PlannedBlock) -> int:
    return problem.grid.slots[problem.grid.slot_at(block.start_utc)].day


def goal_done(snapshot: Snapshot, problem: Problem) -> dict[int, int]:
    """Minutes done of each weekly goal (a target's week) as the plan counts them (planner/prepare.progress_minutes)."""
    from friday.planner.prepare import progress_minutes  # noqa: PLC0415 (prepare builds what this assembles)

    done, _ = progress_minutes(snapshot)
    return {id_of(k): done.get(id_of(k), 0) for k, item in problem.items.items() if item.amount == "target"}
