"""A plan made afresh begins two ways, as built and with as many on time as can be, each repaired; the less late one
is the start, and it's the one whose meals are put right (change 6, 24 Dec). The first had its meals seen to before the
two were compared, so when the second won its skipped meals stood, and that work had been for nothing."""

import numpy as np
import pytest

from friday.core.settings import DEFAULTS
from friday.engine import scheduler
from friday.engine.compile import compile_problem
from friday.planner.build import scheduler_config
from tests.bench.yardstick import weeks

WEEK = dict(weeks([100]))["overload-100"]


@pytest.mark.parametrize("wins", ["as built", "fewest late"])
def test_the_meals_of_the_less_late_beginning_are_put_right(monkeypatch: pytest.MonkeyPatch, wins: str) -> None:
    c = compile_problem(WEEK())
    built = scheduler.construct(c)
    second = scheduler.construct(c, order=scheduler.fewest_late_order(c))
    assert (built != second).any()
    late = {built.tobytes(): 5, second.tobytes(): 9}
    if wins == "fewest late":
        late = {built.tobytes(): 9, second.tobytes(): 5}
    fed: list[bytes] = []

    def meals_first(c: object, owner: np.ndarray, *rest: object) -> None:
        fed.append(owner.tobytes())

    monkeypatch.setattr(scheduler, "repair", lambda c, owner, *rest: owner)
    monkeypatch.setattr(scheduler, "deadline_value", lambda c, owner: late[owner.tobytes()])
    monkeypatch.setattr(scheduler, "meals_first", meals_first)
    monkeypatch.setattr(scheduler, "valid", lambda c, owner: True)
    c.__dict__["least"] = 0
    config = scheduler_config(DEFAULTS, threads=1)
    owner, trace = scheduler.started(c, built.copy(), config, np.zeros(1, dtype=np.int64), False, 0)
    better = min(late, key=lambda k: late[k])
    assert owner.tobytes() == better
    assert fed == [better]
    assert ("fewest_late" in trace) == (wins == "fewest late")
