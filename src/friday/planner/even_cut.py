"""Exam prep cut evenly when it doesn't all fit: a rule you add (30 Nov, the user: "give me a rule that makes it such
that exam prep, if one is late, it doesn't just cut the prep off of one exam but rather cuts the prep off of all exams
evenly (but this is custom so it should be a rule)"; three finals' 60 hours of prep each, and the plan had cut one
to 20 hours while another kept 52).

One idea explains every case: fill the free time before each exam, earliest exam first, after the other work due by
then, as a calendar fills up, and share it as evenly as the days allow (max-min fair, as water fills): every exam still
to share takes the same share, the largest that fits before each of them; where that's tightest, those exams keep it,
and the ones after share what's left after them the same way. So exams that share their days get the same share, and
one whose own days leave it more isn't cut to an earlier one's (13 Dec, the user: "why its not planning CS Final prep
before the CS Final and rather other things": the Math final at 9am that morning, 0.6 h before it for 10.75 h of prep,
cut every exam to 5.9%, the CS final three days on to 1.75 h of its 30 with 39 h free before it). An exam already begun
has no time before it, so its prep takes nothing and costs the others nothing. Free time is what the
allocator gives work like this each day (utilization × the day less events and sleep, within its daily cap, less what
meals and weekly goals take first: allocator.room_for_fixed), so an exam past the plan's two weeks counts the days your
usual week would have free before it, and the share fits where the planner puts it (8 Dec: counted before your weekly
goals took theirs, a final past the plan was cut to 49% and still had 5h 30m that didn't fit).

Only prep that's pointless late (planned before its exam, never after: build.expires) is cut; prep already done
counts as done. The planner then plans each one's share where your other rules say."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from friday.core.time import UNIT_MIN
from friday.engine.allocator import AllocatorInput, part_before, put_by_week, room_for_fixed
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
        if i.preset == PREP and i.amount == "fixed" and i.own_due is not None and i.window_is_hard and i.need > 0
    ]
    return sorted(found, key=lambda i: (i.own_due, i.key))


def room_before(due: int, days: Sequence[Any], caps: Sequence[int]) -> float:
    """Units free before `due`: whole days before it, and of its own day the part before it, as the allocator counts
    the day a wall falls in for work that stops at its due (allocator.part_before)."""
    return sum(cap * part_before(day, due) for day, cap in zip(days, caps, strict=True))


def other_work_by(problem: Problem, due: int, mine: set[str]) -> int:
    """The other work that must be done by `due` (deadlines come first): fixed amounts with a hard due by then."""
    return sum(
        i.need
        for i in problem.items.values()
        if i.key not in mine and i.amount == "fixed" and i.firmness == "hard" and i.own_due is not None
        and i.own_due <= due
    )  # fmt: skip


def yours(problem: Problem, item: EngineItem) -> int:
    """Units of an exam's prep you put on the calendar yourself: never cut (23 Dec, the audit: 30 hours of prep with 16
    of them locked was cut to 14, so your locks were broken up and said not to have been kept)."""
    if not (item.locked or item.preferred or item.held):
        return 0
    return min(item.need, sum(put_by_week(item, problem.grid).values()))


def common_share(room: float, prep: Sequence[tuple[int, int]]) -> float:
    """The largest share of their time that fits in `room` for all of these, each (needed, at least): one whose share
    would be less than you put there yourself keeps that, and the others share what's left."""
    total = sum(need for need, _ in prep)
    for need, least in sorted(prep, key=lambda p: -p[1] / p[0]):
        share = max(0.0, room) / total
        if share >= least / need:
            return share
        room, total = room - least, total - need
    return 0.0


def shares_that_fit(problem: Problem, alloc: AllocatorInput) -> dict[str, float]:
    """Each exam prep's share of its time, as evenly as the free time before each exam allows; 1.0 where all of it fits.

    Earliest exam first: the exams still to share take the largest common share that fits before every one of them
    (before exam k: its free time, less what the exams already given theirs take, over the prep due by then); the
    exam where that's tightest, and those before it, keep it; the rest go on with what's left. None gets less than you
    put on the calendar yourself (`yours`)."""
    found = preps(problem)
    keys = {i.key for i in found}
    caps = room_for_fixed(alloc)
    free = [room_before(i.own_due, alloc.days, caps) - other_work_by(problem, i.own_due, keys) for i in found]
    least = [yours(problem, i) for i in found]
    shares: dict[str, float] = {}
    given, start = 0.0, 0  # the units the exams before `start` keep
    while start < len(found):
        tightest, at = math.inf, start
        for k in range(start, len(found)):
            due_by = [(i.need, mine) for i, mine in zip(found[start : k + 1], least[start : k + 1], strict=True)]
            fits = common_share(free[k] - given, due_by)
            if fits < tightest:
                tightest, at = fits, k
        share = min(1.0, tightest)
        for item, mine in zip(found[start : at + 1], least[start : at + 1], strict=True):
            shares[item.key] = max(share, mine / item.need)
            given += item.need * shares[item.key]
        start = at + 1
    return shares


def share_that_fits(problem: Problem, alloc: AllocatorInput) -> float:
    """The smallest of the exams' shares (1.0 when all of every exam's prep fits)."""
    return min(shares_that_fit(problem, alloc).values(), default=1.0)


def cut_evenly(settings: Mapping[str, Any], problem: Problem, alloc: AllocatorInput) -> Cut | None:
    """With the rule on and not all exam prep fitting, each one's time to plan cut to its share (shares_that_fit)."""
    if not even_cut_on(settings):
        return None
    found = preps(problem)
    shares = shares_that_fit(problem, alloc)
    units = {}
    for item in found:
        if shares[item.key] >= 1.0:
            continue
        kept = max(1, yours(problem, item), math.floor(item.need * shares[item.key]))
        units[item.key] = (item.need, kept)
        item.need = kept
        item.min_chunk = min(item.min_chunk, kept)
    for item in problem.items.values():  # what waits for cut prep waits for what's left of it to do (24 Dec, the audit:
        # it waited for the whole of it, which the cut never plans, so the second of two preps had no time at all)
        item.depends_on = tuple(
            replace(d, total=problem.items[d.key].total_units) if d.key in units else d for d in item.depends_on
        )
    return Cut(min(shares.values(), default=1.0), units, len(found))


def hours_said(hours: float) -> str:
    """27 h, or 27 h 15 min."""
    minutes = round(hours * 60)
    whole, rest = divmod(minutes, 60)
    return f"{whole} h" + (f" {rest} min" if rest else "") if whole else f"{rest} min"


def percents(cut: Mapping[str, Any]) -> list[int]:
    """Each cut prep's share of its time, in whole percent."""
    return [round(now / was * 100) if was else 100 for was, now in cut.get("hours", {}).values()]


def even(cut: Mapping[str, Any]) -> bool:
    """Every exam's prep cut, and to the same share (to a percent): the exams all shared their days."""
    said = percents(cut)
    return len(said) == cut.get("preps") and max(said) - min(said) <= 1


def rule_said(cut: Mapping[str, Any] | None) -> str:
    """The rule's line on the Rules page, from what this plan's cut was."""
    if not cut or not cut.get("preps"):
        return "Covers nothing in this plan"
    if cut["share"] >= 1:
        return "All exam prep fits: nothing cut"
    if not cut.get("hours") or even(cut):  # a plan's report from before 13 Dec: one share for all
        return f"Every exam's prep cut to {round(cut['share'] * 100)}%"
    said = percents(cut)
    if len(said) == 1:
        return f"One exam's prep cut to {said[0]}%: the rest fits"
    return f"Exam prep cut to what fits before each exam: {min(said)}% to {max(said)}%"


def prep_said(cut: Mapping[str, Any] | None, item_id: int) -> str | None:
    """A cut prep's line in its details: what it was cut to, of what, and why."""
    if not cut or str(item_id) not in cut.get("hours", {}):
        return None
    was, now = cut["hours"][str(item_id)]
    if even(cut):
        every = round(cut["share"] * 100)
        return f"Cut to {hours_said(now)} of {hours_said(was)}: your rule cuts every exam's prep to {every}%"
    share = round(now / was * 100) if was else 100
    return (f"Cut to {hours_said(now)} of {hours_said(was)} ({share}%): your rule cuts exam prep to what fits before "
            "each exam, the same share where exams share their days")  # fmt: skip
