"""The learned energy map (DESIGN §21.7) on data where the answer is known."""

import numpy as np

from friday.learn.energy import Seen, prices


def test_hours_where_work_keeps_slipping_get_a_price_and_unseen_ones_none() -> None:
    seen = [Seen(0, 30, happened=False, speed=None) for _ in range(6)]  # Monday 15:00: skipped every time
    seen += [Seen(1, 18, happened=True, speed=1.0) for _ in range(6)]  # Tuesday 09:00: always happens on time
    seen += [Seen(2, 20, happened=False, speed=None) for _ in range(2)]  # Wednesday: too little to judge
    seen += [Seen(d, c, happened=True, speed=1.0) for d in range(3, 7) for c in range(20, 30)]  # most work happens
    grid = prices(seen)
    assert grid[0][30] > 1 and grid[1][18] == 0 and grid[2][20] == 0 and grid[4][10] == 0


def test_work_that_slips_everywhere_alike_prices_no_hour() -> None:
    rng = np.random.default_rng(5)
    seen = [Seen(d, c, bool(rng.random() > 0.3), None) for d in range(7) for c in range(16, 40) for _ in range(6)]
    assert max(max(row) for row in prices(seen)) < 1
