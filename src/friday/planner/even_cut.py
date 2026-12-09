"""Exam prep cut evenly when it doesn't all fit: a rule you add (30 Nov, the user: "give me a rule that makes it such
that exam prep, if one is late, it doesn't just cut the prep off of one exam but rather cuts the prep off of all exams
evenly (but this is custom so it should be a rule)"; three finals' 60 hours of prep each, and the plan had cut one
to 20 hours while another kept 52).

One idea explains every case: fill the free time before each exam, earliest exam first, after the other work due by
then, as a calendar fills up; every exam gets the same share of its prep, the largest that fits. Before exam k the
prep due by then needs share × (their hours), and the free time before it must hold that, so the share is the
smallest of (free time before exam k) ÷ (prep due by exam k), and never more than all of it. Free time is what the
allocator gives work like this each day (utilization × the day less events and sleep, within its daily cap, less what
meals and weekly goals take first: allocator.room_for_fixed), so an exam past the plan's two weeks counts the days your
usual week would have free before it, and the share fits where the planner puts it (8 Dec: counted before your weekly
goals took theirs, a final past the plan was cut to 49% and still had 5h 30m that didn't fit).

Only prep that's pointless late (planned before its exam, never after: build.expires) is cut; prep already done
counts as done. The planner then plans each one's share where your other rules say."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from friday.core.time import UNIT_MIN
from friday.engine.allocator import AllocatorInput, part_before, room_for_fixed
from friday.engine.problem import EngineItem, Problem

RULE_TYPE = "even_cut"
PREP = "Exam prep"


@dataclass(frozen=True)
class Cut:
    """What the rule did: the share every exam's prep was cut to, and each one's units before and after."""

    share: float
    units: dict[str, tuple[int, int]]  # item key → (needed, planned now)
    preps: int  # how many exams' prep the rule looked at: none, and it covers nothing

    def report(self) -> dict[str, Any]:
        """For the plan's report: the share, and each cut prep's hours before and after, by item id."""
        from friday.planner.build import id_of  # the planner's key for an item

        items = {str(id_of(key)): [was * UNIT_MIN / 60, now * UNIT_MIN / 60] for key, (was, now) in self.units.items()}
        return {"share": round(self.share, 3), "preps": self.preps, "hours": items}


def even_cut_on(settings: Mapping[str, Any]) -> bool:
    return any(r.type == RULE_TYPE and r.enabled for r in settings["rules"])


def preps(problem: Problem) -> list[EngineItem]:
    """Exam prep with time still to plan before its exam, and none after it: earliest exam first."""
    found = [
        i
        for i in problem.items.values()
        if i.preset == PREP and i.amount == "fixed" and i.due_utc is not None and i.window_is_hard and i.need > 0
    ]
    return sorted(found, key=lambda i: (i.due_utc, i.key))


def room_before(due: int, days: Sequence[Any], caps: Sequence[int]) -> float:
    """Units free before `due`: whole days before it, and of its own day the part before it, as the allocator counts
    the day a wall falls in for work that stops at its due (allocator.part_before)."""
    return sum(cap * part_before(day, due) for day, cap in zip(days, caps, strict=True))


def other_work_by(problem: Problem, due: int, mine: set[str]) -> int:
    """The other work that must be done by `due` (deadlines come first): fixed amounts with a hard due by then."""
    return sum(
        i.need
        for i in problem.items.values()
        if i.key not in mine and i.amount == "fixed" and i.firmness == "hard" and i.due_utc is not None
        and i.due_utc <= due
    )  # fmt: skip


def share_that_fits(problem: Problem, alloc: AllocatorInput) -> float:
    """The largest share of every exam's prep that fits, earliest exam first; 1.0 when all of it does."""
    found = preps(problem)
    keys = {i.key for i in found}
    caps = room_for_fixed(alloc)
    share, due_by = 1.0, 0
    for item in found:
        due_by += item.need
        free = room_before(item.due_utc, alloc.days, caps) - other_work_by(problem, item.due_utc, keys)
        share = min(share, max(0.0, free) / due_by)
    return share


def cut_evenly(settings: Mapping[str, Any], problem: Problem, alloc: AllocatorInput) -> Cut | None:
    """With the rule on and not all exam prep fitting, each one's time to plan cut to the same share of it."""
    if not even_cut_on(settings):
        return None
    found = preps(problem)
    share = share_that_fits(problem, alloc)
    if share >= 1.0:
        return Cut(1.0, {}, len(found))
    units = {}
    for item in found:
        kept = max(1, math.floor(item.need * share))
        units[item.key] = (item.need, kept)
        item.need = kept
        item.min_chunk = min(item.min_chunk, kept)
    return Cut(share, units, len(found))


def hours_said(hours: float) -> str:
    """27 h, or 27 h 15 min."""
    minutes = round(hours * 60)
    whole, rest = divmod(minutes, 60)
    return f"{whole} h" + (f" {rest} min" if rest else "") if whole else f"{rest} min"


def rule_said(cut: Mapping[str, Any] | None) -> str:
    """The rule's line on the Rules page, from what this plan's cut was."""
    if not cut or not cut.get("preps"):
        return "Covers nothing in this plan"
    if cut["share"] >= 1:
        return "All exam prep fits: nothing cut"
    return f"Every exam's prep cut to {round(cut['share'] * 100)}%"


def prep_said(cut: Mapping[str, Any] | None, item_id: int) -> str | None:
    """A cut prep's line in its details: what it was cut to, of what, and why."""
    if not cut or str(item_id) not in cut.get("hours", {}):
        return None
    was, now = cut["hours"][str(item_id)]
    share = round(cut["share"] * 100)
    return f"Cut to {hours_said(now)} of {hours_said(was)}: your rule cuts every exam's prep to {share}%"
