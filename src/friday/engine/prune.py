"""Pruning (DESIGN §11.2, the first wall) and making locks usable. Pure: it only edits a Problem."""

from collections.abc import Iterable

from friday.engine.late_anyway import weigh_late_anyway
from friday.engine.problem import Problem


def demote_unusable_locks(problem: Problem) -> bool:
    """A locked run that breaks its item's chunk rules and can't grow becomes a preferred pin."""
    grid, changed = problem.grid, False
    for item in problem.items.values():
        demote: set[int] = set()
        for run in locked_runs(item.locked):
            units = sum(int(grid.units[s]) for s in run)
            can_grow = any(n in item.allowed_set and n not in item.locked for n in (run[0] - 1, run[-1] + 1))
            too_short = units < item.min_chunk and not can_grow
            too_long = item.max_chunk is not None and units > item.max_chunk
            if too_short or too_long:
                demote.update(run)
        if demote:
            item.locked = frozenset(item.locked - demote)
            item.preferred = frozenset(item.preferred | demote)
            changed = True
    if changed:
        problem.refresh_locks()
    return changed


def let_timed_work_be_short(problem: Problem) -> None:
    """What you're timing keeps its time though too little of it is left there for its shortest piece: a class in half
    an hour, or an Easy day, on which open-ended work has only that time (23 Dec, the audit: a side project being timed
    had no time in the plan at all). You're on it already. The piece you're on only: the rest of it goes in pieces as
    long as ever (24 Dec, the audit: an essay never under an hour was cut to 45 minutes that evening for its timer).

    A to-do for one sitting that doesn't fit there whole is that piece and the rest, in one more (24 Dec, the audit: no
    part of it was allowed, so another to-do was planned over the errand you were on, as before a class at 10:15)."""
    units = problem.grid.units
    for item in problem.items.values():
        run = [s for s in sorted(item.held) if s in item.allowed_set]
        if not run:
            continue
        lo = hi = run[0]
        while lo - 1 in item.allowed_set:
            lo -= 1
        while hi + 1 in item.allowed_set:
            hi += 1
        room = sum(int(units[s]) for s in range(lo, hi + 1))
        if item.shape == "one_sitting" and item.amount == "fixed" and room < item.need:
            item.shape, item.min_chunk, item.parted = "split", item.need - room, True
        if room < item.min_chunk:
            item.held_least = room


def locked_runs(locked: frozenset[int]) -> list[list[int]]:
    runs: list[list[int]] = []
    for s in sorted(locked):
        if runs and runs[-1][-1] == s - 1:
            runs[-1].append(s)
        else:
            runs.append([s])
    return runs


def prune(problem: Problem) -> None:
    """Remove every slot an item may never use (§11.2). Locked slots are always kept."""
    grid = problem.grid
    forbidders = [r for r in problem.rules if r.has_forbid]
    for item in problem.items.values():
        # Whether a rule applies is the item's, not the slot's: asked once a slot, it was most of a build (27 Oct).
        mine = [r for r in forbidders if r.applies(item)]
        release = grid.now if item.release_utc is None else item.release_utc
        keep = []
        for s in range(grid.S):
            # What you put there yourself is where you said: exam focus, an Easy pace and the rules hold off only what
            # Friday places (27 Oct: "no work after 10pm the night before climbing club" moved a block you'd pinned at
            # 9pm, again each time you put it back; 23 Dec, the audit: a side project dragged to 3pm on an Easy day,
            # another course's essay before an exam, or whichever you were timing, dropped without a word). Your own
            # "not before", events and the night still do.
            yours = item.yours(s)
            if int(grid.start[s]) < release:
                continue
            if not yours and item.focus_utc is not None and int(grid.start[s]) < item.focus_utc:
                continue
            if item.window_is_hard and item.own_due is not None and int(grid.start[s]) >= item.own_due:
                continue
            if item.cutoff_utc is not None and int(grid.start[s]) >= item.cutoff_utc:
                continue
            if problem.taken(item, s) or problem.core[s]:
                continue
            if not yours and item.amount == "open" and problem.scales[grid.slots[s].day].open_value_slopes == 0:
                continue  # at growth 0 an open item is worth nothing that day, so it isn't placed at all
            if s in item.kept_clear:
                continue
            owner = problem.lock_owner.get(s)
            if owner is not None and owner != item.key:
                continue
            if not yours and any(r.forbids(item, s) for r in mine):
                continue
            keep.append(s)
        item.set_allowed(keep)
    problem.price_cache.clear()


def demote_locks(problem: Problem, keys: Iterable[str]) -> None:
    """Turn the locks of `keys` into preferred pins and give their slots back to other items."""
    for key in keys:
        item = problem.items[key]
        item.preferred = frozenset(item.preferred | item.locked)
        item.locked = frozenset()
    problem.refresh_locks()
    prune(problem)
    weigh_late_anyway(problem)
