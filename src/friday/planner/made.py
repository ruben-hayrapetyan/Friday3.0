"""A week's plan, searched for and put together."""

import numpy as np

from friday.core.another import by_another
from friday.planner.assemble import AssembledPlan, assemble
from friday.planner.snapshot import Snapshot
from friday.planner.solve import solve


@by_another
def made(snapshot: Snapshot, warm: bool, cancel: np.ndarray | None = None) -> AssembledPlan:
    return assemble(snapshot, solve(snapshot, warm, cancel))
