"""The frozen engine input (DESIGN §11.1) and `Solution`, which recomputes every model variable from a plan."""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

import numpy as np

from friday.core.pace import DayScales
from friday.core.textnorm import TextRules, identity_text, norm
from friday.core.time import Grid

if TYPE_CHECKING:
    from friday.engine.rules import Rule

STAGES = ("deadlines", "wellbeing", "preferences")
Amount = Literal["fixed", "elastic", "target", "open"]
Plan = Mapping[str, tuple[int, ...]]  # item key → sorted slot indices
# Lateness is never a taste learned from your moves: soft deadlines too (29 Oct, soft_late had been learned down to a
# thirtieth of its weight, and undated work took the time of readings due that Sunday).
NEVER_LEARNED = frozenset({"late_work", "late_tasks", "quota", "soft_late"})


@dataclass(frozen=True)
class DepSpec:
    """This item may start once `fraction` of `key` is done, after `lag_min`."""

    key: str
    fraction: float = 1.0
    lag_min: int = 0
    total: int = 0  # the other item's full amount, in units
    progress: int = 0  # its recorded progress, in units
    why: str = "yours"  # why it waits (planner/build.Dependency.why)

    @property
    def required(self) -> int:
        """Units of the other item still to be placed before this one may start (0 = already satisfied)."""
        return max(0, math.ceil(self.fraction * self.total - 1e-9) - self.progress)


@dataclass
class EngineItem:
    key: str
    title: str = ""
    norm_title: str = ""  # identity text (DESIGN §6.6), what title scopes compare
    area: str | None = None
    tags: tuple[str, ...] = ()
    preset: str | None = None
    energy: str | None = None
    importance: float = 3  # times its kind's place in `kind_order`
    firmness: Literal["hard", "soft", "none"] = "none"
    amount: Amount = "fixed"
    daily_ceiling: int = 12  # open: units per day; today's progress is `progress_today`
    day_most: int | None = None  # target: at most this many units a day (an ongoing project's rhythm); None, no limit
    priority: float = 1.0  # target: an ongoing project's priority weight, how much of a pace it takes (budget_factor)
    project: int | None = None  # the top project it's part of (its own id for a project), for rules about one project
    progress_today: int = 0
    need: int = 0  # fixed: remaining units
    min: int = 0  # elastic, minus progress
    ideal: int = 0
    max: int = 0
    target: int = 0  # target: units in the window including neglect carry
    cap: int = 0
    progress: int = 0
    progress_by_week: dict[int, int] = field(default_factory=dict)
    release_utc: int | None = None  # None = now
    began_utc: int | None = None  # target: when the day you made it began; its time counts from there if that's later
    paces: tuple[float, ...] = ()  # target: what each day of its time, those gone by too, asks at its pace (pace_of)
    due_utc: int | None = None  # what the plan aims for: its due, or a lock on what waits for it when that's sooner
    own_due_utc: int | None = None  # its due when a lock moved `due_utc` (None: it has none), read as `own_due`
    due_by_lock: bool = False  # whether one did (planner/build.py due_by_locks)
    window_is_hard: bool = False
    cutoff_utc: int | None = None  # never planned at or after: late work's last chance ("done before sunday")
    shape: Literal["one_sitting", "split"] = "split"
    min_chunk: int = 1
    max_chunk: int | None = None
    chunk_cost: float = 0.0
    size_hours: float = 0.0
    spare: int = 0  # fixed: how much longer than `need` it may well take, units; 0 for a length that's known
    tentative: bool = False
    allowed: tuple[int, ...] = ()
    locked: frozenset[int] = frozenset()
    preferred: frozenset[int] = frozenset()
    current: frozenset[int] = frozenset()
    held: frozenset[int] = frozenset()  # the timer's hold: kept like a preferred pin, without being one
    parted: bool = False  # for one sitting, planned as the piece you're timing and the rest (prune): whole all the same
    held_least: int | None = None  # the shortest the piece you're on may be, when `min_chunk` doesn't fit there (prune)
    pin_edges: frozenset[int] = frozenset()  # where each of its pins begins, and the slot after each ends
    # It counts toward the day's most work. Not a meal ("the most focused work Friday will plan in a day": counted,
    # dinner left the plan once you'd worked your limit; 23 Dec, the audit), nor a repeat an Off break still plans.
    capped: bool = True
    focus_utc: int | None = None  # exam focus: Friday places none of it before this; what you place yourself may be
    kept_clear: frozenset[int] = frozenset()  # its breathing room beside its pinned pieces: never its own work
    in_event: frozenset[int] = frozenset()  # slots of the events whose time is for it: their wall isn't for it
    depends_on: tuple[DepSpec, ...] = ()
    quotas: dict[int, int] = field(default_factory=dict)  # week → units, from the allocator
    pacing: Literal["linear", "front", "back", "none"] = "none"
    pacing_start_utc: int | None = None  # where the pacing line starts: the release, else creation, else now
    travel_before: int = 0  # units kept clear of other work before each chunk: getting to lunch
    travel_after: int = 0  # and after it: getting back to somewhere you can work
    runs_units: int = 0  # it runs by itself this long after its first quarter hour (laundry), units
    meal_window: tuple[int, int] | None = None  # a meal's own window (UTC minutes); its allowed window reaches past it
    # Late whatever the plan, beside work that can still be on time (engine/late_anyway.py): what its lateness counts of
    # theirs, and the minutes late that no longer count.
    late_share: float = 1.0
    late_past: int = 0
    course: str | None = None  # its subject ("math"), read from the titles by the planner; None for none (same_course)

    def __post_init__(self) -> None:
        self.allowed_set: frozenset[int] = frozenset(self.allowed)
        if not self.norm_title:
            self.norm_title = identity_text(norm(self.title, TextRules()))

    def set_allowed(self, allowed: list[int]) -> None:
        self.allowed = tuple(sorted(set(allowed) | set(self.locked)))
        self.allowed_set = frozenset(self.allowed)

    @property
    def starts_utc(self) -> int | None:
        """When Friday may start placing it: its release, or the end of the exam it waits behind. None = now."""
        return max((t for t in (self.release_utc, self.focus_utc) if t is not None), default=None)

    @property
    def own_due(self) -> int | None:
        """The due it's late by, and never planned after when its window is hard. A lock on what waits for it only
        wants it sooner (24 Dec, the audit: the lock's time was read as its due, so 12 hours of a study guide had "no
        room" with three days free before the exam, and work done two days early was called 17 hours late)."""
        return self.own_due_utc if self.due_by_lock else self.due_utc

    def yours(self, s: int) -> bool:
        """A slot you gave it yourself: dragged there, or its timer running."""
        return s in self.preferred or s in self.held

    def least_piece(self, slots: Iterable[int]) -> int:
        """The fewest units a piece in these slots may have: its shortest piece, or less for the one you're timing
        when too little time is left there (W7). One rule for the kernel, the checker and CP-SAT."""
        return self.min_chunk if self.held_least is None or self.held.isdisjoint(slots) else self.held_least

    def room_on(self, most: int, day: int) -> int:
        """Units it may still get on `day` (0 is today) at `most` a day: today, less what's done today; never below
        none (20 Dec, a client's Friday: a side project timed past its hour made today's room 4 - 6 = -2, so even a
        plan with nothing for it broke W4, and every plan was refused until the day turned at 4am). One rule for the
        model, its check and the executor."""
        return max(0, most - (self.progress_today if day == 0 else 0))

    @property
    def total_units(self) -> int:
        """The full amount, which dependencies on this item are sized by."""
        return {
            "fixed": self.need + self.progress,
            "elastic": self.ideal + self.progress,
            "target": self.target,
            "open": 0,
        }[self.amount]


@dataclass(frozen=True)
class FixedOcc:
    title: str
    kind: str  # class | meeting | shove | other
    start_utc: int
    end_utc: int
    tags: tuple[str, ...] = ()
    buffer_before: int = 0
    buffer_after: int = 0
    blocks_time: bool = True
    norm_title: str = ""
    skippable: bool = False  # optional (`skippable` rule): its time is priced, not walled off
    hidden: bool = False  # on a calendar you hid: planned around as it is, but never named in the plan's notes
    skipped: bool = False  # you said you're not going: its time is free, and nothing waits for it (`after_event`)
    held_by: str | None = None  # the to-do its time is for ("Work through it", planner/holds.py), by item key
    given: tuple[int, int] = (0, 0)  # the part of it that to-do needs, in whole quarter hours
    loose: bool = False  # you let that to-do move when it made work late: its part is any work's

    @property
    def blocked_lo(self) -> int:
        return self.start_utc - self.buffer_before

    @property
    def blocked_hi(self) -> int:
        return self.end_utc + self.buffer_after


@dataclass(frozen=True)
class Night:
    """The night that begins on one planning date."""

    bedtime_utc: int
    wake_utc: int
    margin_min: int = 60
    debt_hours: float = 0.0  # sleep debt D_n from the previous nights (DESIGN §12.3)
    routine_min: int | None = None  # the next morning's routine, learned from tracked sleep; None: late_night's own
    wind_down_min: int | None = None  # the evening's wind-down before bed, learned from tracked sleep
    done_utc: int | None = None  # tonight's "Done with work" or "Going to bed": nothing is planned after it (`core`)

    @property
    def core(self) -> tuple[int, int]:
        """Never planned in: past bedtime's margin until waking, and the morning routine after it (29 Oct: "if it
        assumes that i have a 45 minute morning routine then how does it give me work at 8am sharp?"). "Ready to
        work" ends the routine early (its routine is 0 then). "Done with work" starts it at the tap (14 Nov, your
        answer: "nothing at all" that night; what can't be done on time then shows as late, for the Inbox), and so
        does "Going to bed" (14 Dec), whichever of the two came first."""
        start = self.bedtime_utc + self.margin_min
        if self.done_utc is not None:
            start = min(start, self.done_utc)
        return start, self.wake_utc + (self.routine_min or 0)


@dataclass
class Problem:
    grid: Grid
    items: dict[str, EngineItem]
    fixed: list[FixedOcc]
    nights: dict[date, Night]
    day_caps: list[int]
    rules: list["Rule"]
    scales: list[DayScales]
    energy_map: tuple[tuple[float, ...], ...]  # 7 weekdays × 48 half-hour cells, points per hour
    multipliers: dict[str, float] = field(default_factory=dict)  # learned θ per rule name (section 21)
    scale: int = 100
    minimize_changes_scale: float = 1.0
    text: TextRules = field(default_factory=TextRules)
    # Locks put where an event holds the time: (item key, the event's title, the lock's start, UTC minutes). They can't
    # be kept there, so they plan as preferred pins, and the plan says so.
    locks_over_events: list[tuple[str, str, int]] = field(default_factory=list)
    blocked: np.ndarray = field(default=None)  # type: ignore[assignment]
    core: np.ndarray = field(default=None)  # type: ignore[assignment]
    events: np.ndarray = field(default=None)  # type: ignore[assignment]  # busy events themselves, not their gaps
    lock_owner: dict[int, str] = field(default_factory=dict)
    price_cache: dict[tuple[str, str], np.ndarray] = field(default_factory=dict, repr=False)
    title_cache: dict[tuple[str, ...], set[str]] = field(default_factory=dict, repr=False)  # rules' titles, normalized
    # What you've done today, by item, units: those still here, and those finished today (their kind, area and title,
    # for a rule's scope). Today's limits are for the whole day (23 Dec, the audit).
    done_today: list[tuple[EngineItem, int]] = field(default_factory=list)
    even_cut: Any = None  # what your "cut exam prep evenly" rule did (planner/even_cut.Cut), for the plan's report
    # Today's quarter hours before the plan begins with no event and no sleep in them: the minute of the day each began,
    # on your clock, and what you worked on in it. What a rule keeps free of a day counts the free time you've had.
    gone: list[tuple[int, tuple[EngineItem, ...]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.blocked is None:
            self.blocked = self.slots_covered((f.blocked_lo, f.blocked_hi) for f in self.fixed if f.blocks_time)
        if self.core is None:
            self.core = self.slots_covered(n.core for n in self.nights.values())
        if self.events is None:
            self.events = self.slots_covered(
                (f.start_utc, f.end_utc) for f in self.fixed if f.blocks_time and f.kind != "shove"
            )
        self.refresh_locks()

    def taken(self, item: EngineItem, s: int) -> bool:
        """Whether an event keeps the slot from this to-do: any that blocks it, but the ones whose time is for it."""
        return bool(self.blocked[s]) and s not in item.in_event

    def in_the_way(self, item: EngineItem, s: int) -> list[FixedOcc]:
        """The events that keep the slot from this to-do, never one whose time is for it: a class held for a reading,
        with another class over it, isn't during itself (24 Dec)."""
        lo, hi = int(self.grid.start[s]), int(self.grid.end[s])
        return [
            f for f in self.fixed
            if f.blocks_time and f.held_by != item.key and f.blocked_lo < hi and f.blocked_hi > lo
        ]  # fmt: skip

    def asleep_at(self, t: int) -> bool:
        """Whether UTC minute t is in a night's core: asleep, or in the morning routine after waking."""
        return any(lo <= t < hi for lo, hi in (n.core for n in self.nights.values()))

    def slots_covered(self, ranges: Any) -> np.ndarray:
        covered = np.zeros(self.grid.S, dtype=bool)
        for lo, hi in ranges:
            for s in self.grid.slots_overlapping(lo, hi):
                covered[s] = True
        return covered

    def refresh_locks(self) -> None:
        self.lock_owner = {s: it.key for it in self.items.values() for s in it.locked}

    def scale_of(self, s: int) -> DayScales:
        return self.scales[self.grid.slots[s].day]

    def multiplier(self, rule_name: str, rule_type: str) -> float:
        return 1.0 if rule_type in NEVER_LEARNED else self.multipliers.get(rule_name, 1.0)


class Solution:
    """A plan plus the arithmetic that recomputes every model variable from its slots alone (DESIGN §11.12)."""

    def __init__(self, problem: Problem, plan: Plan, any_groups: dict[str, tuple[tuple[str, int], ...]] | None = None):
        self.problem = problem
        self.slots = {k: tuple(sorted(plan.get(k, ()))) for k in problem.items}
        self.sets = {k: frozenset(v) for k, v in self.slots.items()}
        self.any_groups = any_groups if any_groups is not None else {}
        self.prefixes: dict[str, np.ndarray] = {}

    def placed(self, key: str) -> int:
        units = self.problem.grid.units
        return int(sum(units[s] for s in self.slots[key]))

    def over(self, key: str) -> int:
        item = self.problem.items[key]
        return max(0, item.need - self.placed(key)) if item.amount == "fixed" else 0

    def prefix(self, key: str) -> np.ndarray:
        """prefix[t] = units of `key` placed strictly before slot t."""
        if key not in self.prefixes:
            grid = self.problem.grid
            per_slot = np.zeros(grid.S + 1, dtype=np.int64)
            for s in self.slots[key]:
                per_slot[s + 1] = grid.units[s]
            self.prefixes[key] = np.cumsum(per_slot)
        return self.prefixes[key]

    def value(self, var: Any) -> int:
        kind = var[0]
        if kind == "x":
            return int(var[2] in self.sets[var[1]])
        if kind == "over":
            return self.over(var[1])
        if kind == "start":
            _, key, s = var
            return int(s in self.sets[key] and (s - 1) not in self.sets[key])
        if kind == "cum":
            return int(self.prefix(var[1])[var[2]])
        if kind == "any":
            return int(any(s in self.sets[k] for k, s in self.any_groups[var[1]]))
        raise KeyError(var)
