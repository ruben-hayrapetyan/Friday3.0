"""How well Friday's lengths do, in Insights (24 Dec, change 7): your own finished work, each to-do guessed only from
what was timed before it, beside what you typed yourself. Made-up histories."""

import random
import time
from pathlib import Path
from typing import Any

import pytest

from friday.commands.estimates import friday_guess
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app
from tests.commands.test_friday_decides import finish


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-03-02T09:00")


def judged(app: App) -> dict[str, Any]:
    return app.do("insights", weeks=4)["lengths"]


def lived(app: App, n: int, seed: int = 1, typed: float = 0.5) -> list[tuple[int, int | None]]:
    """`n` finished and timed, some with a length typed: what each took, and what was typed."""
    rng, out = random.Random(seed), []
    usual = {"Problem set": 200, "Reading ch": 50, "Lab report": 150}
    for i in range(n):
        title = rng.choice(list(usual))
        took = max(5, round(usual[title] * rng.lognormvariate(0, 0.4)))
        own = max(15, round(took * rng.choice([0.5, 0.5, 2, 1]) / 15) * 15) if rng.random() < typed else None
        kind = "Reading" if title == "Reading ch" else "Assignment"
        made = app.do("add", title=f"{title} {i}", preset=kind, **({"duration_min": own} if own else {}))["item"]["id"]
        app.now_utc += 1440
        app.do("done", id=made, actual_min=took)
        out.append((took, own))
    return out


def test_until_there_is_enough_it_says_how_many_more(app: App) -> None:
    """Ten to learn from, then twenty to judge by: with fewer, the share inside the range could be off by more than
    ten in a hundred, and one odd day would swing it."""
    assert judged(app) == {"timed": 0, "need": 30, "judged": 0, "friday_off": None, "inside": None, "typed": 0,
                           "you_off": None}  # fmt: skip
    lived(app, 29)
    found = judged(app)
    assert (found["timed"], found["need"], found["friday_off"], found["you_off"]) == (29, 30, None, None)
    lived(app, 1, seed=2)
    assert judged(app)["friday_off"] is not None


def test_each_is_guessed_only_from_what_was_timed_before_it(app: App) -> None:
    """Worked out all at once, and the same as asking Friday on each day: nothing later is peeked at."""
    rng, offs, inside = random.Random(3), [], []
    for i in range(34):
        title, took = f"{rng.choice(['Problem set', 'Essay draft'])} {i}", rng.randint(20, 500)
        settings = load_settings(app.conn)
        guess = friday_guess(Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, settings), title, None,
                             "Assignment")  # fmt: skip
        assert guess is not None
        if i >= 10:
            offs.append(max(took / guess.minutes, guess.minutes / took))
            low, high = guess.detail["range"]
            inside.append(low <= took <= high)
        finish(app, title, took)
    found = judged(app)
    middle = sorted(offs)
    assert found["judged"] == 24 and found["inside"] == pytest.approx(sum(inside) / 24, abs=0.006)
    assert found["friday_off"] == pytest.approx((middle[11] + middle[12]) / 2, abs=0.006)


def test_your_own_lengths_beside_it(app: App) -> None:
    kept = lived(app, 40)
    offs = sorted(max(took / own, own / took) for took, own in kept[10:] if own)
    found = judged(app)
    assert found["typed"] == len(offs) >= 5
    assert offs[len(offs) // 2 - 1] - 0.01 <= found["you_off"] <= offs[len(offs) // 2] + 0.01


def test_with_hardly_any_typed_yours_isnt_judged(app: App) -> None:
    lived(app, 32, typed=0)
    found = judged(app)
    assert found["friday_off"] and found["typed"] == 0 and found["you_off"] is None


def test_meals_and_goals_and_what_was_only_checked_off_arent_guesses(app: App) -> None:
    for n in range(4):
        finish(app, f"Dinner {n}", 40, "Routine")
        made = app.do("add", title=f"Email {n}", preset="Errand")["item"]["id"]
        app.do("done", id=made)
    assert judged(app)["timed"] == 0


def test_it_says_nothing_of_a_guess_you_switched_off(app: App) -> None:
    """Off, a new length is its size's or its kind's usual one, and nothing timed is in it: there's no guess
    to judge."""
    lived(app, 31)
    app.do("learn_module", module="durations", use=False)
    assert judged(app) is None


def test_two_hundred_timed_dont_slow_insights(app: App) -> None:
    lived(app, 200)
    began = time.process_time()
    judged(app)
    first = time.process_time() - began
    began = time.process_time()
    app.do("insights", weeks=12)
    again = time.process_time() - began
    print(f"first {first * 1000:.0f} ms, then {again * 1000:.0f} ms")
    assert first < 0.6 and again < 0.25
