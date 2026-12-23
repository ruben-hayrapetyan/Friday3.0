"""What a project's steps wait for: one rule, for the plan (planner/build.py in_listed_order) and the project page
(commands/horizon.py), so the two never disagree.

A step waits for the step above it, as listed (17 Nov, your choice: a project's order is its chain), unless you made it
not wait ("doesn't wait", `step_any_time`), or picked what it waits for yourself (`step_waits`, 28 Nov: "i want to
have say one subtask waits on many things (or vice versa - many subtasks wait on one task)"; your choice: any steps
above it). Only steps above it count: the list always reads top to bottom, so a step never waits for one shown below
it, and what it waited for that's no longer above it (moved, deleted, done and left out) is no wait."""

from collections.abc import Collection, Iterable, Mapping, Sequence

KEY = "step_waits"  # kv: {step id: [the steps above it it waits for]}; [] is "doesn't wait"


def listed(kids: Iterable[int], given: Sequence[int]) -> list[int]:
    """A project's steps in the order you gave them (`reorder`), the rest after them as they were made."""
    rank = {step: n for n, step in enumerate(given)}
    return sorted(kids, key=lambda i: (rank.get(i, len(rank)), i))


def waits_of(
    order: Sequence[int], chosen: Mapping[int, Collection[int]], any_time: Collection[int]
) -> dict[int, list[int]]:
    """Each step of `order` (one project's, top first) with the steps above it that it waits for, top first: what you
    picked; else none if it doesn't wait; else the one just above it."""
    out: dict[int, list[int]] = {}
    for n, step in enumerate(order):
        above = order[:n]
        if step in chosen:
            picked = set(chosen[step])
            out[step] = [s for s in above if s in picked]
        elif step in any_time or not above:
            out[step] = []
        else:
            out[step] = [above[-1]]
    return out


def read(raw: object) -> dict[int, list[int]]:
    """The kept picks ({"12": [3, 4]}), as ids; anything else is none."""
    if not isinstance(raw, dict):
        return {}
    return {int(k): [int(x) for x in v] for k, v in raw.items() if str(k).isdecimal() and isinstance(v, list)}
