"""Answers computed from the current state and plan: now, fits, why-not, triage, weight previews (DESIGN §14, §16)."""

import dataclasses
import hashlib
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np

from friday.api.types import BlockOut, ChangeOut, LateChange
from friday.core.another import by_another
from friday.core.calendars import fallback_level, rating_key
from friday.core.dates import day_words
from friday.core.items import Item
from friday.core.settings import minutes_of
from friday.core.time import UNIT_MIN, clock_time, format_local, format_utc, parse_utc, planning_date, to_local, to_utc
from friday.engine.allocator import Allocation, allocate
from friday.engine.compile import compile_problem
from friday.engine.executor import ExecutorInput, Now, NowSettings, now, safe_items
from friday.engine.explain import WhyNot, why_not
from friday.engine.kernel import init_state, new_state
from friday.engine.moves import chunk_around
from friday.engine.problem import Plan, Problem
from friday.engine.prune import demote_locks
from friday.planner.assemble import AssembledPlan
from friday.planner.build import BuildInput, build_problem, cap_hours_on, expires, key_of, sleep_on
from friday.planner.build import held as slots_of
from friday.planner.contradictions import twins
from friday.planner.holds import all_given
from friday.planner.inputs import allocator_input, executor_input, now_settings
from friday.planner.learning import learnable
from friday.planner.made import made
from friday.planner.prepare import build_input, day_of
from friday.planner.service import quick_late, with_pins_preferred
from friday.planner.snapshot import WIN, BlockRow, Snapshot, due_of, picked
from friday.planner.solve import prepared_problem

MAX_TRIAGE_ACTIONS = 12  # each is a quick replan of its own
MAX_SKIPS = 4  # events offered to skip, least important first


@dataclass
class Current:
    inp: BuildInput
    problem: Problem
    plan: Plan  # the saved plan's future blocks, as slots of this problem
    executor: ExecutorInput


def current(snapshot: Snapshot) -> Current:
    inp = build_input(snapshot)
    problem = build_problem(inp)
    grid = problem.grid
    plan: dict[str, list[int]] = {k: [] for k in problem.items}
    for block in snapshot.plan_blocks:
        key = key_of(block.item_id)
        if key in plan:
            plan[key].extend(slots_of(grid, block.start_utc, block.end_utc))
    return Current(inp, problem, {k: tuple(sorted(set(v))) for k, v in plan.items()}, executor_input(inp, problem))


def now_view(snapshot: Snapshot) -> tuple[Current, Now]:
    state = current(snapshot)
    timer_key = key_of(snapshot.timer[0]) if snapshot.timer else None
    return state, now(state.problem, state.plan, state.executor, now_settings(snapshot.settings), timer_key)


def fits_view(snapshot: Snapshot, minutes: int | None, at: int | None = None) -> tuple[Current, list]:
    """What fits a gap of so many minutes, now or from the minute `at` on; of one that has begun, what's left of it (24
    Dec, the audit: at 10:07 nothing fitted 10 to 11, "without something going late")."""
    state, shown = now_view(snapshot)
    gap = minutes if minutes is not None else shown.gap_minutes
    if at is not None and at < snapshot.now_utc:
        gap, at = gap - (snapshot.now_utc - at), None
    settings: NowSettings = now_settings(snapshot.settings)
    found = [w for w in safe_items(state.problem, state.plan, state.executor, gap, at) if w.chunk_minutes <= gap]
    return state, found[: settings.swap_count * 3]


class UnderWay(ValueError):
    """The block has begun and the plan holds nothing of it ahead: it counts as being done."""


def why_not_view(
    snapshot: Snapshot, item_id: int, start_utc: int, new_start_utc: int | None, end_utc: int | None = None
) -> tuple[WhyNot, int | None, int | None]:
    """The relocation answer, and where the block was tried, from and until, in UTC minutes. `end_utc`: where the
    block ends; one under way (begun before now) is what's left of it ahead, as the plan holds it."""
    state = current(snapshot)
    # A lock the plan doesn't keep is one the planner couldn't keep and made a preferred pin (engine/construct.py):
    # as such here too, so its time is free as it is in the plan.
    unkept = [k for k, item in state.problem.items.items() if item.locked - set(state.plan.get(k, ()))]
    if unkept:
        demote_locks(state.problem, unkept)
    c = compile_problem(state.problem)
    owner = c.owner_from_plan(state.plan)
    grid = state.problem.grid
    key = key_of(item_id)
    slot = grid.slot_at(start_utc)
    if start_utc < grid.now and end_utc is not None:
        # Under way: the plan begins at the next quarter hour, so the block's start isn't in it (17 Nov: Try elsewhere
        # on the block you were in said "Nowhere else is better" over a refused query)
        ahead = [s for s in slots_of(grid, grid.now, end_utc) if owner[s] >= 0 and c.keys[owner[s]] == key]
        if not ahead:
            raise UnderWay(f"T{item_id} is under way with nothing of it left ahead")
        slot = ahead[0]
    if slot < 0 or owner[slot] < 0 or c.keys[owner[slot]] != key:
        raise ValueError(f"T{item_id} has no block at that time in the current plan")
    target = grid.slot_at(new_start_utc) if new_start_utc is not None else None
    if target is not None and target < 0:
        raise ValueError("that start is outside the planning horizon")
    answer = why_not(c, owner, slot, target)
    if answer.start is None:
        return answer, None, None
    st = new_state(c.m)
    init_state(c.m, st, owner)
    a, b = chunk_around(c.m, st, slot)
    units, e = int(c.m.units[a : b + 1].sum()), answer.start
    # A quarter hour in a half-hour slot is a quarter hour wherever it goes (planner/assemble.py coarse_overshoot).
    spare = max(0, int(grid.end[b]) - end_utc) if end_utc is not None and end_utc > int(grid.start[b]) else 0
    while units > int(c.m.units[e]) and e + 1 < grid.S:
        units -= int(c.m.units[e])
        e += 1
    return answer, int(grid.start[answer.start]), int(grid.end[e]) - spare


def preview_weights(
    snapshot: Snapshot, weights: dict[str, float], off: list[str], rules_instead: tuple | None = None
) -> AssembledPlan:
    """A warm run with changed weights, rules switched off or another rules list; nothing is saved."""
    rules = [
        r.model_copy(update={"weight": weights.get(r.name, r.weight)})
        for r in (snapshot.settings["rules"] if rules_instead is None else rules_instead)
        if r.name not in off
    ]
    changed = dataclasses.replace(snapshot, settings=snapshot.settings | {"rules": tuple(rules)})
    return made(changed, warm=True)


WAY_TRIES = 6  # seeds tried for two ways unlike your plan and each other


Way = tuple[dict[str, float], int, AssembledPlan]  # the rules' factors, the seed, the plan


def other_ways(snapshot: Snapshot, n: int = 2, tries: int = WAY_TRIES) -> list[Way]:
    """Other ways to plan the same work (personal's options): each a plan made from scratch with the
    learnable rules weighed differently (×e^N(0, 1)) and another search seed, kept when its blocks differ from the plan
    you have and from the ways already found. Picking one plans with those weights afresh, so it comes out the same."""
    seen = {signature(yours_ahead(snapshot))}
    out = []
    for seed in range(1, tries + 1):
        factors, plan = other_way(snapshot, seed)
        if signature(plan.blocks) in seen:
            continue
        seen.add(signature(plan.blocks))
        out.append((factors, seed, plan))
        if len(out) == n:
            break
    return out


def other_way(snapshot: Snapshot, seed: int) -> tuple[dict[str, float], AssembledPlan]:
    """The way made with one seed: about half a minute on a full term, so the app asks for one at a time and shows
    each as it comes (6 Nov: "it just says the same static thing for over 20 seconds")."""
    rng = np.random.default_rng(seed)
    factors = {r: round(float(np.exp(rng.normal(0, 1.0))), 3) for r in learnable(snapshot.settings)}
    # Made afresh on purpose (`cold_once`): the plan you have doesn't stand against it, or every way were yours.
    now = snapshot.weighed
    weighed = {r: now.get(r, 1.0) * factors.get(r, 1.0) for r in sorted({*now, *factors})}  # its report says so
    changed = dataclasses.replace(
        snapshot, settings=picked(snapshot.settings, factors, seed), cold_once=True, weighed=weighed
    )
    return factors, made(changed, warm=False)


def signature(blocks: Iterable[Any]) -> str:
    """Which work a plan has when, as a short text: two ways with the same one are the same way, however each cuts a
    sitting into blocks."""
    found: list[tuple[int, int, int]] = []
    for item_id, start, end in sorted((b.item_id, b.start_utc, b.end_utc) for b in blocks):
        if found and found[-1][0] == item_id and found[-1][2] == start:
            found[-1] = (item_id, found[-1][1], end)
        else:
            found.append((item_id, start, end))
    return hashlib.sha1(repr(found).encode()).hexdigest()[:16]


def yours_ahead(snapshot: Snapshot) -> list[BlockRow]:
    """Your plan from the next quarter hour on, where a way begins (24 Dec, the audit: with part of today's behind you,
    a way that was your own plan over again was offered as another)."""
    now = snapshot.now_utc + -snapshot.now_utc % UNIT_MIN
    ahead = [b for b in snapshot.plan_blocks if b.end_utc > now]
    return [dataclasses.replace(b, start_utc=max(b.start_utc, now)) for b in ahead]


CLASH_FACTOR = 20  # how much more the rule is weighed when asking what keeping it would cost
CLASH_SHARE = 0.25  # a rival counts when it loses at least this share of what the rule gains (less is search noise)
# 15 Nov (the user: "if clashes are problematic, ask in inbox about them, else, add the because"): a clash is asked
# when your answer would change the plan: the rival alone pays at least all the rule gains (less, and other rules pay
# the rest), yet less than WIN² times it (your answer weighs the winner ×WIN and the other ÷WIN, so a dearer trade
# stays as it is whatever you say); or when keeping the rule makes work late. Else Friday says why, and doesn't ask.
ASK_SHARE = 1.0
ASK_MOST = WIN * WIN
ASK_LATE_HOURS = 0.25  # keeping the rule makes work late: a quarter of an hour more past its due, or more
# 17 Nov (your screenshot, your choice): weighed 20 times over, "Spread hard work evenly" kept your work 5% more even,
# and the plan made from scratch for it happened to put CUAI HW at 1:30am: a "clash" with sleep that was the search's
# own noise. A rule clashes only when keeping it gains at least this share of what it costs in your plan.
MIN_GAIN_SHARE = 0.10


@dataclass
class Clash:
    other: str  # the rule that gives way when this one is kept
    days: list[str]  # the days (ISO dates) where they pull against each other
    because: str = ""  # "Finishing Lab 9 a day sooner splits it into 3 sittings instead of 1", from the two plans
    ask: bool = False  # a clash your answer decides (`ASK_SHARE`, `ASK_MOST`, `ASK_LATE_HOURS`): asked in the Inbox


def rule_clash(snapshot: Snapshot, name: str) -> Clash | None:
    """What a rule the plan bends is up against ("Which should win?"): plan afresh with it weighed far
    more, and see, on the days it is then kept better, which other rule is bent more. Both plans are made from
    scratch with the same seed (a warm start stays where it is), so the weight is what differs. None when keeping it
    costs no other rule: deadlines bend it, or nothing would."""
    return rule_clashes(snapshot, [name])[name]


def rule_clashes(snapshot: Snapshot, names: Iterable[str]) -> dict[str, Clash | None]:
    """`rule_clash` for each rule, your plan made once for them all."""

    def by(settings: dict[str, Any]) -> AssembledPlan:
        changed = dataclasses.replace(snapshot, settings=settings, cold_once=True)  # both from scratch, as said
        return made(changed, warm=False)

    before = by(snapshot.settings)
    out: dict[str, Clash | None] = {}
    for name in names:
        if not any(t.get(name, 0) > 0 for t in by_day(before).values()):
            out[name] = None
            continue
        out[name] = clash_of(snapshot, name, before, by(picked(snapshot.settings, {name: CLASH_FACTOR}, 0)))
    return out


def by_day(plan: AssembledPlan) -> dict[str, dict[str, int]]:
    return {d: as_yours(t) for d, t in plan.report.get("rule_totals_by_day", {}).items() if d != "other"}


def as_yours(totals: dict[str, int]) -> dict[str, int]:
    """Rule totals by your rules: a part built beside one ("late_night:past_bed", "late_night:after_midnight",
    build.sleep_first) counts as it."""
    out: dict[str, int] = {}
    for name, cost in totals.items():
        mine = name.removesuffix(":past_bed").removesuffix(":after_midnight")
        out[mine] = out.get(mine, 0) + cost
    return out


def clash_of(snapshot: Snapshot, name: str, before_plan: AssembledPlan, after_plan: AssembledPlan) -> Clash | None:
    """The rule that loses most when this one is kept, across the plan: work kept to one rule on one day often goes
    to another day, where the other rule pays (15 Nov: finishing Lab 9 sooner split it on Monday, not on its due)."""
    before, after = by_day(before_plan), by_day(after_plan)
    days = sorted(set(before) | set(after))
    gain = gain_of(before, after, name)
    if gain < MIN_GAIN_SHARE * sum(t.get(name, 0) for t in before.values()):
        return None  # kept no better than the search's noise: nothing to trade
    lost: dict[str, float] = {}
    rules = {r.name: r for r in snapshot.settings["rules"]}
    for rule in learnable(snapshot.settings):
        if rule != name and not (name in rules and rule in rules and twins(rules[name], rules[rule])):  # 30 Nov
            lost[rule] = sum(after.get(d, {}).get(rule, 0) - before.get(d, {}).get(rule, 0) for d in days)
    rival, cost = max(lost.items(), key=lambda kv: kv[1], default=("", 0.0))
    if cost <= 0 or cost < CLASH_SHARE * gain:
        return None
    where = sorted(d for d in days if after.get(d, {}).get(rival, 0) > before.get(d, {}).get(rival, 0))
    late = late_total(after_plan) - late_total(before_plan)
    ask = ASK_SHARE * gain <= cost < ASK_MOST * gain or late >= ASK_LATE_HOURS
    return Clash(rival, where, because(snapshot, name, rival, before_plan, after_plan), ask)


def gain_of(before: dict[str, dict[str, int]], after: dict[str, dict[str, int]], name: str) -> float:
    """How much less a rule costs, by day, once it's weighed CLASH_FACTOR times over: what keeping it gains."""
    later = lambda d: after.get(d, {}).get(name, 0) / CLASH_FACTOR  # noqa: E731
    return sum(t.get(name, 0) - later(d) for d, t in before.items() if t.get(name, 0) > later(d))


def late_total(plan: AssembledPlan) -> float:
    return sum(plan.report.get("late_hours", {}).values())


def because(snapshot: Snapshot, name: str, rival: str, before: AssembledPlan, after: AssembledPlan) -> str:
    """Why keeping `name` costs `rival`, from the two plans: the work whose cost under the rival went up most, and
    what happened to it ("Finishing Lab 9 a day sooner splits it into 3 sittings instead of 1")."""
    rules = {r.name: r for r in snapshot.settings["rules"]}
    paid: dict[int, int] = {}
    for sign, plan in ((-1, before), (1, after)):
        for b in plan.blocks:
            # with its parts (past bedtime, after midnight), as the clash itself was counted (23 Dec, the audit: work
            # moved past midnight wasn't named, and something else was)
            paid[b.item_id] = paid.get(b.item_id, 0) + sign * as_yours(b.cost).get(rival, 0)
    item_id = max(paid, key=lambda i: paid[i], default=None)
    items = {i.id: i for i in snapshot.items}
    if item_id is None or paid[item_id] <= 0 or item_id not in items:
        return "Keeping it means more of that rule's cost elsewhere"
    title = items[item_id].title
    was = sorted((b for b in before.blocks if b.item_id == item_id), key=lambda b: b.start_utc)
    now = sorted((b for b in after.blocks if b.item_id == item_id), key=lambda b: b.start_utc)
    lead = kept_said(rules[name].type, title, was, now, snapshot)
    return lead + " " + cost_said(rules[rival].type, "it" if title in lead else title, was, now, snapshot)


Blocks = list[Any]  # one item's blocks in a plan, earliest first


def day_of_block(snapshot: Snapshot, minutes: int) -> date:
    time = snapshot.settings["time"]
    return planning_date(minutes, time.timezone, minutes_of(time.day_start))


def day_name(day: date, today: date) -> str:
    return f"{day:%a}" if (day - today).days < 7 else day_words(day)


def day_said(snapshot: Snapshot, day: date) -> str:
    return day_name(day, day_of_block(snapshot, snapshot.now_utc))


def few_days(days: list[date], today: date) -> str:
    """Up to three days by name; more, how many and from when to when (30 Nov, a tester: the clash's reason "spits a
    lot of dates at you": "moves finals prep to Wed, Thu, Sun Dec 6, Mon Dec 7, Tue Dec 8, Wed Dec 9 and Thu Dec
    10")."""
    days = sorted(set(days))
    if len(days) > 3:
        return f"{len(days)} days from {day_name(days[0], today)} to {day_name(days[-1], today)}"
    names = [day_name(d, today) for d in days]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def days_said(snapshot: Snapshot, blocks: Blocks) -> str:
    days = [day_of_block(snapshot, b.start_utc) for b in blocks]
    return few_days(days, day_of_block(snapshot, snapshot.now_utc))


def sittings(n: int) -> str:
    return "1 sitting" if n == 1 else f"{n} sittings"


def kept_said(kind: str, title: str, was: Blocks, now: Blocks, snapshot: Snapshot) -> str:
    """What keeping the rule does to that work, where the plans show it; else "Keeping it"."""
    if kind == "finish_early" and was and now:
        sooner = (day_of_block(snapshot, was[-1].end_utc - 1) - day_of_block(snapshot, now[-1].end_utc - 1)).days
        if sooner > 0:
            return f"Finishing {title} {'a day' if sooner == 1 else f'{sooner} days'} sooner"
    if kind == "chunk_cost" and now and len(now) < len(was):
        return f"Doing {title} in {sittings(len(now))} instead of {len(was)}"
    if kind == "deep_run" and was and now:
        longest, longest_was = (max(b.end_utc - b.start_utc for b in blocks) for blocks in (now, was))
        if longest < longest_was:
            return f"Keeping {title} to {span(longest)} at a time"
    if kind == "late_night" and was and now and max(b.end_utc for b in now) < max(b.end_utc for b in was):
        return (
            f"Ending {title} by {clock_time(to_local(max(b.end_utc for b in now), snapshot.settings['time'].timezone))}"
        )
    return KEPT.get(kind, "Keeping it")


# What keeping a rule does, for the kinds whose plans don't say it in numbers (17 Nov: "Keeping it moves CUAI HW to
# 1:30am" didn't say why): the card names both sides, what the rule gains and what the other pays.
KEPT = {
    "even_load": "Spreading your work more evenly",
    "spread": "Spreading each task over more days",
    "energy": "Putting hard work at your sharpest hours",
    "cluster": "Keeping each task's sittings on fewer days",
    "same_course": "Keeping one course's work together",
    "window": "Keeping work in the hours you set",
    "close_to_due": "Doing prep closer to its exam",
}


def cost_said(kind: str, it: str, was: Blocks, now: Blocks, snapshot: Snapshot) -> str:
    """What the other rule loses on that work: more sittings, a later finish, a longer sitting, a later night, or
    else the days or the time it moves to."""
    tz = snapshot.settings["time"].timezone
    if kind == "chunk_cost" and len(now) > len(was):
        return f"splits {it} into {len(now)} sittings instead of {len(was)}" if was else f"splits {it} into {len(now)}"
    if kind == "finish_early" and was and now:
        later, earlier = day_of_block(snapshot, now[-1].end_utc - 1), day_of_block(snapshot, was[-1].end_utc - 1)
        if later > earlier:
            return f"finishes {it} on {day_said(snapshot, later)} instead of {day_said(snapshot, earlier)}"
    if kind == "deep_run" and was and now:
        longest, longest_was = (max(b.end_utc - b.start_utc for b in blocks) for blocks in (now, was))
        if longest > longest_was:
            return f"makes a sitting of {it} {span(longest)} long instead of {span(longest_was)}"
    if kind == "late_night" and was and now:
        end, end_was = (clock_time(to_local(max(b.end_utc for b in blocks), tz)) for blocks in (now, was))
        if max(b.end_utc for b in now) > max(b.end_utc for b in was):
            return f"keeps you on {it} until {end} instead of {end_was}"
    if kind == "sleep_min" and now and was:
        moved = cost_said("", it, was, now, snapshot)
        return f"{moved}, into your sleep" if moved.startswith(("moves", "plans")) else moved
    if not now:
        return f"leaves {it} out of the plan"
    if not was:
        return f"plans {it} on {days_said(snapshot, now)}"
    if days_said(snapshot, now) != days_said(snapshot, was):
        return f"moves {it} to {days_said(snapshot, now)} from {days_said(snapshot, was)}"
    first_now, first_was = clock_time(to_local(now[0].start_utc, tz)), clock_time(to_local(was[0].start_utc, tz))
    if first_now != first_was:
        return f"moves {it} to {first_now} from {first_was}"
    # the same first start, the rest changed: said as its times (17 Nov, a client's Inbox: "moves Prep: CHEM 2090
    # Prelim 3 to 10:15am from 10:15am")
    return f"plans {it} {times_said(now, tz)} instead of {times_said(was, tz)}"


def times_said(blocks: Blocks, tz: str) -> str:
    """ "10:15am–12:15pm", "10:15am–11:15am and 2pm–3pm": a day's sittings by their times, in your clock."""
    spans = [f"{clock_time(to_local(b.start_utc, tz))}–{clock_time(to_local(b.end_utc, tz))}" for b in blocks]
    return spans[0] if len(spans) == 1 else ", ".join(spans[:-1]) + " and " + spans[-1]


def span(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest} min" if hours and rest else f"{hours} h" if hours else f"{rest} min"


Step = tuple[str, dict[str, Any]]  # a registry command and its input; times as UTC minutes under `*_utc` keys


@dataclass
class TriageOption:
    action: str
    steps: list[Step]  # applying the option runs these commands in order
    hours_saved: float
    side_effects: list[str]
    skip_title: str | None = None  # an event offered to skip: "I'm going" stops offering it


def triage(
    snapshot: Snapshot,
    ratings: Mapping[str, Mapping[str, str]] | None = None,
    going: frozenset[str] = frozenset(),
    did: Mapping[str, str] | None = None,
) -> tuple[dict[int, float], list[TriageOption]]:
    """Ways to make late hard work less late, each tested with a quick replan (§16): m16's, and events you could skip
    (personal's), rated by how much they need attending; `going` are titles you said you go to."""
    inp = build_input(snapshot)
    _, late = quick_late(inp, with_fallback=False)
    if not late:
        return {}, []
    before = sum(late.values())
    options = []
    candidates = candidate_actions(snapshot, inp, late)[:MAX_TRIAGE_ACTIONS]
    by_id = {i.id: i for i in snapshot.items}
    # Work that's pointless once late (an exam's prep) can't be helped by a later due: then events you said you're
    # going to are offered too, saying so (19 Nov, a user: "it could tell me to skip engineering seminar which is
    # currently marked as 'im going'"); for other work "I'm going" still stops offering them.
    pointless = any(k in by_id and expires(by_id[k], snapshot.settings) for k in late)
    candidates += skip_actions(snapshot, late, ratings or {}, going, offer_going=pointless, did=did or {})
    for action, steps, change, effects, *rest in candidates:
        _, after = quick_late(change(inp), with_fallback=False)
        saved = round(before - sum(after.values()), 2)
        if saved > 0 and steps:
            options.append(TriageOption(action, steps, saved, effects, rest[0] if rest else None))
    return late, sorted(options, key=lambda o: -o.hours_saved)


def room_until(snapshot: Snapshot, due: int | None) -> int:
    """Until when giving something up can help work due then: its due, or a day from now once that's past."""
    return due if due is not None and due > snapshot.now_utc else snapshot.now_utc + 1440


def help_until(snapshot: Snapshot, late: Iterable[int]) -> int | None:
    """Until when an event given up can help this late work; None when none of it has a due."""
    dues = [due_of(snapshot, i) for i in snapshot.items if i.id in late]
    return max((room_until(snapshot, due) for due in dues if due is not None), default=None)


def later_due(snapshot: Snapshot, due: int, days: int) -> tuple[int, date]:
    """A due so many days later, and the date it falls on: from today once it's past (23 Dec, the audit: work overdue
    since Saturday was offered Sunday, on Monday), and at its own time of day, a clock change between or not."""
    tz = snapshot.settings["time"].timezone
    at, today = to_local(due, tz), to_local(snapshot.now_utc, tz).date()
    day = max(at.date(), today) + timedelta(days=days)
    return to_utc(datetime.combine(day, at.time()), tz), day


def skip_actions(
    snapshot: Snapshot,
    late: dict[int, float],
    ratings: Mapping[str, Mapping[str, str]],
    going: frozenset[str],
    offer_going: bool = False,
    did: Mapping[str, str] | None = None,
) -> list[tuple]:
    """Events before the latest late due that aren't required, least important first, then the longest: skipping one
    keeps it on your calendar and only stops it blocking time. Events you said you're going to only with
    `offer_going` (late work that's pointless once late), after the rest, saying so."""
    until = help_until(snapshot, late)
    if until is None:
        return []
    rank = {"optional": 0, "likely": 1}
    found, given = [], all_given(snapshot.items, snapshot.pins)
    for event in snapshot.items:
        if event.when != "fixed" or not event.blocks_time or event.status != "todo" or not event.start_utc:
            continue
        if event.id in given:
            continue  # all of its time is a to-do's of yours already
        if event.id in snapshot.hidden:
            continue  # a calendar you hid isn't offered to skip: it isn't named (planner/hidden.py)
        start, end = parse_utc(event.start_utc), parse_utc(event.end_utc or event.start_utc)
        said_going = rating_key(event.title) in going
        if not snapshot.now_utc <= start < until or (said_going and not offer_going):
            continue
        level = (ratings.get(rating_key(event.title)) or {}).get("level") or fallback_level(event.title)
        if rating_key(event.title) in (did or {}):  # one you've worked through or skipped: first (30 Nov)
            found.append((-1, -(end - start), start, event))
        elif level in rank:
            found.append((rank[level] + (2 if said_going else 0), -(end - start), start, event))
    out = []
    for _, _, start, event in sorted(found, key=lambda f: f[:3])[:MAX_SKIPS]:
        reason = (ratings.get(rating_key(event.title)) or {}).get("reason")
        tz = snapshot.settings["time"].timezone
        local = to_local(start, tz)
        # Its date too a week or more out (23 Dec, the audit: three weeks of one club all read "Skip Poker club (Wed
        # 6pm)", and skipping one marked them all).
        when = f"{day_name(local.date(), to_local(snapshot.now_utc, tz).date())} {clock_time(local)}"
        done = (did or {}).get(rating_key(event.title))  # "through" or "skip": what you did with it before
        if done == "through":
            out.append(
                (
                    f"Work through {event.title} ({when})",
                    [("event_choice", {"id": event.id, "choice": "through"})],
                    without_blocking(event.id or 0),
                    ["You've worked through it before", "It stays on your calendar; Friday plans work in its time"],
                    event.title,
                )
            )
            continue
        out.append(
            (
                f"Skip {event.title} ({when})",
                [("edit", {"id": event.id, "blocks_time": False})],
                without_blocking(event.id or 0),
                [
                    "It stays on your calendar; Friday plans through it",
                    *(["You've skipped it before"] if done == "skip" else []),
                    *([reason] if reason else []),
                    *(["You said you're going"] if rating_key(event.title) in going else []),
                ],  # fmt: skip
                event.title,
            )
        )
    return out


def without_blocking(event_id: int) -> "Change":
    return lambda inp: dataclasses.replace(
        inp, items=[dataclasses.replace(i, blocks_time=False) if i.id == event_id else i for i in inp.items]
    )


Change = Callable[[BuildInput], BuildInput]


def candidate_actions(snapshot: Snapshot, inp: BuildInput, late: dict[int, float]) -> list[tuple]:
    by_id = {i.id: i for i in snapshot.items}
    worst = max(late, key=lambda k: late[k])
    item = by_id[worst]
    held_to = due_of(snapshot, item)
    due = room_until(snapshot, held_to)
    today = to_local(snapshot.now_utc, snapshot.settings["time"].timezone).date()
    out: list[tuple] = []
    for days in () if expires(item, snapshot.settings) else (1, 3):  # pointless once late: a later due won't help
        later, day = later_due(snapshot, held_to if held_to is not None else snapshot.now_utc, days)
        ahead = held_to is not None and held_to > snapshot.now_utc
        by = f"{days} day{'s' * (days > 1)} later" if ahead else f"to {day_name(day, today)}"
        steps = [("edit", {"id": worst, "due_utc": later})]
        out.append((f"Move {item.title}'s due {by}", steps, with_due(worst, format_utc(later)), []))
    nights = nights_before(snapshot, due)
    # an hour at a time, never more in all than the late work is long, never on a break (30 Nov, a tester: "clicked
    # 'get up an hour earlier' about 4-5 times ... The task is 2 hours long so this only should have shown up twice")
    longest = math.ceil((item.duration_units or 4) * UNIT_MIN / 60)
    out += sleep_actions(snapshot, nights, longest)
    out += break_hours(snapshot, nights)
    # The locks still ahead, on work still to do (23 Dec, the audit: every lock ever made was there, and once one was on
    # a to-do since done, applying was refused). An event's hold (a negative id, planner/holds.py) is let go as one.
    todo = {i.id for i in snapshot.items if i.status == "todo"}
    locks = [p for p in snapshot.pins if p.kind == "locked" and p.end_utc > snapshot.now_utc and p.item_id in todo]
    if locks:
        steps = [
            ("pin", {"id": p.item_id, "start_utc": p.start_utc, "end_utc": p.end_utc, "kind": "preferred"})
            for p in locks
            if p.id > 0
        ]
        if holds := [p.id for p in locks if p.id < 0]:
            steps.append(("resolve", {"unlock_pin_ids": holds}))
        change = with_pins_preferred({p.id for p in locks})
        out.append(("Make locked blocks preferred", steps, change, ["Pinned blocks may move"]))
    elastic = [i for i in competitors(snapshot, item, due) if i.amount == "elastic" and i.min_units is not None]
    if elastic:
        steps = [("edit", {"id": i.id, "ideal_min": i.min_units * 15, "max_min": i.min_units * 15}) for i in elastic]
        out.append(
            (
                "Shorten meals and routines to their minimum",
                steps,
                at_minimum({i.id for i in elastic}),
                ["Shorter meals"],
            )
        )
    # other work giving way comes last: what changes the day itself is tried first, and only so many are tried
    # (MAX_TRIAGE_ACTIONS: the new options of 20 Nov had pushed "Make locked blocks preferred" past it)
    # The late work's own project isn't one of them: without it the step is as late, its due gone with the project.
    above = projects_of(snapshot, item)
    for other in [c for c in competitors(snapshot, item, due) if c.id not in above][:3]:
        steps: list[Step] = [("drop", {"id": other.id})]
        gone = without_items(dropped_with(snapshot, other))
        out.append((f"Drop {other.title}", steps, gone, [f"{other.title} won't be done"]))
        # or let it wait a day, if it's due before the late work and a day later still helps it (20 Nov, your answer:
        # "making another event late")
        if other.due_utc and parse_utc(other.due_utc) <= due and not expires(other, snapshot.settings):
            its_due, _ = later_due(snapshot, parse_utc(other.due_utc), 1)
            out.append(
                (
                    f"Give {other.title} one more day",
                    [("edit", {"id": other.id, "due_utc": its_due})],
                    with_due(other.id or 0, format_utc(its_due)),
                    [f"{other.title} due a day later"],
                )
            )
    return out


def competitors(snapshot: Snapshot, late_item: Item, due: int) -> list[Item]:
    """Lower-importance flexible work that could use the same time before the due."""
    found = [
        i
        for i in snapshot.items
        if i.status == "todo"
        and i.when != "fixed"
        and i.id != late_item.id
        and i.importance < late_item.importance
        and (i.release_utc is None or parse_utc(i.release_utc) < due)
    ]
    return sorted(found, key=lambda i: (i.importance, i.id or 0))


def projects_of(snapshot: Snapshot, item: Item) -> set[int]:
    """The projects a step is part of, all the way up."""
    by_id, out = {i.id: i for i in snapshot.items}, set()
    while item.parent_id is not None and item.parent_id in by_id and item.parent_id not in out:
        out.add(item.parent_id)
        item = by_id[item.parent_id]
    return out


def dropped_with(snapshot: Snapshot, item: Item) -> set[int | None]:
    """What goes when a to-do is dropped: itself, and a project's open steps, all the way down, as `drop` has it (24
    Dec, the audit: the offer was worked out with the project's steps still planned, and as late)."""
    gone: set[int | None] = {item.id}
    while more := {i.id for i in snapshot.items if i.parent_id in gone and i.status == "todo"} - gone:
        gone |= more
    return gone


def without_items(gone: set[int | None]) -> Change:
    return lambda inp: dataclasses.replace(inp, items=[i for i in inp.items if i.id not in gone])


def with_due(item_id: int, due: str) -> Change:
    """The due moved, as `edit` saves it: a to-do with no deadline of its own gets one (23 Dec, the audit: a project
    step was tried without, stopped counting as late, and the option that made it later was the best of them)."""

    def moved(item: Item) -> Item:
        firmness = "hard" if item.firmness == "none" and item.amount == "fixed" else item.firmness
        return dataclasses.replace(item, due_utc=due, firmness=firmness)

    def change(inp: BuildInput) -> BuildInput:
        return dataclasses.replace(inp, items=[moved(i) if i.id == item_id else i for i in inp.items])

    return change


def nights_before(snapshot: Snapshot, due: int) -> list[date]:
    first, last = day_of(snapshot, snapshot.now_utc), day_of(snapshot, due)
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def sleep_actions(snapshot: Snapshot, nights: list[date], most_hours: int = 24) -> list[tuple]:
    """An hour more awake: up an hour later tonight, or up an hour earlier tomorrow, each tried like any option (20 Nov,
    a user's notes: "friday is not actually suggesting that I sleep later"; your answer: "going to sleep later/waking
    up earlier"). Tonight is the first night before the due; tomorrow, the morning after it."""
    if not nights:
        return []
    tonight, tomorrow = nights[0], nights[0] + timedelta(days=1)
    settings, day_start = snapshot.settings, minutes_of(snapshot.settings["time"].day_start)
    bed = minutes_of(sleep_on(settings, snapshot.day_overrides, tonight).bedtime)
    wake = minutes_of(sleep_on(settings, snapshot.day_overrides, tomorrow).wake)
    # how far tonight and tomorrow have moved already, from your usual times: less than none when moved the other way
    # (24 Dec, the audit: up an hour later than usual counted as 23 hours earlier, so an earlier one was never offered)
    later_by = apart(minutes_of(sleep_on(settings, {}, tonight).bedtime), bed)
    earlier_by = apart(wake, minutes_of(sleep_on(settings, {}, tomorrow).wake))
    away = {d for v in snapshot.vacations for d in (tonight, tomorrow) if v.covers(d)}  # a break keeps no sleep times
    later = (bed + 60) % 1440
    earlier = (wake - 60) % 1440
    out: list[tuple] = []
    if tonight not in away and later_by + 60 <= most_hours * 60 and (later < day_start or bed >= day_start + 60):
        at = f"{later // 60:02d}:{later % 60:02d}"
        out.append(
            (
                f"Stay up an hour later tonight, until {clock_time(at)}",
                [("day_override", {"date": tonight.isoformat(), "bedtime": at})],
                with_sleep(tonight, bedtime=at),
                ["An hour less sleep tonight"],
            )
        )
    if tomorrow not in away and earlier_by + 60 <= most_hours * 60 and earlier >= day_start:
        at = f"{earlier // 60:02d}:{earlier % 60:02d}"
        out.append(
            (
                f"Get up an hour earlier tomorrow, at {clock_time(at)}",
                [("day_override", {"date": tomorrow.isoformat(), "wake": at})],
                with_sleep(tomorrow, wake=at),
                ["An hour less sleep tonight"],
            )
        )
    return out


def apart(since: int, until: int) -> int:
    """Minutes from one time of day to another, the shorter way round: less than none when it's before."""
    return (until - since + 720) % 1440 - 720


def hours_said(hours: float) -> str:
    return f"{round(hours, 2):g} h"


def break_hours(snapshot: Snapshot, days: list[date]) -> list[tuple]:
    """On a Light break, an hour more of work on one of its days before the due (30 Nov, a tester: "if I plan to only
    work 4 hours a day over break, I could exceed that 4 hours for one day if smth is going to be late"; your answer:
    an hour more each time it's picked): never past your usual day's most, and never on an Off day."""
    out: list[tuple] = []
    for day in days:
        vacation = next((v for v in snapshot.vacations if v.covers(day)), None)
        if vacation is None or vacation.mode != "light":
            continue
        extra = snapshot.day_overrides.get(day, {}).get("break_extra_min") or 0
        usual = cap_hours_on(snapshot.settings, snapshot.day_overrides, day)
        now = min(usual, vacation.work_min / 60 + extra / 60)
        if now + 1 > usual:
            continue
        said = day_said(snapshot, day)
        out.append(
            (
                f"Work an hour more on {said} ({hours_said(now + 1)} instead of {hours_said(now)})",
                [("day_override", {"date": day.isoformat(), "break_extra_min": extra + 60})],
                with_cap(day, now + 1),
                [f"{said}: {hours_said(now + 1)} of work on your break"],
            )
        )
        if len(out) == 3:
            break
    return out


def with_cap(day: date, hours: float) -> Change:
    def change(inp: BuildInput) -> BuildInput:
        return dataclasses.replace(
            inp, day_overrides=dict(inp.day_overrides) | {day: {**inp.day_overrides.get(day, {}), "cap_hours": hours}}
        )

    return change


def with_sleep(day: date, **times: str) -> Change:
    def change(inp: BuildInput) -> BuildInput:
        return dataclasses.replace(
            inp, day_overrides=dict(inp.day_overrides) | {day: {**inp.day_overrides.get(day, {}), **times}}
        )

    return change


def at_minimum(item_ids: set[int | None]) -> Change:
    def change(inp: BuildInput) -> BuildInput:
        return dataclasses.replace(
            inp,
            items=[
                dataclasses.replace(i, ideal_units=i.min_units, max_units=i.min_units) if i.id in item_ids else i
                for i in inp.items
            ],
        )

    return change


MAX_LIGHTEN = 6  # options offered to lighten a week or a day, the most hours first
LIGHTEN_SLACK_MIN = 1440  # work offered to start later is due at least a day after the days it leaves


@dataclass
class LightenOption:
    action: str
    steps: list[Step]  # applying the option runs these commands in order
    hours_moved: float  # the hours it takes out of those days
    side_effects: list[str]


@by_another
def lighten(snapshot: Snapshot, first: date, days: int) -> list[LightenOption]:
    """Ways to plan less in `days` days from `first` when they hold more than your usual (15 Nov: a client's Load
    ahead said a week held 1 h more than they could do, and its button opened what gives when work is late, which said
    everything fits). Each is flexible work planned in those days that is due well after them (or never), started the
    day after them instead: its hours there go to the days that follow, where the allocator has room. Each is tried
    on a copy of your plan, and one that would make anything late, or later, isn't offered."""
    inp, problem, allocation = prepared_problem(snapshot)
    alloc_days = allocator_input(inp, problem).days
    index = {d.date: n for n, d in enumerate(alloc_days)}
    after = first + timedelta(days=days)
    if after not in index:
        return []  # past what the allocator plans
    until = alloc_days[index[after]].start_utc
    moved = hours_between(snapshot, problem, allocation, alloc_days, first, after)
    timed = snapshot.timer[0] if snapshot.timer else None
    pinned = {p.item_id for p in snapshot.pins}
    candidates = [
        i
        for i in snapshot.items
        if i.id in moved
        and i.status == "todo"
        and i.when != "fixed"
        and i.amount == "fixed"
        and i.id != timed
        and i.id not in pinned
        and ((due := due_of(snapshot, i)) is None or due >= until + LIGHTEN_SLACK_MIN)
    ]
    candidates.sort(key=lambda i: (-moved[i.id or 0], i.id or 0))
    _, late = quick_late(inp, with_fallback=False)
    over = sum(allocation.over.values())
    options = []
    for item in candidates:
        changed = with_release(item.id or 0, format_utc(until))(inp)
        _, late_after = quick_late(changed, with_fallback=False)
        problem_after = build_problem(changed)
        allocation_after = allocate(allocator_input(changed, problem_after))
        if sum(late_after.values()) > sum(late.values()) + 0.05 or sum(allocation_after.over.values()) > over + 0.5:
            continue
        units = allocation_after.units.get(key_of(item.id or 0), [])
        effects = [landing(units, alloc_days, index[after], days)]
        if (held_to := due_of(snapshot, item)) is not None:  # a step's is its project's (24 Dec, the audit)
            by = to_local(held_to, snapshot.settings["time"].timezone)
            effects.append(f"Still done by its due, {by:%a} {by.day}")
        start = alloc_days[index[after]].date
        options.append(
            LightenOption(
                f"Start {item.title} on {start:%a} {start.day}",
                [("edit", {"id": item.id, "release_utc": until})],
                round(moved[item.id or 0], 1),
                [e for e in effects if e],
            )
        )
        if len(options) == MAX_LIGHTEN:
            break
    return options


def hours_between(
    snapshot: Snapshot, problem: Problem, allocation: Allocation, alloc_days: list, first: date, after: date
) -> dict[int, float]:
    """Each item's hours still ahead from `first` up to `after`, as the load ahead counts them: the plan's blocks inside
    the horizon, the allocator's forecast past it. Hours gone by can't be moved (24 Dec, the audit: at 5pm the morning's
    three were offered as moved)."""
    horizon = problem.grid.slots[-1].date
    out: dict[int, float] = {}
    for block in snapshot.plan_blocks:
        ahead = block.end_utc - max(block.start_utc, snapshot.now_utc)
        if first <= day_of(snapshot, block.start_utc) < after and ahead > 0:
            out[block.item_id] = out.get(block.item_id, 0.0) + ahead / 60
    for key, units in allocation.units.items():
        item_id = int(key.removeprefix("item:")) if key.startswith("item:") else None
        for n, day in enumerate(alloc_days):
            if item_id is not None and horizon < day.date and first <= day.date < after and units[n] > 0.01:
                out[item_id] = out.get(item_id, 0.0) + units[n] * UNIT_MIN / 60
    return {k: v for k, v in out.items() if v >= 0.25}


def landing(units: list[float], alloc_days: list, start: int, days: int) -> str:
    """Where most of the work goes instead: the week (or the day, when lightening a day) after."""
    later = [(n, u) for n, u in enumerate(units) if n >= start and u > 0.01]
    if not later:
        return ""
    groups: dict[int, float] = {}
    for n, u in later:
        groups[(n - start) // days] = groups.get((n - start) // days, 0.0) + u
    best = alloc_days[start + max(groups, key=lambda g: groups[g]) * days].date
    return (
        f"Most of it goes to the week of {best:%a} {best.day}"
        if days == 7
        else f"Most of it goes to {best:%a} {best.day}"
    )


def with_release(item_id: int, release: str) -> Change:
    def change(inp: BuildInput) -> BuildInput:
        return dataclasses.replace(
            inp, items=[dataclasses.replace(i, release_utc=release) if i.id == item_id else i for i in inp.items]
        )

    return change


def change_list(
    report: dict[str, Any],
    before: dict[str, int],
    tz: str,
    title: Callable[[int], str],
    late_before: dict[Any, float] | None = None,
) -> ChangeOut:
    """A plan report's change list in local time, with titles; `late_before`, a preview's lateness without the
    change, so it can say only what the change makes later."""
    changes = report.get("changes", {})

    def local(stored: str) -> str:
        return format_local(to_local(parse_utc(stored), tz))

    def blocks(entries: list[dict[str, Any]], side: str) -> list[BlockOut]:
        return [
            BlockOut(
                key=f"T{e['item_id']}@{local(a)}",
                item_id=e["item_id"],
                title=title(e["item_id"]),
                start=local(a),
                end=local(b),
            )
            for e in entries
            for a, b in e[side]
        ]

    moved = [
        {
            "item_id": e["item_id"],
            "title": title(e["item_id"]),
            "before": [[local(a), local(b)] for a, b in e["before"]],
            "after": [[local(a), local(b)] for a, b in e["after"]],
        }
        for e in changes.get("moved", [])
    ]
    was = None if late_before is None else {int(k): v for k, v in late_before.items()}
    return ChangeOut(
        added=blocks(changes.get("added", []), "after"),
        moved=moved,
        removed=blocks(changes.get("removed", []), "before"),
        inputs=changes.get("inputs", []),
        rule_totals_before=before,
        rule_totals_after=report.get("rule_totals", {}),
        notices=report.get("notices", []) + report.get("pace_notices", []),
        late_hours=by_title(report.get("late_hours", {}), title),
        late_hours_before=None if late_before is None else by_title(late_before, title),
        # item by item: two projects' "Prep" are two (23 Dec, the audit: the maps above add a name's up)
        late=[
            LateChange(
                item_id=int(k),
                title=title(int(k)),
                hours=v,
                before=None if was is None else was.get(int(k), 0),
            )
            for k, v in report.get("late_hours", {}).items()
        ],
    )


def by_title(late: Mapping[Any, float], title: Callable[[int], str]) -> dict[str, float]:
    """Late hours by title, those of one title together (23 Dec, the audit: two weeks of one reading, each late, were
    counted as the last)."""
    out: dict[str, float] = {}
    for k, hours in late.items():
        out[title(int(k))] = out.get(title(int(k)), 0) + hours
    return out
