"""Linear programs: numbers to choose, each between its limits, what rows of them must come to, and a sum to make least.

Solved by HiGHS as scipy carries it, which is there wherever Python is: a computer, a server, a browser (25 Dec; it was
OR-Tools' HiGHS, on computers only). Its simplex runs on one thread and always the same way, so the same program gives
the same answer.
"""

from collections.abc import Iterable, Mapping

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_array

NO_LIMIT = float("inf")
Terms = Mapping[int, float]  # a number's place in the program → how many times it counts


class LinearProgram:
    def __init__(self) -> None:
        self.least: list[float] = []
        self.most: list[float] = []
        self.said_low: list[float] = []
        self.said_high: list[float] = []
        self.row_ends: list[int] = [0]
        self.places: list[int] = []
        self.times: list[float] = []

    def number(self, most: float = NO_LIMIT) -> int:
        """A new number from 0 up to `most`; returns its place."""
        self.least.append(0.0)
        self.most.append(most)
        return len(self.most) - 1

    def hold(self, terms: Terms, low: float = -NO_LIMIT, high: float = NO_LIMIT) -> None:
        """The sum of `terms` stays from `low` to `high`."""
        self.places += terms.keys()
        self.times += terms.values()
        self.row_ends.append(len(self.places))
        self.said_low.append(low)
        self.said_high.append(high)

    def minimize(self, terms: Terms) -> tuple[float, np.ndarray]:
        """The least the sum of `terms` can be with everything held, and the numbers that make it so."""
        if not self.most:  # nothing to choose, as in a week with no to-dos, which HiGHS isn't asked: every sum is zero
            if any(low > 0 or high < 0 for low, high in zip(self.said_low, self.said_high, strict=True)):
                raise RuntimeError("the linear program wasn't solved: it has no numbers to hold its sums with")
            return 0.0, np.zeros(0)
        cost = np.zeros(len(self.most))
        cost[list(terms.keys())] = list(terms.values())
        rows = csr_array((self.times, self.places, self.row_ends), shape=(len(self.said_low), len(self.most)))
        held = LinearConstraint(rows, self.said_low, self.said_high) if self.said_low else ()
        found = milp(cost, bounds=Bounds(self.least, self.most), constraints=held)  # nothing in it need be whole
        if found.status != 0:
            raise RuntimeError(f"the linear program wasn't solved: {found.message}")
        return float(found.fun), found.x


def total(places: Iterable[int]) -> dict[int, float]:
    """The plain sum of some numbers."""
    return dict.fromkeys(places, 1.0)
