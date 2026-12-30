"""The scheduler pipeline (DESIGN §11.6): construct → repair → fallback (ordered by size) → anneal.

Every plan it returns is valid; an item complete and on time in the start plan is never made late. The result is
evaluated independently before it is returned, and any disagreement with the kernel raises: that is a bug.
"""

import itertools
import threading
import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import numpy as np

from friday.core.time import UNIT_MIN
from friday.core.together import side_by_side
from friday.engine.checker import check
from friday.engine.compile import Compiled, compile_problem
from friday.engine.construct import construct, fewest_late_order, prepare_start
from friday.engine.evaluate import Evaluation, evaluate
from friday.engine.executor import remaining_minutes
from friday.engine.gaps import closed_gaps
from friday.engine.kernel import init_state, new_state, protected_items, total_violations
from friday.engine.late_anyway import count_in_full, weigh_late_anyway
from friday.engine.problem import STAGES, Problem
from friday.engine.repair import MEALS_KEPT, deadline_value, repair
from friday.engine.sampler import ChainOutcome, SamplerConfig, anneal, least_late, rank

if TYPE_CHECKING:
    from friday.engine.cpsat_deadlines import FallbackResult

CANCEL_POLL_S = 0.05


class EngineBug(RuntimeError):
    """The kernel and the evaluator disagree, or a returned plan breaks a wall."""


@dataclass(frozen=True)
class StepBudget:
    max_items: int
    cold: int
    warm: int


@dataclass(frozen=True)
class SchedulerConfig:
    sampler: SamplerConfig
    step_budgets: tuple[StepBudget, ...]
    warm_t0: float = 0.01
    repair_steps: int = 50_000
    fallback_threshold: int = 60
    fallback_s: float = 5.0
    fallback_overload_s: float = 15.0
    fallback_overload_warm_s: float = 5.0
    fallback_warm_s: float = 1.0
    fallback_workers: int = 8
    use_fallback: bool = True
    # A plan made afresh starts from this many repaired starts, the chains shared among them, and keeps the best (C91):
    # on a packed week the start decided how many meals were cut and what went unplanned, the chain count barely did.
    starts: int = 4
    rounds: int = 8  # of searching, at most: each from the best plans of the last, while one betters the plan
    # The moves' weights while a late start is repaired, where they differ from the search's.
    repair_weights: dict[str, float] | None = None
    # and while the rest of a plan settles round one-sitting work given a space (`sittings_placed`).
    settling_weights: dict[str, float] | None = None

    @property
    def mending(self) -> dict[str, float]:
        return self.repair_weights or self.sampler.move_weights

    @property
    def settling(self) -> dict[str, float]:
        return self.settling_weights or self.sampler.move_weights


@dataclass
class Schedule:
    plan: dict[str, tuple[int, ...]]
    owner: np.ndarray
    evaluation: Evaluation
    protected: list[str]
    demoted_locks: list[str]
    chains: int
    steps_per_chain: int
    fallback: str  # none | first | after (and whether it helped: cpsat-better, cpsat-same, timeout…)
    seconds: dict[str, float] = field(default_factory=dict)
    deadlines_after: dict[str, int] = field(default_factory=dict)  # the deadlines value after each step
    cancelled: bool = False
    least: int = 0  # the least lateness any plan could have (least.py), worked out when some was late
    no_less_late: bool = False  # some work is late, and no plan could make it less late: proven, else False

    @property
    def stage_values(self) -> dict[str, int]:
        return self.evaluation.stage_values


def step_budget(config: SchedulerConfig, n_items: int, warm: bool) -> int:
    for budget in config.step_budgets:
        if n_items <= budget.max_items:
            return budget.warm if warm else budget.cold
    last = config.step_budgets[-1]
    return last.warm if warm else last.cold


def items_late(c: Compiled, owner: np.ndarray) -> int:
    plan = c.plan_from_owner(owner)
    return len(evaluate(c.problem, plan).deadline_misses)


def schedule(
    problem: Problem,
    config: SchedulerConfig,
    warm: bool = False,
    cancel: np.ndarray | None = None,
    overloaded: bool = False,
    keep: bool = True,
) -> Schedule:
    """Plan `problem`. A warm replan starts from the items' current slots and anneals from a low temperature.

    `overloaded` is the executor's verdict that the hard deadlines can't all be met; it gives the fallback longer.
    `keep`: the plan you have stands unless the new one is better (not when you picked another way on purpose).
    """
    seconds: dict[str, float] = {}
    began = clock = time.perf_counter()
    cancel = np.zeros(1, dtype=np.int64) if cancel is None else cancel
    start = prepare_start(problem, current_owner(problem) if warm else None)
    c, owner = start.c, start.owner
    trace = {"construct": deadline_value(c, owner)}
    least = c.least if trace["construct"] else 0  # before the starts, which share it
    seconds["construct"], clock = time.perf_counter() - clock, time.perf_counter()
    # Several starts, each repaired with its own seed (in parallel: the kernel runs without the GIL). Warm: the plan you
    # have is the one start; with work late in it, every start of a plan made afresh is tried beside it, and searched
    # from where it's less late: from a poor plan alone a replan stayed about as late as it was (24 Dec).
    seeds = [
        config.sampler.seed + START_SEED_STEP * k for k in range(max(1, min(config.starts, config.sampler.chains)))
    ]
    begin = [(owner, warm, seeds[0])]
    if not warm:
        begin = [(owner, False, seed) for seed in seeds]
    elif could_be_less_late(c, owner):
        afresh = construct(c)
        begin += [(afresh, False, seed) for seed in seeds]
    begun = side_by_side(lambda b: started(c, b[0], config, cancel, b[1], b[2]), begin, len(begin))
    if warm:
        yours = deadline_value(c, begun[0][0])
        begun = [begun[0], *(b for b in begun[1:] if deadline_value(c, b[0]) < yours)]
    owners = [o for o, _ in begun]
    extra: list[np.ndarray] = []
    if warm and (have := plan_you_have(c)) is not None and stage_values(c, have) < stage_values(c, owners[0]):
        # The plan you have, as it stands, is better than the start made from it (what it had left out put back and
        # repaired), so one more chain searches from it: it used to stand only when nothing the search found beat
        # it, and then stood whole, so no replan could better it a block at a time (14 Nov: a half hour at 1:45am,
        # with an evening beside the laundry free, kept by every replan for being the plan you have). The other
        # chains still search from the start, which can find what neither has.
        extra = [have]
        trace["kept"] = deadline_value(c, have)
    if (on := with_what_youre_on(c, owners[0])) is not None:
        extra.append(on)
    first = min(range(len(owners)), key=lambda k: deadline_value(c, owners[k]))  # the least late start, the fallback's
    trace |= begun[first][1]
    owner = owners[first]
    seconds["repair"], clock = time.perf_counter() - clock, time.perf_counter()
    steps = step_budget(config, len(problem.items), warm)
    small = len(problem.items) <= config.fallback_threshold
    fallback = "none"
    if small and could_be_less_late(c, owner):
        owner, fallback = deadline_fallback(c, owner, config, cancel, "first", warm, overloaded)
        trace["fallback"] = deadline_value(c, owner)
        owners[first] = owner
    seconds["fallback"] = time.perf_counter() - clock
    clock = time.perf_counter()
    outcomes, protected = sample_from(c, owners, config, steps, warm, cancel, extra)
    owner = outcomes[0].owner
    trace["anneal"] = deadline_value(c, owner)
    seconds["anneal"] = time.perf_counter() - clock
    if not small and could_be_less_late(c, owner):
        clock = time.perf_counter()
        candidate, fallback = deadline_fallback(c, owner, config, cancel, "after", warm, overloaded)
        trace["fallback"] = deadline_value(c, candidate)
        if deadline_value(c, candidate) < deadline_value(c, owner):
            warm_steps = step_budget(config, len(problem.items), True)
            outcomes, protected = sample_from(c, [candidate], config, warm_steps, True, cancel)
            owner = outcomes[0].owner
        seconds["fallback"] += time.perf_counter() - clock
    owner = sittings_placed(c, owner, config, step_budget(config, len(problem.items), True), cancel)
    if keep and (kept := better_kept(c, owner)) is not None:  # warm or the nightly cold one: yours stands
        owner, protected = kept, []
    owner = dated_first(c, owner, cancel)
    owner = closed_gaps(c, owner, cancel)
    result = verified(c, owner, protected, fallback, start.demoted, seconds, config, steps)
    result.cancelled = bool(cancel[0])
    result.least = least
    result.no_less_late = no_less_late(c, owner)
    result.deadlines_after = trace | {"final": result.stage_values["deadlines"]}
    seconds["total"] = time.perf_counter() - began
    return result


def could_be_less_late(c: Compiled, owner: np.ndarray) -> bool:
    """Some work is late, and more so than it need be as far as is known (Compiled.least)."""
    late = deadline_value(c, owner)
    return late > 0 and late > c.least


def no_less_late(c: Compiled, owner: np.ndarray) -> bool:
    """Some work is late, and it's proven that no plan is less late: every late hour counted in full, those of work
    late whatever the plan too (engine/late_anyway.py)."""
    if deadline_value(c, owner) == 0:
        return False
    problem, plan = c.problem, c.plan_from_owner(owner)
    if any(i.late_share < 1 for i in problem.items.values()):
        count_in_full(problem)
        c = compile_problem(problem)
        proven = no_less_late(c, c.owner_from_plan(plan))
        weigh_late_anyway(problem)
        return proven
    st = new_state(c.m)
    init_state(c.m, st, owner)
    return 0 < int(st.stage_value[0] - st.besides_late[0]) <= c.least


def due_order(c: Compiled, owner: np.ndarray, config: SchedulerConfig, cancel: np.ndarray) -> np.ndarray | None:
    """A warm plan with work late, its deadline work placed again by due: the hard items due by the last late one's due
    taken out and put back in `fewest_late_order` (earliest due first, as many on time as can be), the rest of the
    plan kept; returned only when it's less late. A warm start keeps where things were and the anneal moves a few
    slots at a time, so it couldn't trade two mornings: work due tonight kept the morning while work due at noon went
    19 hours late (CS 2091's pre-lab and CUAI's papers, 26 Oct). Locks stay where they are."""
    misses = set(evaluate(c.problem, c.plan_from_owner(owner)).deadline_misses)
    M, items = c.m, c.problem.items
    dues = [items[k].due_utc for k in misses if items[k].due_utc is not None]
    if not dues:
        return None
    latest = max(dues)
    index = {k: i for i, k in enumerate(c.keys)}
    moving = {
        k for k, item in items.items() if M.hard_due[index[k]] and item.due_utc is not None and item.due_utc <= latest
    }
    base = owner.copy()
    for s in range(M.S):
        if base[s] >= 0 and c.keys[base[s]] in moving and not M.locked[base[s], s]:
            base[s] = -1
    other = construct(c, base, only=moving, order=fewest_late_order(c))
    other = repair(c, other, config.repair_steps, config.sampler.seed, config.mending, cancel)
    if not valid(c, other) or deadline_value(c, other) >= deadline_value(c, owner):
        return None
    return other


def meals_first(
    c: Compiled, owner: np.ndarray, config: SchedulerConfig, cancel: np.ndarray, seed: int | None = None
) -> np.ndarray | None:
    """Meals short of their minimum placed first: each in the free run nearest its own window (inside it first), what
    work sat there and in its travel taken out and placed again after; returned when it scores better. A plan with work
    where dinner could go couldn't trade the two a slot at a time, so lunch and dinner stayed off the plan.

    C92: meals kept by a wellbeing rule too (the default's "a meal below its minimum is a skipped meal"), not only by a
    deadlines one, and whether or not work is late: on a packed week with nothing late it had never run, and every
    week-two meal was skipped. The work put back is repaired with meals counted (MEALS_KEPT), with this start's seed."""
    M, problem = c.m, c.problem
    index = {k: i for i, k in enumerate(c.keys)}
    kept = [r for r in problem.rules if r.stage in ("deadlines", "wellbeing") and r.type == "elastic_shortfall"]
    meals = [
        k for k, item in problem.items.items() if item.meal_window is not None and any(r.applies(item) for r in kept)
    ]
    held = {k: int(sum(M.units[s] for s in range(M.S) if owner[s] == index[k])) for k in meals}
    short = [k for k in meals if held[k] < problem.items[k].min]
    if not short:
        return None
    base, moved = owner.copy(), set()

    def clear(s: int) -> bool:
        i = int(base[s])
        if i < 0:
            return True
        if M.locked[i, s] or problem.items[c.keys[i]].meal_window is not None:
            return False
        moved.add(c.keys[i])
        base[s] = -1
        return True

    for k in short:
        i, item = index[k], problem.items[k]
        lo, hi = item.meal_window  # type: ignore[misc]
        for s in range(M.S):
            if base[s] == i and not M.locked[i, s]:
                base[s] = -1
        starts = sorted(
            item.allowed, key=lambda s: (max(0, lo - int(c.problem.grid.start[s]), int(c.problem.grid.end[s]) - hi), s)
        )
        for start in starts:
            run, units = [], 0
            for s in range(start, M.S):
                if s not in item.allowed_set or (base[s] >= 0 and not can_clear(problem, c, base, s)):
                    break
                run.append(s)
                units += int(M.units[s])
                if units >= item.min:
                    break
            if units < item.min:
                continue
            travel = [
                *range(max(0, run[0] - item.travel_before), run[0]),
                *range(run[-1] + 1, min(M.S, run[-1] + 1 + item.travel_after)),
            ]
            for s in run + [t for t in travel if not problem.blocked[t]]:
                clear(s)
            for s in run:
                base[s] = i
            break
    for s in range(M.S):
        if base[s] >= 0 and c.keys[base[s]] in moved and not M.locked[base[s], s]:
            base[s] = -1
    other = construct(c, base, only=moved, order=fewest_late_order(c))
    seed = config.sampler.seed if seed is None else seed  # each start its own (C92): one seed's repair dropped meals
    other = repair(c, other, config.repair_steps, seed, config.mending, cancel, MEALS_KEPT)
    if not valid(c, other) or stage_values(c, other) >= stage_values(c, owner):
        return None
    return other


def sittings_placed(
    c: Compiled, owner: np.ndarray, config: SchedulerConfig, steps: int, cancel: np.ndarray
) -> np.ndarray:
    """Work for one sitting that the search left out, given a space: each day's best run (`clearable_runs`), with the
    work that sat there put back round it, is a start of its own, and the rest of the plan settles while the sitting
    stays. The best of them is the plan when it's better, in the stages' order.

    24 Dec: Priya's three hours of grading had no place in a week with several three-hour gaps, each with an hour of
    other work in it. The search moves a piece at a time, so it couldn't clear one, though locking the grading on
    Saturday morning cost her week nothing. Judged before the rest had settled, no space looked worth it.

    What's due comes first, soonest first, then what matters most, and FRUITLESS of them in a row that gain nothing end
    it (24 Dec, the audit: with a full fortnight and a backlog of small errands, each had a search of its own at every
    replan, 30 seconds of them, and none got in)."""
    items, index = c.problem.items, {k: i for i, k in enumerate(c.keys)}
    left_out = [
        k for k, item in items.items()
        if item.shape == "one_sitting" and item.amount == "fixed" and item.need > 0 and not (owner == index[k]).any()
    ]  # fmt: skip
    fruitless = 0

    def turn(k: str) -> tuple:
        item = items[k]
        return item.due_utc is None, item.due_utc or 0, -item.importance, item.need

    for k in sorted(left_out, key=turn):
        if cancel[0] or fruitless == FRUITLESS:
            break
        i, kept = index[k], protected_items(c.m, owner)
        if (owner == i).any():  # it fitted in while another was given its space
            continue
        starts, guards = [], []
        for run in clearable_runs(c, owner, k):
            base = owner.copy()
            base[run] = i
            start = construct(c, base, order=fewest_late_order(c))
            guard = protected_items(c.m, start)
            if not valid(c, start) or not (start == i).any() or (kept & ~guard).any():
                continue  # nothing on time now is made late for it
            guard[i] = True
            starts.append(start)
            guards.append(guard)
        if not starts:
            continue
        best = sorted(range(len(starts)), key=lambda n: stage_values(c, starts[n]))[: config.sampler.chains]
        sampler = replace(config.sampler, chains=len(best), move_weights=config.settling)
        settled = anneal(c, [starts[n] for n in best], [guards[n] for n in best], sampler, steps, True, config.warm_t0,
                         cancel)[0].owner  # fmt: skip
        fruitless += 1
        if stage_values(c, settled) < stage_values(c, owner):
            owner, fruitless = settled, 0
    return owner


FRUITLESS = 3  # searches for a sitting's place, one after the other, that found none


def clearable_runs(c: Compiled, owner: np.ndarray, key: str) -> list[list[int]]:
    """Each day's best run that would hold all of `key`: on time first, then the least work in the way, then early."""
    M, problem = c.m, c.problem
    item, i = problem.items[key], c.keys.index(key)

    def makes_way(s: int) -> bool:
        if owner[s] < 0:
            return True
        other = problem.items[c.keys[owner[s]]]
        return other.shape == "split" and not other.yours(s) and can_clear(problem, c, owner, s)

    free = [bool(M.allowed[i, s]) and makes_way(s) for s in range(M.S)]
    by_day: dict[int, tuple[tuple[int, int, int], list[int]]] = {}
    for start in item.allowed:
        run, units = [], 0
        for s in range(start, M.S):
            if not free[s]:
                break
            run.append(s)
            units += int(M.units[s])
            if units >= item.need:
                break
        if units < item.need:
            continue
        late = 0 if item.due_utc is None else max(0, int(problem.grid.end[run[-1]]) - item.due_utc)
        rank = (late, sum(int(M.units[s]) for s in run if owner[s] >= 0), start)
        day = int(M.day[start])
        if day not in by_day or rank < by_day[day][0]:
            by_day[day] = (rank, run)
    return [run for _, run in sorted(by_day.values())]


def can_clear(problem: Problem, c: Compiled, base: np.ndarray, s: int) -> bool:
    """Whether the work in slot s may make way for a meal: not locked there, and not a meal itself."""
    i = int(base[s])
    return not c.m.locked[i, s] and problem.items[c.keys[i]].meal_window is None


def valid(c: Compiled, owner: np.ndarray) -> bool:
    """No wall broken (the repair's 1e9 penalties can leave one when nothing better was found)."""
    st = new_state(c.m)
    init_state(c.m, st, owner)
    return int(total_violations(c.m, st)) == 0


def stage_values(c: Compiled, owner: np.ndarray) -> tuple[int, ...]:
    st = new_state(c.m)
    init_state(c.m, st, owner)
    return tuple(int(v) for v in st.stage_value)


def better_kept(c: Compiled, owner: np.ndarray) -> np.ndarray | None:
    """The plan you have, scored now (kept where it still may be, nothing added), when the new one isn't better.
    A warm start adds back what the plan left out (a meal with no room, say) and anneals from there, so with nothing
    changed it could end elsewhere, even somewhere worse, and every tick moved blocks; now a replan moves the plan
    only for one that is better, deadlines first, then wellbeing, then preferences (where moving costs). The nightly
    cold plan too: it searches afresh, but replaces yours only when what it finds is better, so the morning's first
    replan doesn't reshuffle a third of the week from a fresh plan that wasn't."""
    kept = plan_you_have(c)
    if kept is None:
        return None
    return kept if stage_values(c, kept) <= stage_values(c, owner) and (kept != owner).any() else None


def plan_you_have(c: Compiled) -> np.ndarray | None:
    """The current plan where it still may be, nothing added, or None when there's none or it breaks a wall now."""
    have = current_owner(c.problem)
    if have is None:
        return None
    kept = construct(c, have, only=set())
    if not valid(c, kept) or check(c.problem, c.plan_from_owner(kept)):
        return None
    return kept


def dated_first(c: Compiled, owner: np.ndarray, cancel: np.ndarray | None = None) -> np.ndarray:
    """Time the plan gave undated work, given instead to work due inside the horizon that has too little, wherever the
    plan is better for it in the stages' order and no wall breaks (29 Oct: "why is friday scheduling 'Email professors
    for research opportunities' that doesn't have a deadline over something that has one but that hasn't been
    scheduled"). The annealer moves and fills work but never takes one item's time for another it left out, so a
    reading due Sunday sat unplanned beside an evening given to an undated task, though the swap was cheaper by every
    count. Pinned, locked and timed time stays its own."""
    problem, grid = c.problem, c.problem.grid
    items = list(problem.items.values())
    units = grid.units
    has = lambda i: int(units[np.flatnonzero(owner == i)].sum())  # noqa: E731
    due = [i for i, it in enumerate(items) if it.amount == "fixed" and it.due_utc is not None]
    short = sorted((i for i in due if items[i].due_utc <= grid.horizon_end and has(i) < items[i].need),
                   key=lambda i: items[i].due_utc)  # fmt: skip
    if not short:
        return owner
    best = stage_values(c, owner)
    for u, item in enumerate(items):
        if item.due_utc is not None:
            continue
        kept = set(item.locked) | set(item.preferred) | set(item.held)
        for d in short:
            if cancel is not None and cancel[0]:
                return owner
            slots = [int(s) for s in np.flatnonzero(owner == u) if s not in kept and c.m.allowed[d, s]]
            missing = items[d].need - has(d)
            take, got = [], 0
            for s in slots:
                if got >= missing:
                    break
                take.append(s)
                got += int(units[s])
            if not take:
                continue
            trial = owner.copy()
            trial[take] = d
            if not valid(c, trial):
                continue
            values = stage_values(c, trial)
            if values < best:
                owner, best = trial, values
    return owner


def current_owner(problem: Problem) -> np.ndarray | None:
    """The plan you have as owners, the time you gave a to-do yourself (dragged there, or its timer running) written
    last: the plan it was made over still has that time as another's, and written in the order they were made, the
    newer of the two won it (24 Dec, the audit: the essay you were on stayed tomorrow, a problem set in its place)."""
    items = list(problem.items.values())
    if not any(item.current for item in items):
        return None
    owner = np.full(problem.grid.S, -1, dtype=np.int16)
    for i, item in enumerate(items):
        owner[list(item.current)] = i
    for i, item in enumerate(items):
        owner[[s for s in item.current if item.yours(s)]] = i
    return owner


def with_what_youre_on(c: Compiled, owner: np.ndarray) -> np.ndarray | None:
    """A start with all that's left of what you're timing in one stretch from now, and the rest of the plan placed round
    it, from the plan as it is or from nothing, whichever is better; None when nothing is timed, or it has that time
    already. The search moves a piece at a time, so where three hours due today had the time you're in, it never found
    the plan with the essay you started now and those after it, though that plan is the better one (24 Dec, the
    audit)."""
    M, problem, found = c.m, c.problem, []
    for i, item in enumerate(problem.items.values()):
        hold = sorted(s for s in item.held if s in item.allowed_set)
        if not hold:
            continue
        kept = sorted((item.locked | item.preferred) - set(hold))  # where else you put it yourself
        left = remaining_minutes(item, problem) // UNIT_MIN - int(M.units[kept].sum())
        if item.amount == "target":  # a sitting of a week's hours
            left = min(left, int(M.insert_units[i]))
        run, most = list(hold), left if item.max_chunk is None else min(left, item.max_chunk)
        while int(M.units[run].sum()) < most and run[-1] + 1 in item.allowed_set:
            run.append(run[-1] + 1)
        if (owner[run] == i).all():
            continue
        # or the hold alone, the rest wherever it fits: today's cap may have no room for all of it
        for here, plan in itertools.product((run, hold), (owner, np.full_like(owner, -1))):
            base = plan.copy()
            base[base == i] = -1
            base[kept + here] = i
            start = construct(c, base, order=fewest_late_order(c))
            if (start[hold] == i).all() and valid(c, start):
                found.append(start)
    return min(found, key=lambda o: stage_values(c, o), default=None)


START_SEED_STEP = 100_003  # each start's repair seed apart from the next, so no start repeats another's moves
ROUND_SEED_STEP = 7_001  # and each round's


def started(
    c: Compiled, built: np.ndarray, config: SchedulerConfig, cancel: np.ndarray, warm: bool, seed: int
) -> tuple[np.ndarray, dict[str, int]]:
    """One start from the built plan, repaired with `seed`: late work placed again by due (warm), or the other
    beginning when that ends less late (cold), then its meals put right; with the deadlines value after each step."""
    if warm:
        owner = repair(c, built.copy(), config.repair_steps, seed, config.mending, cancel)
        trace = {"repair": deadline_value(c, owner)}
        if could_be_less_late(c, owner) and (reordered := due_order(c, owner, config, cancel)) is not None:
            owner = reordered
            trace["due_order"] = deadline_value(c, owner)
    else:
        owner, trace = less_late_beginning(c, built, config, cancel, seed)
    if (fed := meals_first(c, owner, config, cancel, seed)) is not None:
        owner = fed
        trace["meals_first"] = deadline_value(c, owner)
    return owner, trace


def less_late_beginning(
    c: Compiled, built: np.ndarray, config: SchedulerConfig, cancel: np.ndarray, seed: int
) -> tuple[np.ndarray, dict[str, int]]:
    """The built plan repaired, or personal's overload start (as many tasks on time as can be) when that ends less
    late. Side by side where there's a thread for it; the same one either way: when the first can't be bettered the
    second isn't less late."""

    def as_built() -> np.ndarray:
        return repair(c, built.copy(), config.repair_steps, seed, config.mending, cancel)

    def fewest_late() -> np.ndarray:
        other = construct(c, order=fewest_late_order(c))
        return repair(c, other, config.repair_steps, seed, config.mending, cancel)

    if config.sampler.threads > 1 and could_be_less_late(c, built):
        owner, other = side_by_side(lambda way: way(), (as_built, fewest_late), 2)
    else:
        owner = as_built()
        other = fewest_late() if could_be_less_late(c, owner) else owner
    trace = {"repair": deadline_value(c, owner)}
    if deadline_value(c, other) < trace["repair"] and valid(c, other):
        owner = other
        trace["fewest_late"] = deadline_value(c, owner)
    return owner, trace


def sample_from(
    c: Compiled,
    owners: list[np.ndarray],
    config: SchedulerConfig,
    steps: int,
    warm: bool,
    cancel: np.ndarray,
    extra: list[np.ndarray] | None = None,
) -> tuple[list[ChainOutcome], list[str]]:
    """Anneal from each start, the chains taking them in turn, and one more chain from each `extra` start, with W9
    protecting every item that is complete and on time where its chain starts; the protected items are the winning
    chain's start's. Then again from the best plans found, a round at a time, until one betters nothing: a student's
    first week of 460 to-dos has use for ten times the tries of a packed one of 40 (24 Dec)."""
    outcomes, protected = a_round(c, owners, config, steps, warm, cancel, extra or [])
    least = least_late(outcomes)  # of every round: a little later for a better week is measured from it, never added up
    for n in range(1, config.rounds):
        if cancel[0] or not any(outcomes[0].stage_values):
            break
        starts = list({o.owner.tobytes(): o.owner for o in outcomes}.values())[: config.starts]  # each plan once
        again = replace(config, sampler=replace(config.sampler, seed=config.sampler.seed + ROUND_SEED_STEP * n))
        found, guards = a_round(c, starts, again, steps, True, cancel, [])
        least = least_late([least, *found])
        if rank(found[0], least) >= rank(outcomes[0], least):
            break
        outcomes, protected = found, guards
    return outcomes, protected


def a_round(
    c: Compiled,
    owners: list[np.ndarray],
    config: SchedulerConfig,
    steps: int,
    warm: bool,
    cancel: np.ndarray,
    extra: list[np.ndarray],
) -> tuple[list[ChainOutcome], list[str]]:
    protected = [protected_items(c.m, owner) for owner in owners]
    guards = [protected_items(c.m, owner) for owner in extra]
    outcomes = anneal(c, owners, protected, config.sampler, steps, warm, config.warm_t0, cancel,
                      extra=extra, extra_protected=guards)  # fmt: skip
    index = outcomes[0].index
    won = protected[index % len(owners)] if index < config.sampler.chains else guards[index - config.sampler.chains]
    return outcomes, [c.keys[i] for i in np.flatnonzero(won)]


def deadline_fallback(
    c: Compiled,
    owner: np.ndarray,
    config: SchedulerConfig,
    cancel: np.ndarray,
    when: str,
    warm: bool,
    overloaded: bool = False,
) -> tuple[np.ndarray, str]:
    """CP-SAT on the deadlines stage, hinted with `owner`; only a valid, less late plan replaces it."""
    if not config.use_fallback or cancel[0]:
        return owner, "none"
    overloaded = overloaded or items_late(c, owner) > 2
    # A warm start keeps the previous plan, which already had its full fallback; a short one finds what changed.
    if overloaded:
        seconds = config.fallback_overload_warm_s if warm else config.fallback_overload_s
    else:
        seconds = config.fallback_warm_s if warm else config.fallback_s
    results = deadline_portfolio(c, owner, seconds, config, cancel)
    found = [r for r in results if r.plan is not None and not check(c.problem, r.plan)]
    if not found:
        return owner, f"{when}:cpsat-{results[0].status.lower()}"
    candidate = min((c.owner_from_plan(r.plan) for r in found), key=lambda o: deadline_value(c, o))
    if deadline_value(c, candidate) < deadline_value(c, owner):
        return candidate, f"{when}:cpsat-better"
    return owner, f"{when}:cpsat-same"


def deadline_portfolio(
    c: Compiled, owner: np.ndarray, seconds: float, config: SchedulerConfig, cancel: np.ndarray
) -> "list[FallbackResult]":
    """Two CP-SAT solves side by side, one hinted with the plan so far and one free, sharing the workers.

    A hint can hold the search near a poor plan, and no hint can leave it far from a good one; which wins
    varies by instance, so both run and the less late result is kept. A set cancel flag stops both.

    Friday's own plans never come here since change 6 (`use_fallback` is off in planner/build.py): it's what the tests
    measure the planner against, and OR-Tools, which it needs, isn't shipped (tests/engine/test_what_ships.py).
    """
    from friday.engine.cpsat_deadlines import DeadlineModel

    workers = max(1, config.fallback_workers // 2)
    models = [DeadlineModel(c.problem), DeadlineModel(c.problem)]
    hints = [c.plan_from_owner(owner), None]
    finished = threading.Event()

    def stop_on_cancel() -> None:
        while not finished.wait(CANCEL_POLL_S):
            if cancel[0]:
                for model in models:
                    model.stop()
                return

    watcher = threading.Thread(target=stop_on_cancel, daemon=True)
    watcher.start()
    try:
        return side_by_side(lambda pair: pair[0].solve(pair[1], seconds, workers, config.sampler.seed),
                            zip(models, hints, strict=True), 2)  # fmt: skip
    finally:
        finished.set()


def verified(
    c: Compiled,
    owner: np.ndarray,
    protected: list[str],
    fallback: str,
    demoted: list[str],
    seconds: dict[str, float],
    config: SchedulerConfig,
    steps: int,
) -> Schedule:
    plan = c.plan_from_owner(owner)
    evaluation = evaluate(c.problem, plan)
    st = new_state(c.m)
    init_state(c.m, st, owner)
    kernel_values = [int(v) for v in st.stage_value]
    if kernel_values != [evaluation.stage_values[s] for s in STAGES]:
        raise EngineBug(f"kernel {kernel_values} != evaluator {evaluation.stage_values}")
    violations = check(c.problem, plan, protected)
    if violations:
        raise EngineBug(f"the plan breaks walls: {[str(v) for v in violations[:5]]}")
    return Schedule(plan, owner, evaluation, protected, demoted, config.sampler.chains, steps, fallback, seconds)
