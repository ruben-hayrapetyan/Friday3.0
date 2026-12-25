"""Work that's late whatever the plan (25 Dec, the user's yes to: "work that can still be on time stays on time when
something else is hopelessly late anyway"). A 30-hour paper added the evening before it's due made a homework that fits
before its own due 65 hours late, to end 77 hours late instead of 80.

An item is late anyway when the soonest it could be done, with everything else out of its way, is past its due. While
other work can still be on time, its lateness counts a tenth of theirs, and less the longer it has been late, since an
hour more costs by the square of the hours so far: so no hour of it is worth making them late. All of them count by the
same share, so among themselves they go as ever.
"""

from collections.abc import Iterator

from friday.engine.checker import runs
from friday.engine.problem import EngineItem, Problem
from friday.engine.waits import Waits, topological

A_TENTH = 0.1
A_MONTH = 30 * 24 * 60  # past this, longer late counts no more here: the share would be less than a point can say
NEVER = 48 * 60  # not done in the plan's days: two days past them, as the rules price what's left out


def weigh_late_anyway(problem: Problem) -> None:
    """Set each item's `late_share` and `late_past`, which the lateness rules' prices go by. Called once the items'
    slots are settled (`build_problem`), and again when a lock was let go (`demote_locks`)."""
    grid, items = problem.grid, problem.items.values()
    count_in_full(problem)
    due_now = [i for i in items if i.amount == "fixed" and i.firmness == "hard" and i.need > 0
               and i.own_due is not None and i.own_due <= grid.horizon_end]  # fmt: skip
    if len(due_now) > 1:
        soonest = soonest_done(problem)
        # what's pointless once late is never late, only short: what doesn't fit before its due is never done
        anyway = [i for i in due_now if not i.window_is_hard and soonest[i.key] > i.own_due]
        if anyway and len(anyway) < len(due_now):
            by = {i.key: soonest[i.key] - i.own_due for i in anyway}
            share = A_TENTH / steepness(problem, min(A_MONTH, max(by.values())) / 60)
            for item in anyway:
                item.late_share, item.late_past = share, max(0, by[item.key] - A_MONTH)


def count_in_full(problem: Problem) -> None:
    """Every late hour at its whole price: to weigh two plans of different problems against each other."""
    for item in problem.items.values():
        item.late_share, item.late_past = 1.0, 0
    problem.price_cache.clear()


def steepness(problem: Problem, hours: float) -> float:
    """What an hour more costs at `hours` late, of what the first hour costs: h + h² / square_hours, its slope."""
    squares = [r.p.square_hours for r in problem.rules if r.type == "late_tasks" and r.p.square_hours]
    return 1 + 2 * hours / min(squares) if squares else 1.0


def soonest_done(problem: Problem) -> dict[str, int]:
    """The UTC minute each item could be done by with everything else out of its way but what it waits for: its own
    allowed time, in pieces as long as it takes them, up to each day's most, and no sooner than its locks end."""
    order, circles = topological(Waits.of(problem), list(problem.items))
    order += [key for key in problem.items if key not in set(order)]  # in or behind a circle of waits: `circles`
    begins: dict[str, int] = {}
    for key in order:
        waits = [d for d in problem.items[key].depends_on if d.key in begins and d.required > 0]
        begins[key] = max((done_by(problem, d.key, d.required, begins[d.key]) + d.lag_min for d in waits), default=0)
    return {key: done_by(problem, key, problem.items[key].need, begins[key]) for key in problem.items}


def done_by(problem: Problem, key: str, units: int, begin: int) -> int:
    """When the item's next `units` could be done, from `begin` on."""
    grid, item = problem.grid, problem.items[key]
    room = [grid.S * 2] * len(problem.day_caps) if not item.capped else list(problem.day_caps)
    locked = max((int(grid.end[s]) for s in item.locked), default=0) if units >= item.need else 0
    left = units
    for first, last in pieces(problem, item, begin):
        sitting = item.shape == "one_sitting"
        if sitting:
            left = units
        for s in range(first, last + 1):
            day = int(grid.day[s])
            got = min(int(grid.units[s]), room[day]) if not sitting else int(grid.units[s])
            left, room[day] = left - got, room[day] - got
            if left <= 0:
                return max(locked, int(grid.end[s]))
    return grid.horizon_end + NEVER


def pieces(problem: Problem, item: EngineItem, begin: int) -> Iterator[tuple[int, int]]:
    """Its runs of allowed slots from `begin` on that are long enough for a piece of it."""
    grid = problem.grid
    for first, last in runs(tuple(s for s in item.allowed if int(grid.start[s]) >= begin)):
        if sum(int(grid.units[s]) for s in range(first, last + 1)) >= item.least_piece(range(first, last + 1)):
            yield first, last
