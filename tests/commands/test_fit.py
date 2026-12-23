"""Do I have time for this?: a change tried on a copy of the plan and never kept; what fits, what's tight, what would
be late (quick and exact), and other times for an event that makes work late."""

from pathlib import Path

import pytest

from friday.api.views import FitLate
from friday.commands import fitting, whatif
from friday.commands.fitting import hours, listed
from friday.core.time import parse_local
from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    return new_app(tmp_path)


def busy(app: App, *spans: tuple[str, str]) -> None:
    for start, end in spans:
        app.do("add", title="Lab", when="fixed", start=start, end=end)


def test_a_task_that_fits_says_how_much_room_it_has_and_nothing_is_kept(app: App) -> None:
    items, log = len(app.table("items")), len(app.table("command_log"))
    out = app.do("fit", command="add", input={"text": "essay ~2h due wed 5pm"})
    assert out["verdict"] == "fits" and out["said"].startswith("Fits: ") and out["spare_h"] > 10
    assert (len(app.table("items")), len(app.table("command_log"))) == (items, log)


def test_a_task_with_too_little_room_is_late_and_one_just_fitting_is_tight(app: App) -> None:
    busy(app, ("2026-10-19T09:00", "2026-10-19T20:00"))
    late = app.do("fit", command="add", input={"title": "Problem set", "duration_min": 240, "due": "2026-10-19T22:00"})
    assert late["verdict"] == "late" and late["later"][0]["title"] == "Problem set"
    assert late["said"] == "Would leave Problem set 2 h short of its due"  # 8 to 10pm is all there is
    tight = app.do("fit", command="add", input={"title": "Worksheet", "duration_min": 90, "due": "2026-10-19T22:00"})
    assert tight["verdict"] == "tight" and tight["spare_h"] < 2


def test_an_event_that_makes_work_late_says_what_and_offers_other_times(app: App) -> None:
    # The essay can only be written from 2 to 6pm today; coffee from 2 to 5 leaves it an hour, so it would be two
    # hours late. Tomorrow at the same time takes nothing from it.
    busy(app, ("2026-10-19T09:00", "2026-10-19T14:00"), ("2026-10-19T18:00", "2026-10-19T23:30"))
    app.do("add", title="Essay", duration_min=180, due="2026-10-19T23:00")
    out = app.do("fit", command="add", input={"title": "Coffee", "when": "fixed", "start": "2026-10-19T14:00",
                                              "end": "2026-10-19T17:00"})  # fmt: skip
    assert out["verdict"] == "late" and [x["title"] for x in out["later"]] == ["Essay"]
    assert out["later"][0]["short_h"] == 2.0 and out["said"] == "Would leave Essay 2 h short of its due"
    assert out["instead"][0] == {"start": "2026-10-20T14:00", "end": "2026-10-20T17:00"}


def test_the_exact_check_plans_the_change_and_compares_it_with_the_plan_you_have(app: App) -> None:
    busy(app, ("2026-10-19T09:00", "2026-10-19T14:00"), ("2026-10-19T18:00", "2026-10-19T23:30"))
    app.do("add", title="Essay", duration_min=180, due="2026-10-19T23:00")
    replan(app.conn, app.now_utc)
    late = app.do("fit", command="add", input={"title": "Coffee", "when": "fixed", "start": "2026-10-19T14:00",
                                               "end": "2026-10-19T17:00"}, exact=True)  # fmt: skip
    assert late["exact"] and late["verdict"] == "late" and late["later"][0]["title"] == "Essay"
    fine = app.do("fit", command="add", input={"text": "laundry ~1h"}, exact=True)
    assert fine["verdict"] in ("fits", "tight") and not fine["later"]


def test_work_that_fits_your_free_time_but_not_your_daily_limits_is_tight(app: App) -> None:
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), 3))
    out = app.do("fit", command="add", input={"title": "Report", "duration_min": 480, "due": "2026-10-20T17:00"})
    assert (out["verdict"], out["said"]) == ("tight", "Fits in your free time, but not within your daily limits: "
                                                      "check exactly")  # fmt: skip
    assert app.do("fit", command="add", input={"text": "laundry ~1h"})["verdict"] == "fits"  # no due, no limit


def test_the_exact_check_says_when_it_fits_only_with_later_nights(app: App) -> None:
    busy(app, ("2026-10-19T09:00", "2026-10-19T21:00"))
    replan(app.conn, app.now_utc)
    out = app.do("fit", command="add", input={"title": "PS", "duration_min": 150, "due": "2026-10-20T08:00"},
                 exact=True)  # fmt: skip
    assert out["verdict"] == "tight" and out["later_nights"] and not out["later"]
    assert out["said"] == "Fits, but only with later nights than you have now"


def test_an_event_over_twelve_hours_is_offered_no_other_times(app: App) -> None:
    app.do("add", title="Essay", duration_min=180, due="2026-10-19T23:00")
    out = app.do("fit", command="add", input={"title": "Trip", "when": "fixed", "start": "2026-10-19T09:00",
                                              "end": "2026-10-20T09:00"})  # fmt: skip
    assert out["verdict"] == "late" and out["instead"] == []


# 23 Dec, the audit: prep for an exam is never planned after it, so an hour that no longer fits is left out. Fit and
# What if said the prep would "finish 1 h after its due" while the calendar beside it ended the prep before the quiz.
def test_work_never_done_after_its_due_is_said_as_short_of_it_not_as_finishing_late(app: App) -> None:
    whatif.BEFORE.clear()
    busy(app, ("2026-10-19T09:00", "2026-10-19T19:00"))
    app.do("add", title="Chem quiz", when="fixed", event_kind="exam", start="2026-10-20T08:00", end="2026-10-20T09:00")
    prep = app.do("add", title="Chem quiz prep", preset="Exam prep", duration_min=180, due="2026-10-20T08:00")
    replan(app.conn, app.now_utc)
    movie = {"title": "Movie", "when": "fixed", "start": "2026-10-19T19:00", "end": "2026-10-19T22:00"}
    exact = app.do("fit", command="add", input=movie, exact=True)
    tried = app.do("whatif", changes=[{"command": "add", "input": movie}], start="2026-10-19T00:00",
                   end="2026-10-26T00:00")  # fmt: skip
    planned = sum(minutes(b) for b in tried["plan"]["blocks"] if b["item_id"] == prep["item"]["id"])
    short = (180 - planned) / 60
    assert short > 0 and not [b for b in tried["plan"]["blocks"] if b["title"] == "Chem quiz prep"
                              and b["end"] > "2026-10-20T08:00"]  # fmt: skip
    said = f"Would leave Chem quiz prep {hours(180 - planned)} short of its due"
    assert (exact["said"], tried["said"]) == (said, said)
    assert exact["later"][0]["short_h"] == tried["later"][0]["short_h"] == pytest.approx(short, abs=0.01)


def minutes(block: dict) -> int:
    return int((parse_local(block["end"]) - parse_local(block["start"])).total_seconds() // 60)


def test_each_late_thing_is_said_in_its_own_way() -> None:
    late = lambda title, short, after=2.0, before=0.0: FitLate(  # noqa: E731
        item_id=1, title=title, before_h=before, after_h=after, short_h=short
    )
    assert listed([late("Prep", 1.0)]) == "Would leave Prep 1 h short of its due"
    assert listed([late("Prep", 1.0), late("Essay", None)]) == (
        "Would leave Prep 1 h short of its due and make Essay finish 2 h after its due"
    )
    assert listed([late("Essay", None, 3.0, 1.0), late("Prep", 0.5), late("Lab", 1.0)]) == (
        "Would make Essay finish 2 h later past its due and leave Prep 30 min short of its due, and 1 more"
    )
    assert listed([late("Prep", 1.0), late("Lab", 2.0)]) == "Would leave Prep 1 h and Lab 2 h short of their dues"


# 23 Dec, the audit: "Check exactly" looked at hard dues only and said "Fits: nothing gets later" of an event What if
# said "Would push Reading past its due" of, and "1 blocks move".
def test_check_exactly_and_what_if_agree_about_a_soft_due_it_pushes_work_past(app: App) -> None:
    whatif.BEFORE.clear()
    busy(app, ("2026-10-19T09:00", "2026-10-19T18:00"))
    app.do("add", title="Reading", duration_min=120, due="2026-10-19T23:59", firmness="soft")
    replan(app.conn, app.now_utc)
    dinner = {"title": "Dinner out", "when": "fixed", "start": "2026-10-19T18:00", "end": "2026-10-19T21:30"}
    exact = app.do("fit", command="add", input=dinner, exact=True)
    tried = app.do("whatif", changes=[{"command": "add", "input": dinner}], start="2026-10-19T00:00",
                   end="2026-10-26T00:00")  # fmt: skip
    assert exact["verdict"] == tried["verdict"] == "late"
    assert exact["said"] == tried["said"] == "Would push Reading past its due"
    quick = app.do("fit", command="add", input=dinner)  # it looks at hard dues only, and says only that
    assert quick["said"] == "Fits: no deadline gets later"


def test_one_block_moves_and_two_move() -> None:
    assert [fitting.moving(n) for n in (0, 1, 2)] == ["", ", 1 block moves", ", 2 blocks move"]


# 23 Dec, the audit: other times for an event you moved counted its old place as busy too, so good ones were left out.
def test_a_moved_events_old_place_is_free_for_the_other_times_it_offers(app: App) -> None:
    busy(app, ("2026-10-19T09:00", "2026-10-19T14:00"))
    dinner = app.do("add", title="Dinner", when="fixed", start="2026-10-19T18:00", end="2026-10-19T19:00")
    app.do("add", title="Essay A", duration_min=180, due="2026-10-19T17:00")
    app.do("add", title="Essay B", duration_min=60, due="2026-10-19T19:00")
    moved = {"id": dinner["item"]["id"], "start": "2026-10-19T15:00", "end": "2026-10-19T16:00"}
    out = app.do("fit", command="edit", input=moved)
    assert out["verdict"] == "late" and "Essay A" in out["said"]
    assert out["instead"][0] == {"start": "2026-10-19T17:00", "end": "2026-10-19T18:00"}
    there = app.do("fit", command="edit", input=moved | out["instead"][0])
    assert there["verdict"] != "late"
