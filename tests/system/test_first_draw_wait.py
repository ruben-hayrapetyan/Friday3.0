"""The learning pipeline's first wait outlasts compiling the planner (5 Dec: 120 s failed all six fresh servers started
at once on debian, which took 191-199 s; one alone took 62 s, a compiled one 13-17 s)."""

from tests.system.test_learning_pipeline import FIRST_DRAW_S

COLD_SIX_AT_ONCE_S = 199  # the slowest measured


def test_the_first_questions_are_awaited_twice_as_long_as_the_slowest_cold_start() -> None:
    assert FIRST_DRAW_S >= 2 * COLD_SIX_AT_ONCE_S
