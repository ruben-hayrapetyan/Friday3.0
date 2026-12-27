"""Where how sure Friday is of a length decides whether something is on time (24 Dec, change 7: "Only when the range
decides whether something else is late, once for each to-do, in the Inbox")."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from typing import Any

from friday.core.time import UNIT_MIN
from friday.engine.executor import ExecutorInput, Job, edf
from friday.engine.problem import Problem


@dataclass(frozen=True)
class RangeMatters:
    item_id: int
    due_utc: int
    itself: bool  # at its longest it's late itself; else other work due by then is

    def saved(self) -> dict[str, Any]:
        return asdict(self)


def range_matters(problem: Problem, inp: ExecutorInput) -> list[RangeMatters]:
    """The to-dos on time at their most likely length whose longest (`EngineItem.spare`) no plan could fit without
    something due in these days late, the soonest due first: by the same earliest-due-first check that says how much
    later work could start. It forgets meals and each day's most, so it asks only when there's no doubt."""

    def late(jobs: Iterable[Job]) -> set[str]:
        finish = edf(list(jobs), inp.free).finish
        return {j.key for j in inp.jobs if finish[j.key] > j.due and j.due <= problem.grid.horizon_end}

    unsure = [j for j in inp.jobs if problem.items[j.key].spare and j.due <= problem.grid.horizon_end]
    if not unsure:
        return []
    already, out = late(inp.jobs), []
    for job in sorted(unsure, key=lambda j: (j.due, j.order)):
        longest = replace(job, minutes=job.minutes + problem.items[job.key].spare * UNIT_MIN)
        then = late(longest if j is job else j for j in inp.jobs) - already
        if then and job.key not in already:
            out.append(RangeMatters(int(job.key.removeprefix("item:")), job.due, job.key in then))
    return out
