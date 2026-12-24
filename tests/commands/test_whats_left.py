"""What's left of a to-do under way (24 Dec, change 7: "You're halfway: about 2h 15m left"). When its length is Friday's
to say, the time so far and how much you say is done move it, and past the guess it never says nothing is left. One
place decides it (planner/progress.py `stand`), so its details, the plan and the Now bar say the same. A length you
typed is kept: what's left is that, less what's done. Monday 2026-10-19 in New York."""

import random
from pathlib import Path
from typing import Any

import pytest

from friday.planner.build import build_problem, key_of
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def add(app: App, title: str = "Chem problem set 9", **more: Any) -> int:
    return app.do("add", title=title, preset="Assignment", due="2026-10-23T17:00", **more)["item"]["id"]


def guessed(app: App, minutes: int = 240) -> int:
    """One whose length Friday decided, 4h within 3h to 5h 15m or as sure as that."""
    made = add(app)
    low, high = max(15, minutes * 3 // 4 // 15 * 15), -(-minutes * 21 // 16 // 15) * 15
    app.conn.execute(
        "UPDATE items SET duration_units = ?, friday_estimate_units = ?, "
        "estimate_detail = json_set(estimate_detail, '$.range', json_array(?, ?)) WHERE id = ?",
        [minutes // 15, minutes // 15, low, high, made],
    )
    return made


def worked(app: App, id: int, minutes: int, upto: str = "2026-10-19T09:00") -> None:
    app.at(upto)
    start = app.now_utc - minutes
    app.now_utc = start
    app.do("start", id=id)
    app.now_utc = start + minutes
    app.do("stop", id=id)


def item(app: App, id: int) -> dict[str, Any]:
    return app.do("item", id=id)["item"]


def planned(app: App, id: int) -> int:
    """How long the plan gives it from now on, all told: what it's asked to plan (`build`'s need)."""
    snapshot = take_snapshot(app.conn, app.now_utc)
    found = build_problem(build_input(snapshot)).items.get(key_of(id))
    return found.need * 15 if found else 0


def test_nothing_done_yet_all_of_the_guess_is_left(app: App) -> None:
    made = item(app, guessed(app))
    assert (made["done_min"], made["remaining_min"], made["duration_min"]) == (0, 240, 240)
    assert (made["share"], made["timed_min"], made["length_range"]) == (None, 0, [180, 315])


def test_halfway_the_time_so_far_moves_what_is_left(app: App) -> None:
    made = guessed(app)
    worked(app, made, 150)
    out = app.do("progress", id=made, share=0.5)["item"]
    assert out["share"] == 0.5 and out["timed_min"] == 150 and out["done_min"] == 150
    assert out["remaining_min"] == 120  # between the guess's 1h 30m more and as long again as it took so far
    assert out["duration_min"] == 270 and out["length_range"][0] < 270 < out["length_range"][1]
    assert item(app, made) == out and planned(app, made) == 120


def test_past_the_guess_something_is_still_left_and_planned(app: App) -> None:
    """It said "none left" and left the plan, with the to-do still open."""
    made = guessed(app, 120)
    worked(app, made, 150)
    out = item(app, made)
    assert out["remaining_min"] >= 30 and planned(app, made) == out["remaining_min"]
    assert out["share"] is None and out["duration_min"] == pytest.approx(150 + out["remaining_min"], abs=8)
    assert app.do("review")["finished"] == []


def test_all_of_it_said_done_is_nothing_left(app: App) -> None:
    made = guessed(app)
    worked(app, made, 60)
    assert app.do("progress", id=made, share=1)["item"]["remaining_min"] == 0
    assert planned(app, made) == 0 and [i["id"] for i in app.do("review")["finished"]] == [made]


def test_said_with_nothing_timed_that_share_of_the_guess_is_done(app: App) -> None:
    made = guessed(app)
    out = app.do("progress", id=made, share=0.75)["item"]
    assert (out["remaining_min"], out["duration_min"], out["share"], out["timed_min"]) == (60, 240, 0.75, 0)
    assert planned(app, made) == 60


def test_worked_on_after_you_said_it_the_share_moves_on_with_it(app: App) -> None:
    made = guessed(app)
    worked(app, made, 60, "2026-10-19T08:00")
    app.do("progress", id=made, share=0.5)
    before = item(app, made)
    worked(app, made, 45, "2026-10-19T10:00")
    after = item(app, made)
    assert 0.5 < after["share"] < 1 and after["remaining_min"] < before["remaining_min"]
    assert after["timed_min"] == 105 and planned(app, made) == after["remaining_min"]


def test_start_over_counts_nothing_as_done(app: App) -> None:
    made = guessed(app)
    worked(app, made, 150)
    out = app.do("progress", id=made, share=0)["item"]
    assert (out["remaining_min"], out["duration_min"], out["share"], out["timed_min"]) == (240, 240, None, 0)
    worked(app, made, 30, "2026-10-19T11:00")
    assert item(app, made)["timed_min"] == 30


# ---- a length you typed is yours ----


def test_a_length_you_typed_is_kept(app: App) -> None:
    made = add(app, duration_min=240)
    worked(app, made, 150)
    out = item(app, made)
    assert (out["remaining_min"], out["duration_min"], out["share"], out["length_range"]) == (90, 240, None, None)
    out = app.do("progress", id=made, share=0.5)["item"]
    assert (out["remaining_min"], out["duration_min"], out["share"], out["timed_min"]) == (120, 240, 0.5, 150)
    assert planned(app, made) == 120
    worked(app, made, 130, "2026-10-19T12:00")
    assert item(app, made)["remaining_min"] == 0  # your own length, used up: "finished?", as ever


@pytest.mark.parametrize("share", [None, 0.5, 0.25])
def test_more_time_typed_while_under_way_is_that_much_more_left(app: App, share: float | None) -> None:
    """+30m beside "about 2h left" is 2h 30m left, whatever was said before: never less than it was."""
    made = guessed(app)
    worked(app, made, 150)
    if share:
        app.do("progress", id=made, share=share)
    before = item(app, made)
    out = app.do("edit", id=made, duration_min=before["duration_min"] + 30)["item"]
    assert out["length_by"] == "you" and out["duration_min"] == before["duration_min"] + 30
    assert out["remaining_min"] == pytest.approx(before["remaining_min"] + 30, abs=8)
    assert item(app, made)["remaining_min"] == out["remaining_min"]
    app.do("undo", command_id=app.results[-2].command_id)
    assert item(app, made) == before


def test_given_back_to_friday_what_you_said_is_done_stays_said(app: App) -> None:
    made = add(app, duration_min=600)
    app.do("progress", id=made, share=0.5)
    out = app.do("edit", id=made, duration_min=None)["item"]
    assert out["length_by"] == "friday" and out["share"] == 0.5
    assert out["remaining_min"] == out["duration_min"] / 2


# ---- the same rule everywhere ----


def test_a_length_from_before_today_has_no_range_and_the_same_rule(app: App) -> None:
    made = guessed(app, 120)
    app.conn.execute('UPDATE items SET estimate_detail = \'{"method": "usual", "like": 0}\' WHERE id = ?', [made])
    worked(app, made, 150)
    out = item(app, made)
    assert out["remaining_min"] > 0 and out["length_range"] is None and planned(app, made) == out["remaining_min"]


def test_time_only_planned_and_never_said_counts_off_as_it_did(app: App) -> None:
    """A block that went by untimed is taken as done: it's no sign of how long the work takes, so it moves nothing."""
    made = guessed(app, 60)
    app.do("pin", id=made, start="2026-10-19T09:00", end="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T12:00")
    assert planned(app, made) == 0
    app.at("2026-10-20T12:00").do("close_day")
    out = item(app, made)
    assert (out["remaining_min"], out["done_min"], out["timed_min"]) == (0, 60, 0)


def test_what_runs_by_itself_and_what_is_done_are_as_they_were(app: App) -> None:
    laundry = app.do("add", title="Laundry", preset="Assignment", background=True)["item"]["id"]
    worked(app, laundry, 150)
    assert item(app, laundry)["remaining_min"] == 0
    made = guessed(app, 120)
    worked(app, made, 150)
    app.do("done", id=made)
    assert (item(app, made)["remaining_min"], item(app, made)["duration_min"]) == (0, 120)


def test_being_timed_it_says_what_will_be_left_as_the_time_goes(app: App) -> None:
    """The Now bar and the phone tick between answers: they read this rather than count down to nothing."""
    made = guessed(app, 60)
    assert item(app, made)["left_after"] is None  # only while it's timed
    app.do("start", id=made)
    after = item(app, made)["left_after"]
    assert after[0] == 60 and min(after) >= 15 and len(after) >= 32
    app.now_utc += 90
    hold = load_settings(app.conn)["planner"].timer_hold_min  # the plan holds at least this much while it's timed
    assert planned(app, made) == max(hold, 15)
    app.do("stop", id=made)
    assert item(app, made)["remaining_min"] == pytest.approx(after[6], abs=8)


def test_the_bar_knows_what_each_share_would_leave_before_you_pick_it(app: App) -> None:
    made = guessed(app)
    worked(app, made, 150)
    left = app.do("item", id=made)["left_if"]
    assert len(left) == 21
    for n in (0, 5, 10, 19, 20):
        assert app.do("progress", id=made, share=n / 20)["item"]["remaining_min"] == left[n]
        app.do("undo", command_id=app.results[-1].command_id)


@pytest.mark.parametrize("seed", range(8))
def test_whatever_is_timed_and_said_the_plan_gives_it_what_its_details_say(tmp_path: Path, seed: int) -> None:
    app, rng = new_app(tmp_path), random.Random(seed)
    made = guessed(app, rng.choice([30, 60, 120, 240, 480])) if seed % 4 else add(app, duration_min=300)
    for n in range(6):
        if rng.random() < 0.6:
            worked(app, made, rng.randint(5, 200), f"2026-10-{19 + n}T12:00")
        else:
            app.do("progress", id=made, share=rng.randint(0, 19) / 20)
        out = item(app, made)
        assert planned(app, made) == pytest.approx(out["remaining_min"], abs=15)
        if out["length_by"] == "friday":
            assert out["remaining_min"] >= 15 and out["remaining_min"] % 15 == 0
            assert abs(out["duration_min"] - out["done_min"] - out["remaining_min"]) <= 8
            assert out["length_range"][0] <= out["duration_min"] <= out["length_range"][1]
            assert planned(app, made) == out["remaining_min"]


def test_a_plan_drawn_up_past_the_guess_has_it_ahead(app: App) -> None:
    """The plan itself, not only what it's asked: there's time for it after now."""
    made = guessed(app, 60)
    worked(app, made, 90)
    replan(app.conn, app.now_utc)
    blocks = [b for b in app.do("item", id=made)["blocks"] if b["start"] >= "2026-10-19T09:00"]
    assert blocks and app.do("items")[0]["remaining_min"] == item(app, made)["remaining_min"]
