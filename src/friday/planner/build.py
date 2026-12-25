"""Items, pins and settings → a pruned engine Problem (DESIGN §11.2, §15.2).

`build_problem` is pure: the planner's snapshot (M5) gathers its inputs from the database.
"""

import math
import re
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any, Literal

from friday.core.guess import EXAM, course_code, same_course, subject_of, subjects
from friday.core.items import Firmness, Item, most_of
from friday.core.pace import DayScales, budget_factor
from friday.core.settings import (
    RuleSpec,
    SleepDay,
    bedtime_minutes,
    breathing_room,
    exam_focus_days,
    exam_focus_start,
    minutes_of,
)
from friday.core.steps import listed, waits_of
from friday.core.textnorm import identity_text, norm
from friday.core.time import (
    UNIT_MIN,
    WEEKDAYS,
    Grid,
    GridSpec,
    make_grid,
    night_utc,
    parse_utc,
    planning_date,
    planning_day_start_utc,
    to_local,
    wake_utc,
)
from friday.core.vacations import is_meal
from friday.engine.late_anyway import weigh_late_anyway
from friday.engine.problem import DepSpec, EngineItem, FixedOcc, Night, Problem
from friday.engine.prune import demote_unusable_locks, let_timed_work_be_short, locked_runs, prune
from friday.engine.rules import RULE_TYPES, Scope, build_rules
from friday.engine.rules.measures import still_wanted, time_began
from friday.engine.rules.prices import has_words
from friday.engine.sampler import CHAINS, SamplerConfig, threads_free
from friday.engine.scheduler import SchedulerConfig, StepBudget
from friday.engine.waits import Waits, topological
from friday.planner.free_time import as_planned
from friday.planner.late_cutoff import past_cutoff, set_cutoffs
from friday.planner.prep import PREP, itself_and_projects, open_until

# Rules the build or the job loop applies itself, not the engine's priced or walled rules: time kept around events,
# and meals Friday decides from tracking (`commands/eating.decide`).
PLANNER_RULES = frozenset({"travel", "meal_learned", "late_cutoff", "exam_focus", "even_cut"})
# Whether a meal may leave its window is the calendar's to say, not the work's: when events leave no room in it
# (dinner's 5:30-8:30 under a 6pm Zoom and a 7:30 lab), it may go up to MEAL_REACH_MIN outside, priced in the
# wellbeing stage so it stays close; with room nowhere near, it isn't asked for that day. Whether work may take a
# meal's time is yours to say: a rule ("Never skip lunch or dinner") keeps it in the deadlines stage, and the time to
# get there and back with it (`travel_kept`).
MEAL_REACH_MIN = 120
MEAL_WINDOW = {"type": "meal_window", "name": "meal_window", "weight": 1.0, "stage": "wellbeing",
               "params": {"price": 2000.0}}  # fmt: skip
# A pin holds: its time given up costs in the deadlines stage, beside lateness and far below it, so nothing but work
# that would be late moves it (27 Oct). In wellbeing, a heavy Tuesday still took two hours of a pinned evening.
PIN_HOLD = {"type": "pin_hold", "name": "pin_hold", "weight": 1.0, "stage": "deadlines", "params": {"price": 100.0}}
# A project's pace you set, felt day by day (17 Nov: "i did it and i saw no change"): a preference, so it shapes a plan
# where there's room and never makes work late or a night later (`pacing`, engine/rules/measures.py). Twice the
# strength of a rule's default, as a Finish early set on a project is.
PROJECT_PACE = {"type": "pacing", "name": "project_pace", "weight": 2.0, "stage": "preferences"}
# Room before a hard deadline for work that may take longer than Friday's guess (24 Dec, change 7: `spare_of`), twice
# the strength of finishing early's default. Not exam prep: its place is the last free time before the exam.
ROOM = {"type": "room_to_run_over", "name": "room_to_run_over", "weight": 2.0, "stage": "preferences",
        "scope": {"except_preset": ["Exam prep"]}}  # fmt: skip


def steady(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Your minimize_changes, split (29 Oct): work with a due, and pinned or timed time, held where it was as before;
    the rest of undated work's place weighed among preferences, beside soft lateness, so a reading due Sunday takes
    the evening an undated task had been given rather than going unplanned."""
    out = []
    for rule in rules:
        if rule["type"] != "minimize_changes":
            out.append(rule)
            continue
        params = rule.get("params") or {}
        out.append({**rule, "params": {**params, "which": "dated"}})
        undated = {"name": f"{rule['name']}_undated", "stage": "preferences", "params": {**params, "which": "undated"}}
        out.append({**rule, **undated})
    return out


# What splitting a weekly target costs is counted on two hours, an assignment's length, not the week's hours.
TARGET_SITTING_UNITS = 8
LONG_TERM_SCALE = 0.25  # how much Long term work counts when short-term work comes first


@dataclass(frozen=True)
class Pin:
    item_id: int
    start_utc: int
    end_utc: int
    kind: Literal["preferred", "locked"] = "locked"
    created: int = 0  # creation order; the newer of two overlapping locks wins
    want_min: int = 0  # an event's hold: this many minutes of whole slots inside the span, from the first


@dataclass(frozen=True)
class Dependency:
    item_id: int
    depends_on_id: int
    fraction: float = 1.0
    lag_min: int = 0
    # why it waits, said where it shows (4 Dec: long-term readings held by "Short term before long term" were said as a
    # project's steps): "yours" (a wait you set), "step" (a project's order), "part" (parts of a set), "short_term",
    # "spacing" (a repeat's times kept apart)
    why: str = "yours"


@dataclass(frozen=True)
class Spacing:
    """How a plan kept a repeat's times apart where the whole gap would make them late (planner/spacing.py): minutes
    each time was brought closer to the one before, and the times let go of the one before altogether. A replan works
    it out with quick trial plans and saves it with the plan; what reads the plan builds with the spacing the plan was
    made with (9 Dec: the Dock's `now` worked it out again on every call, three trial plans, 8 s on a user's week)."""

    closer: Mapping[int, int] = field(default_factory=dict)
    let_go: frozenset[int] = frozenset()

    def among(self, ids: Container[int]) -> "Spacing":
        """Only for these times: the ones still kept apart (23 Dec, the audit: a repeat's gap taken off since the plan
        was made, Now failed until the next one landed)."""
        return Spacing(
            {k: v for k, v in self.closer.items() if k in ids}, frozenset(i for i in self.let_go if i in ids)
        )

    def saved(self) -> dict[str, Any]:
        return {"closer": {str(k): v for k, v in sorted(self.closer.items())}, "let_go": sorted(self.let_go)}

    @staticmethod
    def read(saved: Mapping[str, Any] | None) -> "Spacing | None":
        """As saved in a plan's report; None from a plan saved before it was (it's worked out then)."""
        if not saved:
            return None
        return Spacing({int(k): int(v) for k, v in saved["closer"].items()}, frozenset(saved["let_go"]))


@dataclass
class BuildInput:
    items: Sequence[Item]
    now_utc: int
    settings: Mapping[str, Any]  # validated settings values by key, as core.settings.DEFAULTS
    dependencies: Sequence[Dependency] = ()
    pins: Sequence[Pin] = ()
    areas: Mapping[int, str] = field(default_factory=dict)
    progress_units: Mapping[int, int] = field(default_factory=dict)  # item id → units done in its window
    progress_today_units: Mapping[int, int] = field(default_factory=dict)
    carried_units: Mapping[int, int] = field(default_factory=dict)  # item id → an ongoing project's carry-over
    priorities: Mapping[int, float] = field(default_factory=dict)  # repeat id → an ongoing project's priority weight
    project_pacing: Mapping[int, str] = field(default_factory=dict)  # project id → its own pace through the work
    project_order: Mapping[int, Sequence[int]] = field(default_factory=dict)  # project id → its steps as listed
    any_time: frozenset[int] = frozenset()  # steps that don't wait for the one above them
    step_waits: Mapping[int, Sequence[int]] = field(default_factory=dict)  # steps that wait for those you picked
    current: Mapping[int, Sequence[tuple[int, int]]] = field(default_factory=dict)  # item id → (start, end) blocks
    day_scales: Sequence[DayScales] | None = None
    scales_gone: Sequence[DayScales] = ()  # of the days before today, the latest last: a goal's week has them too
    worked: Sequence[tuple[int, int, int]] = ()  # what you've worked on and when, up to now: item id, start, end
    debt_hours: Mapping[date, float] = field(default_factory=dict)
    multipliers: Mapping[str, float] = field(default_factory=dict)
    minimize_changes_scale: float = 1.0
    hold: tuple[int, int, int] | None = None  # the running timer's item, held from (start, end) without a pin
    day_overrides: Mapping[date, Mapping[str, Any]] = field(default_factory=dict)  # bedtime, wake, margin, cap
    routine_min: Mapping[str, int] = field(default_factory=dict)  # tracked sleep: the morning routine by weekday
    woke_utc: int | None = None  # tracked sleep: this morning's "I'm up"
    ready_today: bool = False  # tracked sleep: ready to work this morning
    wind_down_min: Mapping[str, int] = field(default_factory=dict)  # tracked sleep: done with work to bed, by evening
    done_utc: int | None = None  # tracked sleep: tonight's "Done with work", or "Going to bed" without it
    done_night: date | None = None  # the night that ended, by its evening (None: the first day's)
    end_utc: int | None = None  # truncates the grid (tests, brute force)
    going: frozenset[int] = frozenset()  # optional events you said you'd go to this time: they hold their time
    skipped: frozenset[int] = frozenset()  # events you said you're skipping: their time is free, and you're not there
    hidden: frozenset[int] = frozenset()  # events of calendars you hid (planner/hidden.py): not named in the notes
    away: tuple[str, int, int] | None = None  # a nap or a snack now: no work from start to end (`prepare.away_hold`)
    paused_tags: Mapping[tuple[str, ...], Sequence[str]] = field(default_factory=dict)  # a break's tags: their days
    off_repeats: frozenset[int] = frozenset()  # times of repeating tasks an Off break plans all the same
    finished: Sequence[Item] = ()  # worked on today and no longer to do: today's limits still count that time
    running: Mapping[int, tuple[int, int]] = field(default_factory=dict)  # by itself now: when it began, minutes long
    last_quotas: Mapping[int, Mapping[int, int]] = field(default_factory=dict)  # the current plan's weekly shares
    spacing: Spacing | None = None  # how spaced times were brought closer; None: no repeat is spaced


def key_of(item_id: int) -> str:
    return f"item:{item_id}"


def id_of(key: str) -> int:
    return int(key.removeprefix("item:"))


def build_problem(inp: BuildInput) -> Problem:
    settings = inp.settings
    grid = make_grid(inp.now_utc, settings["time"].grid_spec(), inp.end_utc)
    fixed, fixed_items = fixed_occurrences(inp, grid.now, grid.horizon_end)
    if inp.away is not None:  # napping, or a snack: no work until it should be over
        fixed.append(FixedOcc(inp.away[0], "other", inp.away[1], inp.away[2], norm_title=inp.away[0].lower()))
    items = flexible_items(inp, grid, fixed_items)
    asleep = nights(inp, grid.spec, grid.slots[0].date, grid.spec.horizon_days)
    locked = [(p.item_id, p.start_utc, p.end_utc) for p in inp.pins if p.kind == "locked"]
    meal_room(items, fixed, grid, locked, [night.core for night in asleep.values()])
    pins = pin_slots(inp, grid, items)
    scales = list(inp.day_scales) if inp.day_scales is not None else [DayScales()] * grid.n_days
    problem = Problem(
        grid=grid,
        items=items,
        fixed=fixed,
        nights=asleep,
        day_caps=day_caps(inp, grid),
        rules=[],
        scales=scales,
        energy_map=settings["energy_map"],
        multipliers=dict(inp.multipliers),
        scale=settings["engine"].scale,
        minimize_changes_scale=inp.minimize_changes_scale,
        text=settings["text"].rules(),
    )
    problem.done_today = done_today(inp, grid, items, fixed_items)
    problem.gone = gone_today(inp, problem)
    open_holds(problem, pins)
    problem.day_caps = repair_locks(problem, pins, inp)
    room_of = breathing_room(settings["rules"])
    for key, item in items.items():
        item.locked = frozenset(pins[key]["locked"])
        item.preferred = frozenset(pins[key]["preferred"])
        item.pin_edges = frozenset(pins[key]["edges"])
        if (pinned := item.locked | item.preferred) and (gap := room_of(item.area, item.preset)):
            # its own work planned beside a pinned piece keeps the breathing room from it too: they're two things
            item.kept_clear = frozenset(beside(grid, pinned, gap))
        planned = frozenset(s for lo, hi in inp.current.get(id_of(key), ()) for s in held(grid, lo, hi))
        if item.amount == "target":
            planned = still_kept(problem, item, planned)
        # A preferred pin counts as already planned there, so `minimize_changes` holds it (×10) even when the plan
        # had the item elsewhere: a block dragged to a new time moves there unless that costs more.
        item.current = planned | item.preferred
        if inp.hold is not None and id_of(key) == inp.hold[0]:
            # What you're timing: `minimize_changes` weighs these slots like a preferred pin, but no pin edge splits
            # the block around them (a lock had cut a 3-hour block into pieces, M16).
            item.held = frozenset(grid.slots_in(inp.hold[1], inp.hold[2]))
            item.current = item.current | item.held
    problem.refresh_locks()
    # A rule whose type a plugin should have defined, but didn't load, or that this version can't read, is off; the
    # plan report says so (assemble.py rules_off).
    kept = [rule for rule in settings["rules"] if rule.enabled and readable(rule)]
    ruled = [rule for rule in kept if rule.type in RULE_TYPES]
    rules = [spec for rule in ruled for spec in as_planned(rule, asleep, grid.day_date, grid.spec.timezone)]
    rules = sleep_first(steady(rules))
    problem.rules = build_rules(
        rules
        + [
            MEAL_WINDOW,
            PIN_HOLD,
            *room_kept(items),
            *travel_kept(rules),
            *project_pace(inp, items),
            *break_rules(inp),
        ]  # fmt: skip
    )
    for rule in problem.rules:
        rule.prepare(problem)
    set_cutoffs(problem, kept, settings["time"].timezone)
    for item in problem.items.values():  # nor does long-term work wait for what its rule's last day has gone by
        item.depends_on = tuple(
            d for d in item.depends_on if d.why != "short_term" or not past_cutoff(problem, problem.items[d.key])
        )
    prune(problem)
    if demote_unusable_locks(problem):
        prune(problem)
    let_timed_work_be_short(problem)
    weigh_late_anyway(problem)
    return problem


def readable(rule: RuleSpec) -> bool:
    """Whether this version can read a saved rule. One saved by a newer Friday, with a scope or params it doesn't know,
    would fail every plan (24 Dec, the second audit: back on an older version, nothing was planned again until that
    rule was deleted, and nothing said so)."""
    try:
        if rule.type in RULE_TYPES:
            build_rules([rule.model_dump(exclude={"enabled"})])
        elif rule.scope:
            Scope(**rule.scope)  # one of the planner's own (PLANNER_RULES)
    except (TypeError, ValueError):
        return False
    return True


def break_rules(inp: BuildInput) -> list[dict[str, Any]]:
    """Tasks of a tag a break pauses wait for its end: none on its days (core/vacations.py). A tag is what the app calls
    an area (To-do details' "Tag")."""
    return [
        {"type": "break_days", "name": f"break_days:{'+'.join(tags)}", "weight": 1.0, "stage": "deadlines",
         "scope": {"area": list(tags)}, "reason": "a break pauses these", "params": {"dates": list(dates)}}
        for tags, dates in inp.paused_tags.items()
    ]  # fmt: skip


def room_kept(items: Mapping[str, EngineItem]) -> list[dict[str, Any]]:
    return [ROOM] if any(item.spare for item in items.values()) else []


def spare_of(item: Item, progress: int) -> int:
    """How much longer than what's planned a to-do may well take, in units: the rest of the range Friday gave with its
    own length (estimate/lengths.py), less as more of it is done. 0 for a length of yours, or one that changed since."""
    most = (item.estimate_detail or {}).get("range", [0, 0])[1]
    length = item.duration_units
    if item.duration_source in (None, "you") or not length or length != item.friday_estimate_units:
        return 0
    return math.ceil(max(0, most / UNIT_MIN - length) * max(0, length - progress) / length)


def project_pace(inp: BuildInput, items: Mapping[str, EngineItem]) -> list[dict[str, Any]]:
    """The pace set on each project, held day by day by the scheduler (`pacing`); a project with none set is paced as
    its kind is (a Project evenly), by the allocator's weekly quotas."""
    projects = sorted({item.project for item in items.values() if item.project in inp.project_pacing})
    if not projects:
        return []
    return [{**PROJECT_PACE, "scope": {"project": [str(p) for p in projects]}}]


def sleep_first(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Work past your bedtime isn't made cheaper by a pace (the user's choice "Sleep first", 4 Dec: "why is it ever
    planning stuff at those hours when it can be planning it sooner"): each late-night rule's price past bedtime goes
    beside it as a rule of its own, in the same stage and at the same weight, that a day's pace doesn't weigh (Push
    halved it); the rule keeps the evening's price, which the pace still weighs. In the deadlines stage it outweighed
    keeping meals: Priya's packed fortnight skipped 13 meals rather than work a quarter hour past bedtime (the suite,
    4 Dec), so it stays where meals and the rest are weighed against it, at 20 an hour against the evening's 2. A
    late-night rule at no weight stays as it is.

    Its price after midnight on a night whose bedtime is later goes beside it too, as firm, in the same stage (the
    user's choices "Earlier wins" and "Strong", 9 Dec: work after midnight only when the evening before is full, and
    what's planned there already moves; among the preferences, keeping your plan steady outranked it and blocks stayed
    at 1:30am). Its drawback, said to the user: in a week with no room, soft work with a due is left unplanned rather
    than done after midnight, as past bedtime."""
    out = []
    for r in rules:
        params = r.get("params") or {}
        if r["type"] != "late_night" or params.get("part", "all") != "all" or not r.get("weight", 1.0):
            out.append(r)
            continue
        out.append({**r, "params": {**params, "part": "evening"}})
        out.append({**r, "name": f"{r['name']}:past_bed", "params": {**params, "part": "past_bed"}})
        out.append({**r, "name": f"{r['name']}:after_midnight", "params": {**params, "part": "after_midnight"}})
    return out


def travel_kept(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Beside each rule keeping routines from work, the time to get to and from them kept the same way, at the same
    price (a must's travel is a must too)."""
    return [
        {"type": "travel_kept", "name": f"{r['name']}:travel", "weight": 1.0, "stage": "deadlines",
         "scope": r.get("scope"), "reason": r.get("reason"),
         "params": {"price": (r.get("params") or {}).get("steep", 10000.0)}}
        for r in rules
        if r["type"] == "elastic_shortfall" and r.get("stage") == "deadlines"
    ]  # fmt: skip


def fixed_occurrences(inp: BuildInput, now: int, end: int) -> tuple[list[FixedOcc], dict[int, Item]]:
    """Occurrences overlapping [now, end + a day), and every fixed item by id."""
    kinds = inp.settings["event_kinds"]
    text = inp.settings["text"].rules()
    optional = optional_titles(inp)
    # Time kept around some events by name ("30 minutes before and after gym"), on top of their kind's.
    travel = [
        (identity_text(norm(t, text)), int(r.params.get("before_min", 0)), int(r.params.get("after_min", 0)))
        for r in inp.settings["rules"]
        if r.type == "travel" and r.enabled
        for t in r.params.get("titles", [])
        if t.strip()
    ]
    held = {-p.created: p for p in inp.pins if p.want_min}  # an event whose time is for a to-do is one you're at
    out, by_id = [], {}
    for item in inp.items:
        if item.when != "fixed":
            continue
        start, end_at = parse_utc(item.start_utc), parse_utc(item.end_utc)  # type: ignore[arg-type]
        by_id[item.id] = item
        if start >= end + 1440:
            continue
        kind = kinds.get(item.event_kind or "other", kinds["other"])
        before = item.buffer_before_min if item.buffer_before_min is not None else kind.before_min
        after = item.buffer_after_min if item.buffer_after_min is not None else kind.after_min
        title = identity_text(norm(item.title, text))
        for words, more_before, more_after in travel:
            if has_words(title, words):
                before, after = max(before, more_before), max(after, more_after)
        # An event already over still holds the time after it: a lecture ending at 10:00 keeps 10:00-10:15 free when
        # the plan starts at 10:00 (the next quarter hour from 9:51); dropped as over, its buffer went with it.
        if end_at + after <= now:
            continue
        skippable = item.blocks_time and not going_to(inp, item) and any(has_words(title, o) for o in optional)
        occ = FixedOcc(item.title, item.event_kind or "other", start, end_at, tuple(item.tags), before, after,
                       item.blocks_time and not skippable, title, skippable, item.id in inp.hidden,
                       item.id in inp.skipped)  # fmt: skip
        if (pin := held.get(item.id)) is not None:
            # no gap before it: the to-do is there already
            occ = replace(occ, buffer_before=0, held_by=key_of(pin.item_id), given=part_of(pin),
                          loose=pin.kind == "preferred")  # fmt: skip
        out.append(occ)
    return out, by_id


def part_of(hold: Pin) -> tuple[int, int]:
    """The whole quarter hours of an event that its to-do needs, from the first."""
    lo, hi = hold.start_utc + -hold.start_utc % UNIT_MIN, hold.end_utc - hold.end_utc % UNIT_MIN
    return lo, max(lo, min(hi, lo + hold.want_min + -hold.want_min % UNIT_MIN))


def going_to(inp: BuildInput, event: Item) -> bool:
    """You said you're going, or gave its time to a to-do ("Work through it"): an optional one of either isn't Friday's
    to decide any more."""
    return event.id in inp.going or any(p.want_min and p.created == -(event.id or 0) for p in inp.pins)


def optional_titles(inp: BuildInput) -> list[str]:
    """The titles of events you said are optional (a `skippable` rule's), as identity text: they don't wall off their
    time; the rule prices it instead."""
    text = inp.settings["text"].rules()
    return [
        identity_text(norm(t, text))
        for r in inp.settings["rules"]
        if r.type == "skippable" and r.enabled
        for t in r.params.get("titles", [])
        if t.strip()
    ]


def optional_unchosen(inp: BuildInput, item: Item, optional: list[str]) -> bool:
    """An optional event you haven't said you're going to: Friday decides, so it holds no time of its own."""
    title = identity_text(norm(item.title, inp.settings["text"].rules()))
    return not going_to(inp, item) and any(has_words(title, o) for o in optional)


def flexible_items(inp: BuildInput, grid: Grid, fixed: Mapping[int, Item]) -> dict[str, EngineItem]:
    by_id = {item.id: item for item in inp.items}
    parents = {item.parent_id for item in inp.items if item.parent_id is not None}
    exams = focus_exams(fixed, inp.settings)
    out: dict[str, EngineItem] = {}
    for item in inp.items:
        if item.when == "fixed" or item.id in parents or item.status != "todo":
            continue
        engine_item = to_engine_item(item, inp, grid, by_id, fixed)
        if engine_item is not None:
            out[engine_item.key] = engine_item
    known = subjects(i.title for i in out.values())  # one course for a stretch (same_course), as Insights reads them
    for engine_item in out.values():
        engine_item.course = subject_of(engine_item.title, known)
    dependencies = [
        *(d for d in inp.dependencies if not same_project(d, by_id)),  # a project's own steps wait in their order
        *parts_in_order(inp, out),
        *in_listed_order(inp, out),
        *long_after_short(inp, out),
    ]
    steps = open_steps(inp, out)
    for engine_item in out.values():
        engine_item.depends_on = dependency_specs(id_of(engine_item.key), dependencies, out, steps)
    hold_while_running(inp, out, dependencies, steps, grid.now)
    due_by_locks(inp, out, grid.now)
    for item in inp.items:
        if (engine_item := out.get(key_of(item.id or 0))) is not None:
            keep_off_exams(engine_item, item, exams, inp.settings, grid.now)
    return out


def hold_while_running(
    inp: BuildInput, items: Mapping[str, EngineItem], dependencies: Sequence[Dependency],
    steps: Mapping[int, list[int]], now: int,
) -> None:  # fmt: skip
    """What waits for something that runs by itself starts once it's over, or the part it waits for is. Not started,
    that's the wait's lag (`dependency_specs`); started, it has left the plan, so here (23 Dec, the audit: clothes were
    folded at 9:45 with the laundry on until 11:20)."""
    if not inp.running:
        return
    for dep in dependencies:
        # your lock stands, as it does over any wait, while it's ahead (24 Dec, the audit: one from noon, gone by, let
        # the clothes be folded with the laundry still on)
        waiting = items.get(key_of(dep.item_id)) if not locked_spans(inp, dep.item_id, now) else None
        for source in steps.get(dep.depends_on_id) or [dep.depends_on_id]:
            if waiting is not None and source in inp.running and source != dep.item_id:
                began, length = inp.running[source]
                over = began + math.ceil(dep.fraction * length) + dep.lag_min
                waiting.release_utc = max(waiting.release_utc or over, over)


def due_by_locks(inp: BuildInput, items: Mapping[str, EngineItem], now: int) -> None:
    """A to-do locked in place is fixed in time as an event is (26 Nov, the random worlds: a to-do locked at 7pm was
    made to wait for a 4-hour one, which Friday planned a week later, after it, saying nothing): what it waits on is
    due by its lock, and what that waits on in turn by the latest it can start (23 Dec, the audit: only the waits you
    set by hand counted, and one link back, so a project's steps were planned after the one you locked). When there's
    no room for that, the plan says so (assemble.py lock_waits). Not for the waits Friday adds of its own accord:
    locking those was your choice (WAITS_ADDED). Nor by a class that holds a to-do: no lock of yours, and it had five
    hours of the step before planned from 8pm to 1am the night before the class (24 Dec, the user's answer). What waits
    on a locked one, the engine starts after it anyway."""
    locks = {k: spans[0][0] for k in items if (spans := locked_spans(inp, id_of(k), now, held=False))}
    order, _ = topological(Waits({k: tuple(d.key for d in it.depends_on) for k, it in items.items()}), sorted(items))
    start_by: dict[str, int] = {}  # by when each must have begun
    for key in reversed(order):  # what waits before what it waits for
        item = items[key]
        starts = [t for t in (locks.get(key), start_by.get(key)) if t is not None]
        if not starts:
            continue
        for dep in item.depends_on:
            if dep.why in WAITS_ADDED or dep.required <= 0 or dep.key not in items:
                continue
            source, by = items[dep.key], min(starts) - dep.lag_min
            if source.due_utc is None or by < source.due_utc:
                if not source.due_by_lock:
                    source.own_due_utc, source.due_by_lock = source.due_utc, True
                source.due_utc = by
            begin = by - source.need * UNIT_MIN
            start_by[dep.key] = min(start_by.get(dep.key, begin), begin)


def keep_off_exams(
    engine_item: EngineItem, item: Item, exams: list[tuple[int, int, str, int]], settings: Mapping[str, Any], now: int
) -> None:
    """Exam focus, once its due is settled (`due_by_locks`), and its pacing from there."""
    engine_item.focus_utc = focus_until(item, engine_item.due_utc, exams, settings, now)
    if engine_item.focus_utc is not None:
        engine_item.pacing_start_utc = max(engine_item.release_utc or engine_item.focus_utc, engine_item.focus_utc)


def open_steps(inp: BuildInput, items: Mapping[str, EngineItem]) -> dict[int, list[int]]:
    """Each project's planned steps, all the way down, and those running by themselves now: what a wait on the whole
    project waits for."""
    kids: dict[int, list[int]] = {}
    for item in inp.items:
        if item.parent_id is not None and item.id is not None:
            kids.setdefault(item.parent_id, []).append(item.id)
    out: dict[int, list[int]] = {}
    for parent in kids:
        stack, found = list(kids[parent]), []
        while stack:
            i = stack.pop()
            if key_of(i) in items or i in inp.running:
                found.append(i)
            stack += kids.get(i, [])
        out[parent] = sorted(found)
    return out


WAITS_ADDED = frozenset({"short_term", "part"})  # waits no one set: Friday's own order for work you left free
SHORT_TERM_DAYS = 7  # short-term work due within this long comes before any long-term work


def long_after_short(inp: BuildInput, items: Mapping[str, EngineItem]) -> list[Dependency]:
    """With `short_term_first`, Long term work waits until the Short term work due this week is done: it isn't
    started in free time while that work is still to do. Long term work due this week itself doesn't wait, and
    meals and habits don't hold anything up, nor does a weekly goal: its week is only done as it ends, so long-term work
    never had a turn (23 Dec, the audit)."""
    if not inp.settings["short_term_first"]:
        return []
    soon = inp.now_utc + SHORT_TERM_DAYS * 1440
    planned = {item.id: item for item in inp.items if key_of(item.id) in items}

    def due_soon(i: Item) -> bool:
        """By the due it's planned to, its project's when it has none of its own (24 Dec, the audit: a project's steps
        due Wednesday held no long-term work back, and a long-term one of them waited for an essay due Friday)."""
        due = items[key_of(i.id)].due_utc  # type: ignore[arg-type]
        return due is not None and due <= soon

    shorts = [
        i
        for i in planned.values()
        if not i.long_term and due_soon(i) and i.preset not in ("Routine", "Habit") and i.amount != "target"
    ]
    longs = [i for i in planned.values() if i.long_term and not due_soon(i)]
    return [Dependency(long.id, short.id, why="short_term") for long in longs for short in shorts]  # type: ignore[arg-type]


def parts_in_order(inp: BuildInput, items: Mapping[str, EngineItem]) -> list[Dependency]:
    """Parts of one set done one after the other (personal's): tasks of the same kind due the same day
    whose titles name one set ("PS 7 odds" and "PS 7 evens", "Chem HW 5" and "Chem HW 6": `set_named`) each wait
    for the one before, by title, so a plan never alternates between them. Left alone when you tied any yourself."""
    tied = {d.item_id for d in inp.dependencies} | {d.depends_on_id for d in inp.dependencies}
    groups: dict[tuple[tuple[str, str | None, str | None], str, date], list[Item]] = {}
    time = inp.settings["time"]
    for item in inp.items:
        engine_item = items.get(key_of(item.id or 0))
        if engine_item is None or engine_item.due_utc is None or item.preset is None or item.id in tied:
            continue
        if item.series_id is not None or engine_item.firmness == "none":
            continue  # a repeat's occurrences (meals) and work with no deadline aren't parts of a set
        if item.parent_id is not None:
            continue  # a project's steps go in the order they're listed (in_listed_order), never by title (17 Nov)
        day = planning_date(engine_item.due_utc, time.timezone, minutes_of(time.day_start))  # your day, not UTC's
        groups.setdefault((set_named(item.title, engine_item.course), item.preset, day), []).append(item)
    out = []
    for members in groups.values():
        if len({m.title.strip().lower() for m in members}) < len(members):
            continue  # the same title twice is the same thing twice, not two parts
        ordered = sorted(members, key=lambda i: (natural(i.title), i.id))
        out += [
            Dependency(after.id, before.id, why="part") for before, after in zip(ordered, ordered[1:], strict=False)
        ]  # type: ignore[arg-type]
    return out


# First words two to-dos can share that say what the work is, not which course it's for ("Lab report for Bio")
WORK_WORDS = frozenset(
    "lab labs problem essay report paper hw homework assignment worksheet quiz exam test final midterm prelim project "
    "discussion lecture recitation notes chapter section unit week module draft slides".split()
)


def set_named(title: str, course: str | None) -> tuple[str, str | None, str | None]:
    """The set a title is a part of, for its course: its first two words when they hold a number ("PS 7 odds") or name
    the course ("Psych essay draft"), else the whole title but for its numbers ("Chem HW 5"). Two words alone aren't a
    set (23 Dec, the audit: "Study for Bio final" and "Study for Chem final" were, and with no room for all of one the
    other got no time; "Email Prof Jones" waited for "Email Prof Smith")."""
    words = re.findall(r"[a-z0-9]+", title.lower())
    stem = " ".join(words[:2])
    by_course = course is not None and course.lower() not in WORK_WORDS and course.lower() in stem.split()
    named = by_course or bool(re.search(r"\d", stem))
    return stem if named else re.sub(r"\d+", "#", " ".join(words)), course_code(title), course


def held(grid: Any, lo: int, hi: int) -> list[int]:
    """The slots a saved block holds: those inside it, and a half-hour slot whose start it covers and that it ends
    partway through (a 15-minute remainder there is saved as 15 minutes, planner/assemble.py coarse_overshoot)."""
    inside = grid.slots_in(lo, hi)
    part = [
        s
        for s in grid.slots_overlapping(lo, hi)
        if int(grid.units[s]) > 1 and lo <= grid.start[s] < hi < grid.end[s] and s not in inside
    ]
    return inside + part


def in_listed_order(inp: BuildInput, items: Mapping[str, EngineItem]) -> list[Dependency]:
    """A project's steps one after the other, in the order they're listed, each waiting for the one above it unless
    you made it "Any time" (17 Nov: "the order in which it plans subtasks is plain wrong"; then, your choice, the order
    is the chain: "it doesn't make sense to have an ordering where things don't wait on each other in that order"), or
    for the steps above it you picked (28 Nov, core/steps.py: one step waiting on several, several on one). Steps done
    are left out: what waited for one waits for the open step above it, or for what it picked that's still open.
    Waits you'd set between a project's own steps before are its order's now; "More on" is any time."""
    steps: dict[int, dict[int, str | None]] = {}
    for item in inp.items:
        if item.parent_id is not None and item.id is not None and (key_of(item.id) in items or item.id in inp.running):
            steps.setdefault(item.parent_id, {})[item.id] = item.created_utc
    out = []
    for parent, kids in steps.items():
        order = listed(kids, inp.project_order.get(parent, ()))
        # a step running by itself now has left the plan but isn't over: what waits for it does, and for what's still
        # open above it too
        for among in ([k for k in order if k not in inp.running], order):
            for step, waits in waits_of(among, inp.step_waits, inp.any_time).items():
                out += [Dependency(step, before, why="step") for before in waits]
    return list(dict.fromkeys(out))


def same_project(dep: Dependency, by_id: Mapping[int, Item]) -> bool:
    """A wait between two steps of one project: its order says that now."""
    a, b = by_id.get(dep.item_id), by_id.get(dep.depends_on_id)
    return a is not None and b is not None and a.parent_id is not None and a.parent_id == b.parent_id


def pacing_of(item: Item, top: int | None, inp: BuildInput, by_id: Mapping[int, Item], preset: Any) -> str:
    """How an item is paced through the weeks to its due: its project's own pace when one is set; a step otherwise as
    its project's kind is (a Project evenly), not as its own kind (17 Nov, a client: with no pace set, a project's
    steps were left to its last days, "friday doesn't account for how long the project will take")."""
    if top is not None and top in inp.project_pacing:
        return inp.project_pacing[top]
    head = by_id.get(top) if top is not None and top != item.id else None
    kind = inp.settings["presets"].get(head.preset) if head is not None and head.preset else preset
    return kind.pacing if kind else "none"


def natural(title: str) -> list[tuple[int, int, str]]:
    """ "Chapter 9" before "Chapter 10"."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part.lower()) for part in re.split(r"(\d+)", title)]


def window(item: Item, inp: BuildInput, by_id: Mapping[int, Item], fixed: Mapping[int, Item],
           now: int) -> tuple[int | None, int | None]:  # fmt: skip
    """Release and due, with a parent's due inherited and dependencies on fixed items folded in (§6.4)."""
    release = parse_utc(item.release_utc) if item.release_utc else None
    due = parse_utc(item.due_utc) if item.due_utc else None
    parent = by_id.get(item.parent_id) if item.parent_id is not None else None
    if due is None and parent is not None and parent.due_utc:
        due = parse_utc(parent.due_utc)
    for dep in inp.dependencies:
        if dep.item_id == item.id and dep.depends_on_id in fixed:
            event_end = parse_utc(fixed[dep.depends_on_id].end_utc)  # type: ignore[arg-type]
            release = max(release if release is not None else now, event_end + dep.lag_min)
        if dep.depends_on_id == item.id and dep.item_id in fixed:  # `before:` an event
            event_start = parse_utc(fixed[dep.item_id].start_utc)  # type: ignore[arg-type]
            due = min(due, event_start - dep.lag_min) if due is not None else event_start - dep.lag_min
    return release, exam_due(item, due, fixed, now)


def locked_spans(inp: BuildInput, item_id: int, now: int, held: bool = True) -> list[tuple[int, int]]:
    """An item's locks still ahead, in order of start: its times fixed by you, and those an event holds for it unless
    not `held`."""
    mine = (
        p
        for p in inp.pins
        if p.item_id == item_id and p.kind == "locked" and p.end_utc > now and (held or not p.want_min)
    )
    return sorted((p.start_utc, p.end_utc) for p in mine)


def firmness_of(item: Item, by_id: Mapping[int, Item]) -> Firmness:
    """A step with no due of its own keeps its project's, as `window` gives it the project's due: a project due Monday
    5pm as a hard deadline holds its steps to it (13 Nov: the steps had no deadline at all, so nothing kept them
    before the project's due)."""
    parent = by_id.get(item.parent_id) if item.parent_id is not None else None
    if item.due_utc is None and parent is not None and parent.due_utc:
        return parent.firmness
    return item.firmness


def focus_exams(fixed: Mapping[int, Item], settings: Mapping[str, Any]) -> list[tuple[int, int, str, int]]:
    """The exams exam focus looks at, as start, end, title and its days of focus (its own, else the rule's): found
    once a build, not once a task (each task searched every event's title, 27 Oct)."""
    out = []
    for exam in fixed.values():
        if not (exam.start_utc and exam.end_utc and exam.status == "todo"):
            continue
        days = exam_focus_days(settings, exam.id, exam.title)
        if days is not None:
            out.append((parse_utc(exam.start_utc), parse_utc(exam.end_utc), exam.title, days))
    return out


def focus_until(
    item: Item, due: int | None, exams: list[tuple[int, int, str, int]], settings: Mapping[str, Any], now: int
) -> int | None:
    """Exam focus (personal's): while an exam is its days of focus off or less, another course's work due after it
    waits until the exam ends, when a day and half again its length still fit before its own due. The end of the last
    exam it waits behind, or None. What you place yourself in those days stays (`EngineItem.focus_utc`)."""
    if not exams or due is None or item.preset == "Exam prep":
        return None
    length = (item.duration_units or 0) * UNIT_MIN
    ends = [
        end
        for start, end, title, days in exams
        if exam_focus_start(start, days, settings) <= now < start
        and not same_course(item.title, title)
        and due > end
        and due - end >= 1440 + 1.5 * length
    ]
    return max(ends, default=None)


def exam_due(item: Item, due: int | None, fixed: Mapping[int, Item], now: int) -> int | None:
    """Prep for an exam or quiz on the calendar is due when it starts (personal's): the same course's
    exam within three days before the prep's due ("Math quiz prep" due the evening of the quiz is due at the quiz).
    Of several, the one nearest the due, and never one already begun: Monday's quiz isn't what Wednesday's midterm
    review is for."""
    if item.preset != "Exam prep" or due is None:
        return due
    starts = [
        parse_utc(f.start_utc)
        for f in fixed.values()
        if f.start_utc and f.status == "todo" and EXAM.search(f.title) and same_course(item.title, f.title)
    ]
    near = [start for start in starts if due - 3 * 1440 <= start <= due and start > now]
    return max(near) if near else due


def until_its_exam(
    item: Item, inp: BuildInput, by_id: Mapping[int, Item], fixed: Mapping[int, Item], grid: Grid
) -> int | None:
    """When prep whose own due has passed is due now: as its exam starts (24 Dec, the user's answer: it stays open until
    then, so it's planned until then too), or as the plan's days end for an exam past them. None with no exam ahead."""
    waits: dict[int, list[int]] = {}
    for dep in inp.dependencies:
        waits.setdefault(dep.item_id, []).append(dep.depends_on_id)
    if (starts := open_until(item, fixed.values(), waits, by_id, grid.now)) is not None:
        return min(starts, grid.horizon_end)
    # an event that's over or gone waits for nothing (snapshot.py): one the plan doesn't see is past its days
    its = itself_and_projects(item, by_id)
    unseen = item.preset in PREP and any(by not in by_id and not its.isdisjoint(on) for by, on in waits.items())
    return grid.horizon_end if unseen else None


def top_project(item: Item, by_id: Mapping[int, Item]) -> int | None:
    """The project an item is part of, at the top (an item under nothing is its own); None for one with no id."""
    seen: set[int] = set()
    at = item
    while at.parent_id is not None and at.parent_id in by_id and at.parent_id not in seen:
        seen.add(at.parent_id)
        at = by_id[at.parent_id]
    return at.id


def to_engine_item(item: Item, inp: BuildInput, grid: Grid, by_id: Mapping[int, Item],
                   fixed: Mapping[int, Item]) -> EngineItem | None:  # fmt: skip
    return with_amount(described(item, inp, grid, by_id, fixed), item, inp)


def described(item: Item, inp: BuildInput, grid: Grid, by_id: Mapping[int, Item],
              fixed: Mapping[int, Item]) -> EngineItem:  # fmt: skip
    """An item as the engine and its rules see it, but for how much of it there is to plan (`with_amount`)."""
    release, due = window(item, inp, by_id, fixed, grid.now)
    if due is not None and due <= grid.now and expires(item, inp.settings):
        due = until_its_exam(item, inp, by_id, fixed, grid) or due
    progress = inp.progress_units.get(item.id, 0)
    preset = inp.settings["presets"].get(item.preset) if item.preset else None
    created = parse_utc(item.created_utc) if item.created_utc else None
    tentative = item.certainty == "tentative"
    top = top_project(item, by_id)
    split = held_split(item, inp, progress)
    engine_item = EngineItem(
        key=key_of(item.id), title=item.title, norm_title=identity_text(norm(item.title, inp.settings["text"].rules())),
        area=inp.areas.get(item.area_id) if item.area_id is not None else None, tags=tuple(item.tags),
        preset=item.preset, energy=item.energy,
        importance=importance(item, inp.settings["kind_order"], inp.settings["short_term_first"])
        * fading(item, inp.settings, grid.now),
        firmness=firmness_of(item, by_id),
        amount=item.amount, release_utc=release, due_utc=due, began_utc=day_began(created, inp),
        shape="split" if split else item.shape,
        min_chunk=split or (1 if item.shape == "one_sitting" else shortest_piece(item, inp, progress)),
        max_chunk=item.max_chunk_units, chunk_cost=sitting_cost(item, inp.settings),
        tentative=tentative,
        progress=progress,
        window_is_hard=tentative or item.amount in ("elastic", "target") or expires(item, inp.settings),
        pacing=pacing_of(item, top, inp, by_id, preset),
        pacing_start_utc=release if release is not None else created, project=top,
        capped=counts_toward_most(item, inp),
        travel_before=math.ceil((item.buffer_before_min or 0) / UNIT_MIN),
        travel_after=math.ceil((item.buffer_after_min or 0) / UNIT_MIN),
    )  # fmt: skip
    if is_meal(item) and release and due:
        engine_item.meal_window = (release, due)  # how far it may reach is settled once events are known: meal_room
    return engine_item


def day_began(t: int | None, inp: BuildInput) -> int | None:
    """When the planning day holding `t` began."""
    if t is None:
        return None
    time = inp.settings["time"]
    start = minutes_of(time.day_start)
    return planning_day_start_utc(planning_date(t, time.timezone, start), time.timezone, start)


def held_split(item: Item, inp: BuildInput, progress: int) -> int | None:
    """A one-sitting to-do an event's time is held for (planner/holds.py) that needs more than the event's whole quarter
    hours: split, the event's part and the rest, none shorter than the event's part or the rest, whichever is less;
    None otherwise. Held in one sitting, it had to start in the class and run on past it, and where something came after
    the class (a call at 10:15) that couldn't be, so the engine let the hold go and other work took the class (1 Dec, a
    tester's notes, #6: LING 1100 held for Final Presentations, 2 h; planned at 9:10, during the class, Rubric had
    9:15-10:15; the user: "both events take longer than class time but one is getting scheduled over the other
    anyway"). Right after the class when there's room, as before: a split allows that. Held in several events, none
    shorter than the least of their parts and the rest (4 Dec: two events back to back are two pieces, the second
    after the breathing room, shorter than the first)."""
    if item.shape != "one_sitting" or item.id is None:
        return None
    parts, rest = held_parts(item, inp, progress)
    if not parts or (rest <= 0 and len(parts) == 1):
        return None
    return max(1, min(parts + ([rest] if rest > 0 else [])))


def held_parts(item: Item, inp: BuildInput, progress: int) -> tuple[list[int], int]:
    """The units each event the to-do is held in gives it, and what's left to plan after them."""
    parts = []
    for pin in inp.pins:
        if pin.item_id == item.id and pin.want_min and pin.kind == "locked":
            first, last = part_of(pin)
            if last > first:
                parts.append((last - first) // UNIT_MIN)
    return parts, (item.duration_units or 0) - progress - sum(parts)


def shortest_piece(item: Item, inp: BuildInput, progress: int) -> int:
    """A split to-do's shortest piece: its own, or less when the events it's held in leave less than that to plan (4
    Dec: the breathing room between two events took 15 minutes from them, and a 30-minute shortest piece left the 15
    unplanned, the to-do late)."""
    least = max(1, item.min_chunk_units)
    parts, rest = held_parts(item, inp, progress) if item.id is not None else ([], 0)
    return max(1, min(least, rest)) if parts and rest > 0 else least


def meal_room(
    items: Mapping[str, EngineItem], fixed: list[FixedOcc], grid: Grid, locked: Sequence[tuple[int, int, int]] = (),
    asleep: Sequence[tuple[int, int]] = (),
) -> None:  # fmt: skip
    """Each meal's window as the calendar leaves it: its own when events leave room for its minimum, else reaching
    up to MEAL_REACH_MIN either side (priced: `meal_window`), else none asked for that day (minimum 0), so a meal
    that can't be had doesn't count as late work the plan keeps trying to fix. Busy is what's fixed in time: an event
    you go to, and work locked in place (`locked`: item id, start, end), a task held in an event you work through among
    it (3 Dec: that event left the window looking free, so the meal wasn't let out of it and was skipped), and the
    hours you're asleep or getting ready (`asleep`; 24 Dec, the audit: with a class from just after waking, the hour
    before it looked free, and breakfast was squeezed or skipped with the morning after the class open)."""
    events = [(f.blocked_lo, f.blocked_hi) for f in fixed if f.blocks_time] + list(asleep)
    for item in items.values():
        if item.meal_window is None:
            continue
        own = id_of(item.key)
        busy = sorted(events + [(lo, hi) for i, lo, hi in locked if i != own])
        lo, hi = item.meal_window
        if free_run(grid, busy, lo, hi) >= item.min:
            continue
        if free_run(grid, busy, lo - MEAL_REACH_MIN, hi + MEAL_REACH_MIN) >= item.min:
            item.release_utc, item.due_utc = lo - MEAL_REACH_MIN, hi + MEAL_REACH_MIN
            # its window moves to the free time nearest it, as long as the meal (3 Dec, a tester: lunch and dinner
            # skipped around a class worked through with a task locked in it; the user: "Move the meal"). Priced
            # out of its own window, a meal was cheaper skipped (`elastic_minimum`, 20 a quarter hour) than moved
            # (2000 an hour), so the reach was never used; in the moved window it costs nothing, at its usual length.
            item.meal_window = nearest_room(grid, busy, lo, hi, max(item.ideal, item.min), item.min) or item.meal_window
        else:
            item.min = 0


def nearest_room(
    grid: Grid, busy: list[tuple[int, int]], lo: int, hi: int, units: int, least: int = 1
) -> tuple[int, int] | None:
    """The free time nearest [lo, hi) within MEAL_REACH_MIN of it, `units` long (or as long as the free run there, no
    shorter than `least`): just before the busy time when that's nearer, just after it otherwise. None when there's
    none."""
    best: tuple[int, int, int] | None = None  # (distance, start, end)
    run: list[int] = []

    def offer(slots: list[int]) -> None:
        nonlocal best
        if sum(int(grid.units[s]) for s in slots) < max(1, least):
            return
        a, b = int(grid.start[slots[0]]), int(grid.end[slots[-1]])
        # From the window's start, or from the slot that runs into it (3 Dec: past the first week a slot is half an
        # hour, and one from 11:30 runs into a window opening at 11:45; taking only slots starting in the window found
        # none, and no plan could be made).
        take = holding(grid, [s for s in slots if int(grid.end[s]) > lo], units)
        if sum(int(grid.units[s]) for s in take) < units:
            # Before the window, or too little of it inside: its last `units`, reaching back before the window (23 Dec,
            # the audit: an event from 11:45 in a window from 11:30 left a quarter hour no lunch fits in, and none was
            # planned with the morning free).
            take = holding(grid, slots[::-1], units)[::-1]
        span = (int(grid.start[take[0]]), int(grid.end[take[-1]]))
        distance = lo - b if b <= lo else a - hi if a >= hi else -1
        if best is None or distance < best[0]:
            best = (distance, *span)

    for s in grid.slots_in(max(lo - MEAL_REACH_MIN, grid.now), hi + MEAL_REACH_MIN):
        a, b = int(grid.start[s]), int(grid.end[s])
        if a < lo - MEAL_REACH_MIN or b > hi + MEAL_REACH_MIN or any(x < b and y > a for x, y in busy):
            offer(run)
            run = []
            continue
        run.append(s)
    offer(run)
    return (best[1], best[2]) if best else None


def holding(grid: Grid, slots: list[int], units: int) -> list[int]:
    """The first of `slots` that hold `units` between them, or all of them."""
    got, out = 0, []
    for s in slots:
        if got >= units:
            break
        out.append(s)
        got += int(grid.units[s])
    return out


def free_run(grid: Grid, busy: list[tuple[int, int]], lo: int, hi: int) -> int:
    """The longest run of whole slots in [lo, hi), from now, that no event (with the time kept around it) touches."""
    near = [(x, y) for x, y in busy if x < hi and y > lo]
    best = run = 0
    for s in grid.slots_in(max(lo, grid.now), hi):
        a, b = int(grid.start[s]), int(grid.end[s])
        if a < max(lo, grid.now) or b > hi or any(x < b and y > a for x, y in near):
            run = 0
            continue
        run += int(grid.units[s])
        best = max(best, run)
    return best


def expires(item: Item, settings: Mapping[str, Any]) -> bool:
    """Pointless once late: your say on the item, else the kinds and titles in settings."""
    if item.due_utc is None:
        return False
    return (
        item.expires if item.expires is not None else bool(settings["pointless_late"].covers(item.preset, item.title))
    )


def fading(item: Item, settings: Mapping[str, Any], now: int) -> float:
    """What's left of an overdue item's importance when its kind fades once late (`fading_late`, 3 Nov): halved every
    half-life it has been late, measured from its own due. 1 for anything on time, without a due, or pointless once
    late (never planned after its due at all)."""
    if item.due_utc is None or now <= parse_utc(item.due_utc) or expires(item, settings):
        return 1.0
    fade = settings["fading_late"]
    return fade.factor(now - parse_utc(item.due_utc)) if fade.covers(item.preset, item.title) else 1.0


def sitting_cost(item: Item, settings: Mapping[str, Any]) -> float:
    """What splitting an item costs, after your split preference: kept between 0 and 1."""
    sittings = settings["sittings"]
    if not sittings.one_go:
        return item.chunk_cost
    factor = 0.5 if item.preset in sittings.split_first else sittings.factor
    return min(1.0, max(item.chunk_cost, 0.05) * factor)


def importance(item: Item, kind_order: Sequence[str], short_term_first: bool = False) -> float:
    """The item's importance, scaled by its kind's place in `kind_order`: twice for the first, once for the last
    and for kinds not listed. Lateness is priced by importance, so the first kinds keep their time. With
    `short_term_first`, Long term work counts a quarter as much, and waits for this week's short-term work
    (`long_after_short`)."""
    scale = LONG_TERM_SCALE if short_term_first and item.long_term else 1.0
    if item.preset not in kind_order or len(kind_order) < 2:
        return item.importance * scale
    rank = list(kind_order).index(item.preset)
    return item.importance * scale * (1 + (len(kind_order) - 1 - rank) / (len(kind_order) - 1))


def with_amount(engine_item: EngineItem, item: Item, inp: BuildInput) -> EngineItem | None:
    progress = engine_item.progress
    if item.amount == "fixed" and item.background:
        # It runs by itself: only its first quarter hour needs you, early enough for the rest to run before its due;
        # once started (any of it done), nothing more is yours to plan.
        if progress > 0 or not item.duration_units:
            return None
        engine_item.need = engine_item.min_chunk = 1
        engine_item.runs_units = item.duration_units - 1
        running = (item.duration_units - 1) * UNIT_MIN
        if engine_item.due_utc is not None:
            engine_item.due_utc -= running
        engine_item.size_hours = UNIT_MIN / 60
        return engine_item
    if item.amount == "fixed":
        engine_item.need = max(0, (item.duration_units or 0) - progress)
        if engine_item.need == 0:
            return None  # finished: awaiting confirmation, not scheduled
        # The last bit of an item may be shorter than its minimum chunk; otherwise it fits nowhere before its due.
        engine_item.min_chunk = min(engine_item.min_chunk, engine_item.need)
        engine_item.size_hours = (item.duration_units or 0) * UNIT_MIN / 60
        engine_item.spare = spare_of(item, progress)
    elif item.amount == "elastic":
        engine_item.min = max(0, (item.min_units or 0) - progress)
        engine_item.ideal = max(engine_item.min, (item.ideal_units or 0) - progress)
        engine_item.max = max(engine_item.ideal, (item.max_units or 0) - progress)
        engine_item.size_hours = (item.ideal_units or 0) * UNIT_MIN / 60
    elif item.amount == "target":
        carried = inp.carried_units.get(item.id, 0)  # an ongoing project's short last week (planner/ongoing.py)
        engine_item.target = (item.target_units or 0) + carried
        engine_item.cap = (item.cap_units or most_of(item.target_units or 0)) + carried
        if item.series_id is not None:
            engine_item.priority = inp.priorities.get(item.series_id, 1.0)
        engine_item.paces = paces_of(engine_item, inp)
        if item.cap_units in (None, most_of(item.target_units or 0)):  # no most of your own
            # as much as the day that asks for the most (23 Dec, the audit: on a Push the card said 8 hours of a 4-hour
            # goal, and its room stayed at 6), of all its week: it stays when that day is over
            engine_item.cap = max(engine_item.cap, math.ceil(engine_item.target * max(engine_item.paces, default=1.0)))
        if item.daily_ceiling_units:  # an ongoing project's rhythm: at most so much a day
            engine_item.day_most = item.daily_ceiling_units
            engine_item.progress_today = inp.progress_today_units.get(item.id, 0)
        # Splitting costs as for one sitting, not the week's hours: a week's 10 hours made each sitting cost what three
        # hours of it were worth, and only 6 of them were planned (17 Nov: Guitar, 10 hours a week, came out 6)
        engine_item.size_hours = min(engine_item.target, TARGET_SITTING_UNITS) * UNIT_MIN / 60
    else:
        engine_item.daily_ceiling = item.daily_ceiling_units or 12
        engine_item.progress_today = inp.progress_today_units.get(item.id, 0)
    return engine_item


def paces_of(goal: EngineItem, inp: BuildInput) -> tuple[float, ...]:
    """What each day of a goal's time asks of it at that day's pace and its priority (`EngineItem.paces`): from the day
    it began for you to its due, or the plan's days with no due."""
    time = inp.settings["time"]
    day_of = lambda t: planning_date(t, time.timezone, minutes_of(time.day_start))  # noqa: E731
    now = inp.now_utc + -inp.now_utc % UNIT_MIN  # as the grid's first day
    gone = len(inp.scales_gone)
    first = gone if goal.due_utc is None else max(0, gone + (day_of(time_began(goal, now)) - day_of(now)).days)
    days = time.horizon_days if goal.due_utc is None else (day_of(goal.due_utc - 1) - day_of(now)).days + 1
    last = max(first + 1, gone + days)
    return tuple(
        budget_factor(day.target_amount, goal.priority)
        for day in [*inp.scales_gone, *(inp.day_scales or ())][first:last]
    )


def still_kept(problem: Problem, goal: EngineItem, planned: frozenset[int]) -> frozenset[int]:
    """The sessions the plan before had of a goal, as far as it still wants them, beside those you put there: the first
    ones (24 Dec, the audit: with a goal lowered from 10 hours to 5, or met by Tuesday, every session stayed all week:
    letting go of one was charged for, and nothing said the goal didn't want it)."""
    units = problem.grid.units
    yours = goal.locked | goal.preferred
    left = still_wanted(problem, goal) - sum(int(units[s]) for s in yours)
    kept: set[int] = set()
    for run in locked_runs(planned - yours):
        take = holding(problem.grid, run, max(0, left))
        got = sum(int(units[s]) for s in take)
        if got >= min(goal.min_chunk, sum(int(units[s]) for s in run)):  # not a piece too short to be one
            kept.update(take)
            left -= got
    return frozenset(kept | (planned & yours))


def gone_today(inp: BuildInput, problem: Problem) -> list[tuple[int, tuple[EngineItem, ...]]]:
    """Today's quarter hours before the plan begins, but for events and sleep (`Problem.gone`)."""
    grid = problem.grid
    start = planning_day_start_utc(grid.slots[0].date, grid.spec.timezone, grid.spec.day_start)
    busy = [(f.blocked_lo, f.blocked_hi) for f in fixed_occurrences(inp, start, grid.now)[0] if f.blocks_time]
    busy += [night.core for night in problem.nights.values()]
    known = {item.key: item for item, _ in problem.done_today}
    out = []
    for t in range(start, grid.now, UNIT_MIN):
        if not any(lo < t + UNIT_MIN and t < hi for lo, hi in busy):
            here = {key_of(i) for i, lo, hi in inp.worked if lo < t + UNIT_MIN and t < hi}
            at = to_local(t, grid.spec.timezone)
            out.append((at.hour * 60 + at.minute, tuple(known[k] for k in sorted(here & known.keys()))))
    return out


def dependency_specs(
    item_id: int,
    dependencies: Sequence[Dependency],
    items: Mapping[str, EngineItem],
    steps: Mapping[int, list[int]] | None = None,
) -> tuple[DepSpec, ...]:
    """What `item_id` waits for. A wait on a whole project is a wait on each of its open steps (23 Nov: a project has
    no time of its own in the planner, so the wait was dropped and what waited for it was planned at once)."""
    out = []
    for dep in dependencies:
        if dep.item_id != item_id:
            continue
        inside = (steps or {}).get(dep.depends_on_id) or []
        if item_id in inside:
            continue  # a step can't wait for the project it's part of: the project's order says what it waits for
        for source in inside or [dep.depends_on_id]:
            other = items.get(key_of(source))
            if other is not None and source != item_id:
                lag = dep.lag_min + running_min(other, dep.fraction)
                out.append(DepSpec(other.key, dep.fraction, lag, other.total_units, other.progress, dep.why))
    return tuple(out)


def running_min(source: EngineItem, fraction: float) -> int:
    """How long work that runs by itself runs on after its first quarter hour, the only one planned, until `fraction`
    of it is over (23 Dec, the audit: folding was planned a quarter hour into a two-hour laundry)."""
    if not source.runs_units:
        return 0
    return max(0, math.ceil(fraction * (source.runs_units + 1)) - 1) * UNIT_MIN


def nights(inp: BuildInput, spec: GridSpec, first: date, days: int) -> dict[date, Night]:
    """The nights beginning on the day before `first` through two days after the last of `days`."""
    sleep = inp.settings["sleep"]
    if sleep is None:
        raise ValueError("sleep: not set yet; run `fridayd init`")
    out = {}
    for offset in range(-1, days + 2):
        day = first + timedelta(days=offset)
        bedtime, wake, margin = night_times(inp.settings, inp.day_overrides, day, spec.timezone, spec.day_start)
        routine = inp.routine_min.get(WEEKDAYS[(day + timedelta(days=1)).weekday()])
        if offset == -1 and inp.woke_utc is not None:  # last night: up early frees the morning, late moves the routine
            wake, routine = inp.woke_utc, 0 if inp.ready_today else routine
        else:  # an event you're going to before you'd be ready (Gym at 7:30, up at 8): up for it, routine and all
            early = early_event(inp, bedtime + margin, wake + (routine or 0))
            if early is not None:
                wake = max(bedtime + margin, min(wake, early - (routine or 0)))
        wind_down = inp.wind_down_min.get(WEEKDAYS[day.weekday()])
        # You said you're done with work, or going to bed: that night's and no other's (23 Dec, the audit: tapped at
        # 3:50am, the plan begins in the day starting at 4, and the whole of it was emptied, to the next morning).
        done = inp.done_utc if day == (inp.done_night or first) else None
        out[day] = Night(bedtime, wake, margin, inp.debt_hours.get(day, 0.0), routine, wind_down, done)
    return out


def early_event(inp: BuildInput, after: int, before: int) -> int | None:
    """The start of the first event you're going to between `after` (your night, past bedtime's margin) and `before`
    (up and ready, as your sleep times say), or None (29 Oct: Gym at 7:30 and Climbing Club at 6 on mornings Friday
    took you to be asleep until 8, so the 7 hours of sleep were counted back from 8 on those nights too). A whole-day
    event isn't one to get up for.

    Only an event that holds its time wakes you: one that isn't optional, or an optional one you said you're going to
    (14 Nov, your answer "Give the sleep back"). An optional one you haven't chosen is Friday's to decide, and a plan
    that woke you at 5:30 for a 6am club then gave the club's time to exam prep, while the evening before was kept for
    sleep. Unchosen, it's before you'd be up: you sleep, and the morning is a normal one; say you're going and you're
    woken for it. Whether you go is never read from the plan, so the night doesn't depend on what it plans in it."""
    optional = optional_titles(inp)
    starts = [
        start
        for i in inp.items
        if i.when == "fixed" and i.status == "todo" and i.blocks_time and i.start_utc and i.end_utc
        and after < (start := parse_utc(i.start_utc)) < before and parse_utc(i.end_utc) - start < 12 * 60
        and not optional_unchosen(inp, i, optional)
    ]  # fmt: skip
    return min(starts, default=None)


def night_times(
    settings: Mapping[str, Any], overrides: Mapping[date, Mapping[str, Any]], day: date, tz: str, day_start: int
) -> tuple[int, int, int]:
    """The night beginning on `day`: bedtime and wake (UTC minutes) and the margin after bedtime."""
    evening = sleep_on(settings, overrides, day)
    morning = sleep_on(settings, overrides, day + timedelta(days=1))
    bedtime = bedtime_minutes(evening.bedtime, morning.wake, day_start)
    return night_utc(day, bedtime, tz), wake_utc(day, minutes_of(morning.wake), tz), evening.margin_min


def sleep_on(settings: Mapping[str, Any], overrides: Mapping[date, Mapping[str, Any]], day: date) -> SleepDay:
    """That date's bedtime (the evening) and wake (the morning), with a day override over the weekday setting."""
    usual = settings["sleep"][WEEKDAYS[day.weekday()]]
    override = {k: v for k, v in overrides.get(day, {}).items() if k in SleepDay.model_fields and v is not None}
    return usual.model_copy(update=override) if override else usual


def cap_hours_on(settings: Mapping[str, Any], overrides: Mapping[date, Mapping[str, Any]], day: date) -> float:
    override = overrides.get(day, {}).get("cap_hours")
    return override if override is not None else settings["daily_cap"][WEEKDAYS[day.weekday()]]


def day_caps(inp: BuildInput, grid: Grid) -> list[int]:
    return caps_on(inp, grid.day_date)


def caps_on(inp: BuildInput, days: Sequence[date]) -> list[int]:
    """Each day's most work, from today; today's less what you've already done today (audit, 8 Nov: 3 h timed on a 3 h
    day and another 3 h planned after). One count for the plan and the forecast (23 Dec, the audit: the allocator had
    today's whole limit, and gave long work a share of hours already worked)."""
    caps = [round(cap_hours_on(inp.settings, inp.day_overrides, d) * 60 / UNIT_MIN) for d in days]
    if caps:
        beside = {i.id for i in (*inp.items, *inp.finished) if not counts_toward_most(i, inp)}
        done = sum(units for item_id, units in units_today(inp).items() if item_id not in beside)
        caps[0] = max(0, caps[0] - done)
    return caps


def units_today(inp: BuildInput) -> dict[int, int]:
    """What you've done today, by item id: of what runs by itself, the quarter hour it asked of you (24 Dec, the audit:
    laundry timed for two and a half hours took that much of the day's most, and an essay due that night was late)."""
    itself = {i.id for i in (*inp.items, *inp.finished) if i.background}
    return {i: min(units, 1) if i in itself else units for i, units in inp.progress_today_units.items()}


def counts_toward_most(item: Item, inp: BuildInput) -> bool:
    """Whether an item's time counts toward a day's most work ("the most focused work Friday will plan in a day"). A
    meal's doesn't, nor a repeating task's that a break with no work still plans: 0 hours of work, and those."""
    return not (is_meal(item) or item.id in inp.off_repeats)


def done_today(inp: BuildInput, grid: Grid, items: Mapping[str, EngineItem],
               fixed: Mapping[int, Item]) -> list[tuple[EngineItem, int]]:  # fmt: skip
    """What you've done today, by item: those in the plan, and those finished since (`Problem.done_today`)."""
    known = {item.id: item for item in (*inp.finished, *inp.items) if item.when != "fixed"}
    by_id = {item.id: item for item in (*inp.finished, *inp.items)}
    out = []
    for item_id, units in units_today(inp).items():
        if units > 0 and item_id in known:
            in_plan = items.get(key_of(item_id))
            out.append((in_plan or described(known[item_id], inp, grid, by_id, fixed), units))  # type: ignore[arg-type]
    return out


def pin_slots(inp: BuildInput, grid: Grid, items: Mapping[str, EngineItem]) -> dict[str, dict[str, set[int]]]:
    """Each to-do's locked and preferred slots, and where each of its pins begins and ends ("edges"). Two pins of a
    to-do are two blocks, with your breathing room between when they meet: back-to-back pieces are one block only when
    nothing changes between them (4 Dec, a tester's notes: finals prep held in Mann 370 and then in Uris was one block
    "in Mann 370"; the user: "if nothing changes, then dont leave space but if something does (eg two different locks,
    etc) then leave space")."""
    out: dict[str, dict[str, set[int]]] = {k: {"locked": set(), "preferred": set(), "edges": set()} for k in items}
    room_of = breathing_room(inp.settings["rules"])
    ends: dict[str, int] = {}
    for pin in sorted(inp.pins, key=lambda p: (p.start_utc, p.created)):
        key = key_of(pin.item_id)
        if key not in out:
            continue
        gap = room_of(items[key].area, items[key].preset)
        start = pin.start_utc
        if key in ends and ends[key] <= start < ends[key] + gap:
            start = ends[key] + gap  # the one after starts once the breathing room is over
        slots = wanted(grid, replace(pin, start_utc=start)) if start < pin.end_utc else []
        if not slots:
            continue
        out[key][pin.kind].update(slots)
        out[key]["edges"].update((slots[0], slots[-1] + 1))
        ends[key] = max(ends.get(key, 0), int(grid.end[slots[-1]]))
    return out


def beside(grid: Grid, pinned: frozenset[int], gap: int) -> set[int]:
    """The slots not in `pinned` that come within `gap` minutes of a run of it, before or after."""
    out: set[int] = set()
    for s in pinned:
        if s - 1 not in pinned:  # a run starts: what ends less than `gap` before it
            lo = int(grid.start[s]) - gap
            out.update(t for t in range(max(0, s - 8), s) if int(grid.end[t]) > lo)
        if s + 1 not in pinned:  # a run ends: what starts less than `gap` after it
            hi = int(grid.end[s]) + gap
            out.update(t for t in range(s + 1, min(grid.S, s + 9)) if int(grid.start[t]) < hi)
    return out - pinned


def wanted(grid: Grid, pin: Pin) -> list[int]:
    """The slots a pin holds: every whole one inside it; an event's hold, as many of those from the first as cover
    what the task wants (the grid's slots are quarter or half hours, an event may start at 9:05). Where the grid is
    half hours and none lies inside the event (9:05 to 9:55), those it's in (24 Dec, the audit: it held nothing)."""
    inside = grid.slots_in(pin.start_utc, pin.end_utc)
    if not pin.want_min:
        return inside
    inside = inside or [s for s in grid.slots_overlapping(pin.start_utc, pin.end_utc) if int(grid.units[s]) > 1]
    out, got = [], 0
    for s in inside:
        if got >= pin.want_min:
            break
        out.append(s)
        got += int(grid.end[s]) - int(grid.start[s])
    return out


def open_holds(problem: Problem, pins: Mapping[str, Mapping[str, set[int]]]) -> None:
    """An event whose time is for one of your to-dos is that to-do's, and still nobody else's (24 Dec, the audit: given
    up by the event for the to-do, its first and last ten minutes, and nine days out all of it, went to other work;
    and an early one no longer woke you). Another event over it is still in the way. Once you've let the to-do move
    ("Let it move", when its hold made work late), the part it asked for is any work's."""
    for f in problem.fixed:
        if f.held_by not in problem.items:
            continue
        item = problem.items[f.held_by]
        others = problem.slots_covered(
            (g.blocked_lo, g.blocked_hi) for g in problem.fixed if g.blocks_time and g.held_by != f.held_by
        )
        its = {s for s in problem.grid.slots_overlapping(f.start_utc, f.end_utc) if not others[s]}
        item.in_event = item.in_event | its
        if f.loose:
            problem.blocked[list(its & pins[item.key]["preferred"])] = False


def repair_locks(problem: Problem, pins: dict[str, dict[str, set[int]]], inp: BuildInput) -> list[int]:
    """The lock checks of §15.2. Returns the day caps, raised where locks exceed them."""
    grid, created = problem.grid, {key_of(p.item_id): p.created for p in inp.pins if p.kind == "locked"}
    owner: dict[int, str] = {}
    for key in sorted(pins, key=lambda k: (created.get(k, -1), k)):  # the newer lock wins an overlap
        for s in sorted(pins[key]["locked"]):
            older = owner.get(s)
            if older is not None:
                pins[older]["locked"].discard(s)
                pins[older]["preferred"].add(s)
            owner[s] = key
    for key, slots in pins.items():
        over_fixed = {s for s in slots["locked"] if problem.taken(problem.items[key], s)}
        slots["locked"] -= over_fixed
        slots["preferred"] |= over_fixed
        if over_fixed:  # said in the plan's notes: a lock you made, not kept, and why
            first = min(over_fixed)
            names = ("an event on a calendar you hid" if f.hidden else f.title
                     for f in problem.in_the_way(problem.items[key], first))  # fmt: skip
            problem.locks_over_events.append((key, next(names, "an event"), int(grid.start[first])))
    for key, slots in pins.items():
        item = problem.items[key]
        locked_units = sum(int(grid.units[s]) for s in slots["locked"])
        if item.amount == "fixed" and locked_units > item.need:
            item.need = locked_units
    caps = list(problem.day_caps)
    for d in range(grid.n_days):
        locked_today = sum(int(grid.units[s]) for key, p in pins.items() if problem.items[key].capped
                           for s in p["locked"] if grid.slots[s].day == d)  # fmt: skip
        caps[d] = max(caps[d], locked_today)
    return caps


# The big move costs as much as forty small ones, so how often it's tried depends on what it's for: most of all while a
# late start is repaired, where it does the most; hardly while a plan settles round work already given its space.
WHILE_MENDING, WHILE_SETTLING = 1.0, 0.05


def scheduler_config(settings: Mapping[str, Any], threads: int | None = None) -> SchedulerConfig:
    """The engine settings as the scheduler takes them. Plans depend on `engine.chains`, never on `threads`. The exact
    solver isn't asked (change 6): what it found depended on the clock, so on the computer."""
    engine = settings["engine"]
    chains = engine.chains or CHAINS
    sampler = SamplerConfig(
        policy=engine.stage_policy,
        weighted_ratio=engine.weighted_ratio,
        seed=engine.seed,
        chains=chains,
        threads=threads if threads is not None else min(chains, threads_free()),
        t0=engine.t0,
        t1=engine.t1,
        tabu_after_steps=engine.tabu_after_steps,
        move_weights=dict(engine.move_weights),
    )
    weights = sampler.move_weights

    def big_move(weight: float) -> dict[str, float] | None:
        return weights | {"remake": weight} if weights.get("remake") else None  # taken out in your settings: out

    return SchedulerConfig(
        sampler=sampler,
        repair_weights=big_move(WHILE_MENDING),
        settling_weights=big_move(WHILE_SETTLING),
        use_fallback=False,
        step_budgets=tuple(StepBudget(b.max_items, b.cold, b.warm) for b in engine.step_budgets),
        warm_t0=engine.warm_t0,
        repair_steps=engine.repair_steps,
        fallback_threshold=engine.fallback_threshold,
        fallback_s=engine.fallback_s,
        fallback_overload_s=engine.fallback_overload_s,
        fallback_overload_warm_s=engine.fallback_overload_warm_s,
        fallback_warm_s=engine.fallback_warm_s,
        fallback_workers=engine.fallback_workers,
    )
