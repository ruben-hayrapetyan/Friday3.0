"""A week's plan, searched for and put together: here, or by whoever else does that while Friday answers (in a page, its
other worker: page/asked.py)."""

from collections.abc import Callable
from contextvars import ContextVar

import numpy as np

from friday.planner.assemble import AssembledPlan, assemble
from friday.planner.snapshot import Snapshot
from friday.planner.solve import solve

ELSEWHERE: ContextVar[Callable[[Snapshot, bool], AssembledPlan] | None] = ContextVar("elsewhere", default=None)


def made(snapshot: Snapshot, warm: bool, cancel: np.ndarray | None = None) -> AssembledPlan:
    if elsewhere := ELSEWHERE.get():
        return elsewhere(snapshot, warm)
    return assemble(snapshot, solve(snapshot, warm, cancel))
