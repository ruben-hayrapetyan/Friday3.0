"""The allocator (DESIGN §13): how much of each item happens on which day over the coming weeks, and weekly quotas.

A linear program at day resolution, solved in two stages: lateness first, then pacing, whole-day prices and a
tie-break. Ties go as late as each item's pacing line and due date allow, so distant work isn't front-loaded into
this week; items with no due date go as early as possible. Dependencies are handled outside the LP: a dependent
item's first day moves to the day its source is far enough along, and the LP is solved again until nothing moves.
GLOP's simplex is single-threaded and deterministic, so the same input gives the same allocation.
"""

import math
from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from ortools.linear_solver import pywraplp

from friday.core.pace import DayScales, budget_factor
from friday.core.time import Grid
from friday.engine.problem import EngineItem
from friday.engine.rules import Rule
from friday.engine.rules.measures import Reserve, pace_of, pacing_fraction, window_share
from friday.engine.waits import Waits, topological

POINTS_PER_UNIT = 25  # the engine's 100 points per hour, over four 15-minute units
OVERFLOW_POINTS = 100_000  # per unit left unallocated: worse than any placement
DEPTH_LEAN = 0.01  # how much later, per link of a chain of waits, an item leans in the tie-break
TOLERANCE = 1e-6


@dataclass(frozen=True)
class AllocDay:
    date: date
    start_utc: int
    end_utc: int
    free_units: int  # the day minus blocking fixed items (with buffers) and the sleep core
    cap_units: int
    week: int
    scales: DayScales = field(default_factory=DayScales)


@dataclass(frozen=True)
class AllocatorInput:
    days: list[AllocDay]
    items: list[EngineItem]
    rules: list[Rule]  # prepared on the scheduler's problem, so scopes match as they do there
    now_utc: int
    horizon_days: int  # the scheduler's horizon; quotas cover its weeks
    horizon_end_utc: int
    utilization: float = 0.8
    pacing_weight: float = 2.0  # points per hour behind the pacing line, at each week boundary
    last_quotas: dict[str, dict[int, int]] = field(default_factory=dict)  # the current plan's, by item key and week


@dataclass
class Allocation:
    units: dict[str, list[float]]  # item key → units per day
    over: dict[str, float]
    capacity: list[int]  # what fixed work may fill each day: the room less what elastic and target items claim
    quotas: dict[str, dict[int, int]]  # item key → week → units
    # The room before those claims (DayRoom.all): the load ahead weighs every block against it, meals and goals too (15
    # Nov: a client's week read 1 h over with nothing late, their meals' and goals' blocks counted in its hours and
    # taken off its room as well).
    room: list[int]
    # Work that stops at a wall inside these days (wall_of: its due, when never planned after it) and has no room for
    # all of it before: the units that don't fit, by item key. Past the scheduler's days this is the plan's say on it.
    no_room: dict[str, int] = field(default_factory=dict)

    def claimed(self) -> list[int]:
        """Per day, what elastic and target items took from the room before fixed work was placed."""
        return [r - c for r, c in zip(self.room, self.capacity, strict=True)]

    def day_totals(self) -> list[float]:
        """The planned load per day, shown in the weekly view."""
        return [sum(units[d] for units in self.units.values()) for d in range(len(self.capacity))]


def usable_units(inp: AllocatorInput) -> list[int]:
    """The time that may be planned each day: utilization × free time, less what reserves keep free."""
    reserves = [r for r in inp.rules if isinstance(r, Reserve)]
    out = []
    for d, day in enumerate(inp.days):
        free = day.free_units
        for rule in reserves:
            if rule.on(day.date.weekday()):
                free -= min(rule.still(day.scales.reserve_free, d == 0), free)
        utilization = min(0.95, inp.utilization * day.scales.utilization)
        out.append(math.floor(utilization * free))
    return out


def day_capacities(inp: AllocatorInput) -> list[int]:
    """The work that may be planned each day: the usable time, up to the day's most."""
    return [min(day.cap_units, usable) for day, usable in zip(inp.days, usable_units(inp), strict=True)]


@dataclass(frozen=True)
class DayRoom:
    """One day's units, as `allocate` shares them out: what's claimed before fixed work is placed, and what's left."""

    beside: int  # claimed by what doesn't count toward the day's most: meals
    counted: int  # claimed by what does: weekly goals, other routines
    fixed: int  # what fixed work may fill, up to the day's most
    time: int  # the time left whatever the day's most: for fixed work that doesn't count toward it

    @property
    def all(self) -> int:
        """The room before those claims: what the load ahead weighs every block against, meals and goals too."""
        return self.beside + self.counted + self.fixed


def day_rooms(inp: AllocatorInput) -> list[DayRoom]:
    beside, counted = claims(inp)
    out = []
    for d, usable in enumerate(usable_units(inp)):
        meals = min(beside[d], usable)
        work = min(inp.days[d].cap_units, usable - meals)
        mine = min(counted[d], work)
        out.append(DayRoom(meals, mine, work - mine, usable - meals - mine))
    return out


class DayIndex:
    def __init__(self, days: list[AllocDay]):
        self.starts = [d.start_utc for d in days]
        self.end = days[-1].end_utc

    def __call__(self, t: int) -> int:
        """The day containing t: −1 before the first day, len(days) after the last."""
        return len(self.starts) if t >= self.end else bisect_right(self.starts, t) - 1


def day_due(day_of: DayIndex, due_utc: int) -> int:
    """The day work must be done by: the one holding the due's last minute before it. Due as a day begins (4am), the
    day before; read as the day it begins, that whole day after the due counted as on time."""
    return day_of(due_utc - 1)


def wall_of(item: EngineItem) -> int | None:
    """Where an item's work must stop, as the scheduler's slots stop (engine/prune.py): its cutoff (late work's last
    chance), and its due when it's never planned after it (a hard window: work pointless once late, an exam's prep).
    None: no wall, only prices for lateness."""
    walls = [t for t in (item.cutoff_utc, item.own_due if item.window_is_hard else None) if t is not None]
    return min(walls) if walls else None


def part_before(day: AllocDay, wall: int) -> float:
    """How much of a day is before `wall`: all of a day that ends by then, none of one that starts at or after it, and
    of the day it falls in, the part before it (an exam at 9am leaves its prep the morning, not the day)."""
    if day.end_utc <= wall:
        return 1.0
    if day.start_utc >= wall:
        return 0.0
    return (wall - day.start_utc) / max(1, day.end_utc - day.start_utc)


def claims(inp: AllocatorInput) -> tuple[list[int], list[int]]:
    """Units claimed each day before fixed work is placed: by what doesn't count toward the day's most, and by what
    does. Elastic items take their ideal amount; target items what's left of their target. What the goals ask for on a
    day is added up before it's rounded, and the running total is what's rounded, so a week sets aside its hours to the
    quarter hour (23 Dec, the audit: a goal already met still took its whole week from the days left, and an exam's prep
    was cut to 11 hours of 30 with 10 more free; five goals of an hour a week each, rounded on their own to nothing a
    day, took nothing)."""
    day_of = DayIndex(inp.days)
    n = len(inp.days)
    beside, counted, asked = [0] * n, [0] * n, [0.0] * n
    for item in inp.items:
        first = max(0, day_of(item.starts_utc if item.starts_utc is not None else inp.now_utc))
        if item.amount == "elastic" and first < n:
            (counted if item.capped else beside)[first] += item.ideal
        elif item.amount == "target" and item.due_utc is not None:
            for d, units in goal_by_day(inp, item, first, min(n, day_of(item.due_utc - 1) + 1)).items():
                asked[d] += units
    total = taken = 0.0
    for d, units in enumerate(asked):
        total += units
        mine = math.floor(total - taken + 0.5)
        counted[d] += mine
        taken += mine
    return beside, counted


def goal_by_day(inp: AllocatorInput, item: EngineItem, first: int, last: int) -> dict[int, float]:
    """What's left of what a goal's time asks for, as the plan counts it (`pace_of`), over the days from `first` up to
    `last`: more on a day whose pace asks for more, and evenly when none of those left asks for any."""
    due = item.due_utc or inp.now_utc
    left = max(0.0, item.target * window_share(item, inp.now_utc, due) * pace_of(item, due) - item.progress)
    asks = {d: budget_factor(inp.days[d].scales.target_amount, item.priority) for d in range(first, last)}
    whole = sum(asks.values())
    return {d: left * (ask / whole if whole > 0 else 1 / len(asks)) for d, ask in asks.items()}


def room_for_fixed(inp: AllocatorInput) -> list[int]:
    """What fixed work may fill each day: the room less what elastic and target items (meals, weekly goals) claim
    first, as `allocate` places it. Whatever asks how much fixed work fits counts this, so it fits where it's put."""
    return [room.fixed for room in day_rooms(inp)]


def allocate(inp: AllocatorInput, cancel: np.ndarray | None = None) -> Allocation:
    """Each item's units a day. Spaced waits settle their ready days over rounds; a raised `cancel` stops after the
    round it's in (a replaced plan's had run every round, minutes on a user's week, 20 Nov): its plan isn't kept."""
    rooms = day_rooms(inp)
    caps = [room.fixed for room in rooms]
    day_of = DayIndex(inp.days)
    todo = [it for it in inp.items if it.amount == "fixed" and it.need > 0]
    ready: dict[str, int] = {}
    units: dict[str, list[float]] = {}
    over: dict[str, float] = {}
    # A ready day only ever moves later, so this settles; each round can delay at most one more chain link.
    for _ in range(len(todo) + 1):
        units, over = AllocatorLP(inp, caps, day_of, todo, ready).solve()
        later = ready_days(todo, units, ready)
        if later == ready or (cancel is not None and cancel[0]):
            break
        ready = later
    return Allocation(units, over, caps, quotas(inp, todo, units), [r.all for r in rooms], no_room(inp, todo, over))


def no_room(inp: AllocatorInput, todo: list[EngineItem], over: dict[str, float]) -> dict[str, int]:
    """Whole units of walled work that don't fit before a wall inside the allocator's days. A wall past them says
    nothing: what doesn't fit is only past the forecast's weeks."""
    end = inp.days[-1].end_utc if inp.days else inp.now_utc
    out = {}
    for item in todo:
        wall = wall_of(item)
        if wall is not None and wall <= end and (units := round(over.get(item.key, 0.0))) > 0:
            out[item.key] = units
    return out


def chain_depths(todo: list[EngineItem]) -> dict[str, int]:
    """How many links each item is down its chain of waits (0: it waits on nothing here)."""
    keys = {it.key: it for it in todo}
    depth: dict[str, int] = {}

    def of(key: str, seen: frozenset[str]) -> int:
        if key not in depth:
            sources = [d.key for d in keys[key].depends_on if d.key in keys and d.key not in seen]
            depth[key] = 1 + max((of(s, seen | {key}) for s in sources), default=-1)
        return depth[key]

    for key in keys:
        of(key, frozenset())
    return depth


def ready_days(todo: list[EngineItem], units: dict[str, list[float]], ready: dict[str, int]) -> dict[str, int]:
    """For each item that waits with a lag ("a day after"), the first day after its sources are far enough along,
    plus the lag. Waits without one aren't held to days here (17 Nov: a day for each link of a chain of short steps
    stretched it past its due): keep_behind_sources keeps them behind, and the scheduler after."""
    out = dict(ready)
    for item in todo:
        for dep in item.depends_on:
            if dep.key not in units or dep.required == 0 or dep.lag_min == 0:
                continue  # without a lag, keep_behind_sources holds the order and the scheduler the rest (17 Nov)
            done, day = 0.0, len(units[dep.key])
            for d, amount in enumerate(units[dep.key]):
                done += amount
                if done >= dep.required - TOLERANCE:
                    day = d + 1  # the source may end late in its day: the lag counts from the next
                    break
            day += math.ceil(dep.lag_min / 1440)
            out[item.key] = max(out.get(item.key, 0), day)
    return out


def effective_due_days(todo: list[EngineItem], day_of: DayIndex, caps: list[int]) -> dict[str, int | None]:
    """Due days, with a dependency source due early enough for its dependents to follow (after the lag) in time."""
    due = {it.key: day_due(day_of, it.due_utc) if it.due_utc is not None else None for it in todo}
    typical_cap = max(1.0, sum(caps) / len(caps))
    for _ in range(len(todo)):
        changed = False
        for item in todo:
            for dep in item.depends_on:
                own = due[item.key]
                if dep.key not in due or own is None:
                    continue
                # whole days the dependent needs after it: a dependent can start the day its source ends, so a
                # short step costs its source no day of its own (17 Nov: a chain of 45-minute steps "due" a week early)
                needed = own - math.ceil(dep.lag_min / 1440) - math.floor(item.need / typical_cap)
                current = due[dep.key]
                if current is None or needed < current:
                    due[dep.key] = needed
                    changed = True
        if not changed:
            break
    return due


def held(amount: float, last: int | None) -> int:
    """A week's share in quarter hours: the last plan's while the amount is within a quarter hour of it, or rounded."""
    return last if last is not None and abs(amount - last) < 1 else round(amount)


def quotas(inp: AllocatorInput, todo: list[EngineItem], units: dict[str, list[float]]) -> dict[str, dict[int, int]]:
    """Weekly quotas inside the scheduler's horizon, for items due after it; due inside, `late_work` acts. Each is a
    share the plan can meet (23 Dec, the audit): it's a deadlines rule, so one that can't be met reads as late work when
    nothing is, and the plan then gives up what it keeps while nothing is late."""
    far = {item.key: item for item in todo if item.due_utc is not None and item.due_utc > inp.horizon_end_utc}
    weekly: dict[str, dict[int, float]] = {key: {} for key in far}
    for key, per_week in weekly.items():
        for d in range(min(inp.horizon_days, len(inp.days))):
            week = inp.days[d].week
            per_week[week] = per_week.get(week, 0.0) + units[key][d]
    lend_to_sources(far, weekly)
    out: dict[str, dict[int, int]] = {}
    for key, item in far.items():
        last = inp.last_quotas.get(key, {})
        whole = item.shape == "one_sitting"
        shares = one_sitting_share(item, weekly[key], last) if whole else split_shares(item, weekly[key], last)
        if shares:
            out[key] = shares
    return after_sources(far, out)


def sources_first(far: Mapping[str, EngineItem]) -> list[str]:
    waits = Waits({k: tuple(d.key for d in it.depends_on if d.key in far) for k, it in far.items()})
    return topological(waits, list(far))[0]


def lend_to_sources(far: Mapping[str, EngineItem], weekly: dict[str, dict[int, float]]) -> None:
    """What waits gives its time to what it waits for, from the first week on, until that's done: the forecast keeps
    both as far along as each other, but none of the one can be worked on before all of the other is (24 Dec, the audit:
    a 20-hour paper that waited for an hour's interview, both due weeks away, had 6 hours in the plan and the interview
    none, so nothing at all was planned, and the plan read as late)."""
    order = sources_first(far)
    behind: dict[str, set[str]] = {key: set() for key in far}  # what waits for each, and what waits for that
    for key in reversed(order):
        for dep in far[key].depends_on:
            if dep.key in far and dep.required > 0:
                behind[dep.key] |= {key} | behind[key]
    for key in order:
        asked = [d.required for k in behind[key] for d in far[k].depends_on if d.key == key]
        mine = weekly[key]
        short = max(asked, default=0) - sum(mine.values())
        for week in sorted(mine):
            for other in (k for k in order if k in behind[key]):
                lent = min(short, weekly[other][week])
                if lent > 0:
                    weekly[other][week] -= lent
                    mine[week] += lent
                    short -= lent


def one_sitting_share(item: EngineItem, per_week: Mapping[int, float], last: Mapping[int, int]) -> dict[int, int]:
    """A one-sitting to-do has all of its time in one week, the first by whose end half of it is allocated, or no share:
    most of it is after the plan's days (23 Dec, the audit: half an hour in each of two weeks, which one sitting can't
    be, or a quarter hour of an hour's call planned as if that were all of it). The last plan's week holds within a
    quarter hour of that, as a split to-do's shares do."""
    half, before = item.need / 2, 0.0
    chosen = None
    for week, amount in sorted(per_week.items()):
        if week in last and before < half + 1 and before + amount > max(half - 1, TOLERANCE):
            return {week: item.need}
        if chosen is None and before + amount >= half - TOLERANCE:
            chosen = week
        before += amount
    return {} if chosen is None else {chosen: item.need}


def split_shares(item: EngineItem, per_week: Mapping[int, float], last: Mapping[int, int]) -> dict[int, int]:
    """Each week's share in quarter hours. A share holds unless it's a whole quarter hour off (24 Nov, the user's
    Laundry): rounded afresh each tick, a share near a half moved a quarter hour each way as today's free time shrank by
    the minute, a to-do came and went whole (its first quarter hour is a whole sitting), and work turned late and back
    with nothing changed. Together they never come to more than the work there is, and one shorter than the to-do's
    shortest piece joins the week with the most: planned on its own, a whole piece took its time from the others'."""
    amounts = dict(per_week)
    shares = {week: held(amount, last.get(week)) for week, amount in amounts.items()}
    shares = {week: units for week, units in shares.items() if units > 0}
    while shares:
        short = min(shares, key=lambda w: (shares[w], w))
        if sum(shares.values()) > item.need:
            most_over = max(shares, key=lambda w: (shares[w] - amounts[w], w))
            shares[most_over] -= 1
            if shares[most_over] == 0:
                del shares[most_over]
        elif len(shares) > 1 and shares[short] < item.min_chunk:
            del shares[short]
            into = max(shares, key=lambda w: (shares[w], -w))
            amounts[into] += amounts[short]
            shares[into] = held(amounts[into], last.get(into))
        else:
            break
    return shares


def after_sources(far: Mapping[str, EngineItem], shares: dict[str, dict[int, int]]) -> dict[str, dict[int, int]]:
    """What waits has its shares from the week its sources' shares are done in: earlier ones join that week, and when
    they aren't done inside the plan's days, or have no share at all, nothing after them can be. Work with no due, or
    due inside the plan's days, has no share because the plan has it anyway."""
    for key in sources_first(far):
        for dep in far[key].depends_on:
            own = shares.get(key)
            if own is None or dep.required == 0 or dep.key not in far:
                continue
            done, ready = 0, None
            for week, units in sorted(shares.get(dep.key, {}).items()):
                done += units
                if done >= dep.required:
                    ready = week
                    break
            if ready is None:
                del shares[key]
                continue
            joined = sum(units for week, units in own.items() if week <= ready)
            shares[key] = {w: u for w, u in own.items() if w > ready} | ({ready: joined} if joined else {})
    return shares


def lp_solver() -> pywraplp.Solver:
    """HiGHS, quiet (it prints its banner on every solve otherwise; the call says False and silences it anyway), else
    GLOP. On a user's 103 tasks and 492 links HiGHS took half GLOP's time, ten times less on a week shaped like it,
    to the same scores (20 Nov); where two allocations score the same, it may pick the other."""
    highs = pywraplp.Solver.CreateSolver("HIGHS")
    if highs is None:
        return pywraplp.Solver.CreateSolver("GLOP")
    highs.SetSolverSpecificParametersAsString("output_flag=false")
    return highs


class AllocatorLP:
    def __init__(self, inp: AllocatorInput, caps: list[int], day_of: DayIndex, todo: list[EngineItem],
                 ready: dict[str, int]):  # fmt: skip
        self.inp, self.caps, self.day_of, self.todo = inp, caps, day_of, todo
        self.A = len(caps)
        self.time = [room.time for room in day_rooms(inp)]
        self.capped = {item.key: item.capped for item in todo}
        self.lp = lp_solver()
        self.effective_due = self.aimed_for(effective_due_days(todo, day_of, caps))
        self.day_prices = self.whole_day_prices()
        self.y: dict[tuple[str, int], pywraplp.Variable] = {}
        self.over: dict[str, pywraplp.Variable] = {}
        for item in todo:
            self.add_item(item, ready.get(item.key, 0))
        self.keep_behind_sources()
        by_day: dict[int, tuple[list[pywraplp.Variable], list[pywraplp.Variable]]] = {}
        for (key, d), v in self.y.items():  # once, not the whole table again for each day
            by_day.setdefault(d, ([], []))[0 if self.capped[key] else 1].append(v)
        for d, (counted, beside) in sorted(by_day.items()):
            self.lp.Add(self.lp.Sum(counted) <= caps[d])
            if beside:  # what doesn't count toward the day's most still takes its time
                self.lp.Add(self.lp.Sum(counted + beside) <= self.time[d])

    def aimed_for(self, due: dict[str, int | None]) -> dict[str, int | None]:
        """Work you aim to finish some days early (a project's Finish early) aims for that day here, so the days are
        laid out to meet it when there's room; its due still bounds the hard lateness (17 Nov, the sweep: 3 hours
        planned after the aim with Monday left empty: only the scheduler's small price knew of it)."""
        early = [r for r in self.inp.rules if getattr(r, "type", None) == "finish_early"]  # those built are on
        out = dict(due)
        for item in self.todo:
            days = max((r.p.days for r in early if r.applies(item)), default=0)
            if days and out.get(item.key) is not None:
                out[item.key] = max(0, int(out[item.key]) - math.ceil(days))  # type: ignore[arg-type]
        return out

    def keep_behind_sources(self) -> None:
        """A dependent is never further along, as a share of its work, than what it waits on, day by day. The ready
        days only ever move later, so without this a source first placed on its due day pinned its dependents after
        the due, with weeks of room before it (17 Nov: a chain due after a busy weekend came out late).

        Said with each item's running total, one variable a day, so a link compares two of them: summed afresh for
        every link and every day, a user's 492 links over 84 days were 40,000 rows and 41 million terms, rebuilt each
        of 12 rounds, and a plan took three minutes (20 Nov). A day neither total moves would repeat the day before.

        A spaced wait ("a day after") keeps it behind its source as it was the gap before: the rounds still hold its
        ready day, but laid out in order from the first they settled in 2 rounds, not 12, on that user's week (to the
        same scores; where two allocations score the same, it may pick the other)."""
        needs = {it.key: it.need for it in self.todo}
        totals: dict[str, list[pywraplp.Variable | None]] = {}
        for item in self.todo:
            for dep in item.depends_on:
                if dep.key not in needs or dep.required == 0 or needs[dep.key] <= 0:
                    continue
                gap = math.ceil(dep.lag_min / 1440) + (1 if dep.lag_min > 0 else 0)  # as its ready day: the next, + lag
                mine = totals.get(item.key) or totals.setdefault(item.key, self.running_total(item.key))
                theirs = totals.get(dep.key) or totals.setdefault(dep.key, self.running_total(dep.key))
                said: tuple[object, object] = (None, None)  # identity: == on a variable makes a constraint
                for d in range(self.A):
                    back = theirs[d - gap] if d - gap >= 0 else None
                    if mine[d] is None or (mine[d] is said[0] and back is said[1]):
                        continue
                    said = (mine[d], back)
                    if back is None:
                        self.lp.Add(mine[d] <= 0)
                    else:
                        self.lp.Add(mine[d] * needs[dep.key] <= back * item.need)
                    continue
                    self.lp.Add(mine[d] * needs[dep.key] <= theirs[d] * item.need if theirs[d] is not None else
                                mine[d] <= 0)  # fmt: skip

    def running_total(self, key: str) -> list[pywraplp.Variable | None]:
        """An item's work up to and including each day: None before its first day, its first day's own variable,
        then a new one each day it can have work, the day before's on a day it can't."""
        out: list[pywraplp.Variable | None] = []
        total = None
        for d in range(self.A):
            today = self.y.get((key, d))
            if today is not None:
                if total is None:
                    total = today
                else:
                    summed = self.lp.NumVar(0, self.lp.infinity(), "")
                    self.lp.Add(summed == total + today)
                    total = summed
            out.append(total)
        return out

    def whole_day_prices(self) -> dict[str, list[float]]:
        """Per item, the summed points per unit on each day from rules with a whole-day price (inf = forbidden)."""
        priced = [(r, [r.day_price(day.date) for day in self.inp.days]) for r in self.inp.rules]
        priced = [(r, prices) for r, prices in priced if any(prices)]
        out = {}
        for item in self.todo:
            row = [0.0] * self.A
            for rule, prices in priced:
                if rule.applies(item):
                    row = [a + rule.effective_weight * p * POINTS_PER_UNIT for a, p in zip(row, prices, strict=True)]
            out[item.key] = row
        return out

    def add_item(self, item: EngineItem, ready_day: int) -> None:
        """An item's days: from its release (and the day what it waits for is far enough along) up to its wall, if it
        has one. Work never planned after its due stops there, as in the scheduler: priced only, the days after an
        exam held its prep's overflow, so its finish read days after the exam ("Prep runs past the exam") and the weeks
        after counted hours that would never be worked (8 Dec, the user: "do the cutoff"). What doesn't fit before the
        wall is overflow: no room."""
        released = max(0, self.day_of(item.starts_utc)) if item.starts_utc is not None else 0
        wall = wall_of(item)
        last = self.A if wall is None else min(self.A, self.day_of(wall - 1) + 1)
        for d in range(max(released, ready_day), last):
            most = self.caps[d] if item.capped else self.time[d]
            room = most * (1.0 if wall is None else part_before(self.inp.days[d], wall))
            if room > 0 and self.day_prices[item.key][d] != math.inf:
                self.y[item.key, d] = self.lp.NumVar(0, min(room, item.need), "")
        self.over[item.key] = self.lp.NumVar(0, item.need, "")
        self.lp.Add(self.lp.Sum(self.days_of(item.key)) + self.over[item.key] == item.need)

    def days_of(self, key: str, before: int | None = None) -> list[pywraplp.Variable]:
        stop = self.A if before is None else max(0, min(before, self.A))
        return [self.y[key, d] for d in range(stop) if (key, d) in self.y]

    def lateness(self) -> dict[pywraplp.Variable, float]:
        """Stage 1: hard work on days after its due day, and overflow of items due inside the window."""
        terms: dict[pywraplp.Variable, float] = {}
        for item in self.todo:
            if item.firmness != "hard" or item.due_utc is None:
                continue
            due_day = day_due(self.day_of, item.due_utc)
            for d in range(max(0, due_day) + 1, self.A):
                if (item.key, d) in self.y:
                    terms[self.y[item.key, d]] = item.importance * (d - due_day)
            if due_day < self.A:
                terms[self.over[item.key]] = item.importance * (self.A - due_day + 2)
        return terms

    def shape(self) -> dict[pywraplp.Variable, float]:
        """Stage 2: pacing deficits, soft lateness, whole-day prices, overflow and the tie-break."""
        points = self.inp.pacing_weight * POINTS_PER_UNIT
        terms = dict.fromkeys(self.pacing(), points)
        depth = chain_depths(self.todo)
        for item in self.todo:
            due_day = self.effective_due[item.key]
            terms[self.over[item.key]] = OVERFLOW_POINTS
            for d in range(self.A):
                v = self.y.get((item.key, d))
                if v is None:
                    continue
                price = self.day_prices[item.key][d]
                if due_day is not None and d > due_day:
                    price += POINTS_PER_UNIT * item.importance * (d - due_day)
                # as late as the due date and pacing allow; what waits on more, a little later still, so what waits on
                # nothing (a free step, a chain's first) fills a pace first (17 Nov: free steps were left for last)
                terms[v] = price + (-d * (1 + DEPTH_LEAN * depth[item.key]) if due_day is not None else d)
        return terms

    def pacing(self) -> list[pywraplp.Variable]:
        """Units behind each pacing line at every seventh day boundary: a project's steps on one line together, from
        the first's start to the last due, so steps that wait follow it with the rest (17 Nov: a line per step left a
        chain's later steps nothing to follow); other items on their own."""
        groups: dict[object, list[EngineItem]] = {}
        for item in self.todo:
            if item.pacing != "none" and item.due_utc is not None:
                groups.setdefault(
                    ("project", item.project, item.pacing) if item.project is not None else item.key, []
                ).append(item)
        deficits = []
        for members in groups.values():
            total = sum(it.need + it.progress for it in members)
            done = sum(it.progress for it in members)
            starts = [it.pacing_start_utc if it.pacing_start_utc is not None else self.inp.now_utc for it in members]
            due = max(it.due_utc for it in members if it.due_utc is not None)
            for b in range(7, self.A + 1, 7):
                t = self.inp.days[b].start_utc if b < self.A else self.inp.days[-1].end_utc
                behind = pacing_fraction(members[0].pacing, min(starts), due, t) * total - done
                if behind <= 0:
                    continue
                deficit = self.lp.NumVar(0, total, "")
                placed = [v for it in members for v in self.days_of(it.key, before=b)]
                self.lp.Add(deficit >= behind - self.lp.Sum(placed))
                deficits.append(deficit)
        return deficits

    def minimize(self, terms: dict[pywraplp.Variable, float]) -> float:
        objective = self.lp.Objective()
        objective.Clear()
        for v, coefficient in terms.items():
            objective.SetCoefficient(v, coefficient)
        objective.SetMinimization()
        status = self.lp.Solve()
        if status != pywraplp.Solver.OPTIMAL:
            raise RuntimeError(f"the allocator's LP ended with status {status}")
        return objective.Value()

    def solve(self) -> tuple[dict[str, list[float]], dict[str, float]]:
        late = self.lateness()
        if late:
            least = self.minimize(late)
            self.lp.Add(self.lp.Sum([c * v for v, c in late.items()]) <= least + TOLERANCE * max(1.0, least))
        self.minimize(self.shape())
        units = {it.key: [self.y[it.key, d].solution_value() if (it.key, d) in self.y else 0.0 for d in range(self.A)]
                 for it in self.todo}  # fmt: skip
        return units, {k: v.solution_value() for k, v in self.over.items()}


def apply_quotas(
    items: Iterable[EngineItem], allocation: Allocation, horizon_end_utc: int, grid: Grid | None = None
) -> None:
    """Each item's quotas; work due past the horizon is capped at them, and at the time you gave it (`put_by_week`)."""
    for item in items:
        item.quotas = dict(allocation.quotas.get(item.key, {}))
        if item.amount == "fixed" and item.due_utc is not None and item.due_utc > horizon_end_utc:
            put = put_by_week(item, grid) if grid is not None else {}
            if put and (item.shape == "one_sitting" or item.parted):
                item.quotas = {}  # it's where you put it, whole
                continue
            # Work due after the horizon goes in only as its quotas say: costing nothing either way, the rest
            # turned up as stray half hours of readings due three weeks later (M15).
            quota = sum(item.quotas.values())
            room = max(quota, item.min_chunk) if quota else 0
            # What you put on the calendar stays, as part of that week's share or past it.
            fits = item.need - sum(put.values())
            for week in sorted(item.quotas):
                more = max(0, min(item.quotas[week] - put.get(week, 0), fits))
                fits -= more
                item.quotas[week] = min(item.quotas[week], put.get(week, 0) + more)
            asked = sum(max(item.quotas.get(week, 0), put.get(week, 0)) for week in {*item.quotas, *put})
            item.need = min(item.need, max(room, asked))


def put_by_week(item: EngineItem, grid: Grid) -> dict[int, int]:
    """The units of the time you gave an item yourself, by week: locked there, dragged there, or its timer running (23
    Dec, the audit: only locks counted, so a paper due in four weeks dragged to 3pm, or being worked on, had its block
    taken away at the next plan). Only where it may go: a pin over an event asks for no time elsewhere."""
    out: dict[int, int] = {}
    for s in (item.locked | item.preferred | item.held) & item.allowed_set:
        week = grid.slots[s].week
        out[week] = out.get(week, 0) + int(grid.units[s])
    return out
