"""A few random worlds in the ordinary suite (tests/stress/random_worlds.py; the big runs are on debian, TESTING.md):
each world's every plan has to pass every check, after every change."""

import pytest

from tests.commands.helpers import FULL_PLANS, QUICK_ENGINE
from tests.stress.random_worlds import play


# 7: a light week asleep by day; 15: short nights; 202: a usual week in Auckland. Overloaded worlds take minutes each:
# the big runs have them (101 had become one: 13 minutes of the whole check's 34, 23 Dec).
@pytest.mark.parametrize("seed", [7, 15, 202])
def test_a_random_world_breaks_nothing(seed: int) -> None:
    outcome = play(seed, changes=6, engine=None if FULL_PLANS else QUICK_ENGINE)
    assert outcome.steps == 6, outcome.issues
    assert outcome.issues == [], "\n".join(
        f"step {i['step']} after {i['after']!r}: {i['issue']}" for i in outcome.issues
    )
