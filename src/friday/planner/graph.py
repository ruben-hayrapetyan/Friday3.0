"""What waits for what, as one graph (23 Nov, your design: "generate a dependency graph and then schedule things based
off of a topological ordering"; the earlier special cases kept letting a step be planned after one with no time).

Every wait the planner knows is an edge: the ones you set ("waits for"), a project's steps in their order, parts of a
set, short-term work before long-term, and a wait on a whole project, which is a wait on each of its open steps
(planner/build.py makes those). Three things are read from the graph, and only from it:

- the order things are placed in: a topological order, earliest deadline first among what's ready;
- what's held back: nothing is planned until everything it waits for has all its time, so what waits for work with no
  room before its due waits too, and what waits for that in turn;
- loops: waits that go round in a circle can't be planned in any order; they're held back and said, not planned.

The plan saves what's held back and why (assemble.py), and the pages read it from there, never working it out again.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from friday.engine.problem import Problem
from friday.engine.waits import Waits, topological
from friday.planner.late_cutoff import past_cutoff


@dataclass
class Held:
    """What the plan leaves out because of a wait, and why."""

    no_room: set[str] = field(default_factory=set)  # never planned after its due, and part of it doesn't fit before
    # which of those it's a rule's last day for late work that stops, not the due: "past" once it's over, else "ahead"
    last_day: dict[str, str] = field(default_factory=dict)
    waiting: dict[str, str] = field(default_factory=dict)  # item → the item with no room (or in a loop) it waits behind
    why: dict[str, str] = field(default_factory=dict)  # item → why it waits: its own wait's reason (Dependency.why)
    loops: list[list[str]] = field(default_factory=list)

    def out(self) -> set[str]:
        return set(self.waiting) | {k for loop in self.loops for k in loop}


def held(problem: Problem, over_units: Mapping[str, int]) -> Held:
    """Walk the graph in topological order: an item waits when anything it waits for has no room or waits itself.
    No room: work that's never planned after its due (pointless once late: an exam's prep, a step marked so), or after
    the last day a rule of yours gives late work (planner/late_cutoff.py; 23 Dec, the audit: past it, what waited for
    it was held back too, and neither said why), and part of which doesn't fit before then. Work still worth doing late
    is planned late, and what waits for it follows."""
    waits = Waits.of(problem)
    order, circles = topological(waits, sorted(problem.items))
    out = Held(loops=circles)
    in_loop = {k: loop[0] for loop in circles for k in loop}
    for key in order:
        settle(problem, waits, out, in_loop, key, over_units)
    # What sits behind a loop isn't in the order: gone over until nothing more waits (23 Dec, the audit: a to-do added
    # before the one it waits for was read first, and never said why it had no time).
    behind = [k for k in problem.items if k not in set(order) and k not in in_loop]
    more = True
    while more:
        more = any([settle(problem, waits, out, in_loop, k, over_units) for k in behind if k not in out.waiting])
    return out


def settle(
    problem: Problem, waits: Waits, out: Held, in_loop: Mapping[str, str], key: str, over_units: Mapping[str, int]
) -> bool:
    """Whether `key` is held back by a wait, and why, from what's known so far of what it waits for."""
    item = problem.items[key]
    if item.amount == "fixed" and over_units.get(key, 0) > 0 and key not in out.no_room:
        if item.window_is_hard and item.due_utc is not None:
            out.no_room.add(key)
        elif item.cutoff_utc is not None:
            out.no_room.add(key)
            out.last_day[key] = "past" if past_cutoff(problem, item) else "ahead"
    if key in out.no_room:
        return False
    for source in waits.sources[key]:
        root = source if source in out.no_room else out.waiting.get(source) or in_loop.get(source)
        if root is not None:
            out.waiting[key] = root
            out.why[key] = next((d.why for d in item.depends_on if d.key == source), "yours")
            return True
    return False
