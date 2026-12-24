"""Settings → Repeating's list (8 Nov): an event made to repeat is listed as an event, not flexible work (its template
keeps the kind as `when`, which the list read as `when_kind` and missed); each row names its next open time, which
the row opens in its editor, and how it repeats, for the editor's Repeats."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.commands.test_repeats_changed_later import read


def test_an_event_made_to_repeat_is_an_event_with_its_next_time_and_rule(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-11-02T09:00")
    app.do("add", title="Gym with Sam", when="fixed", start="2026-11-09T17:00", end="2026-11-09T18:00", every="mon")
    app.do("series_add", title="Laundry", every="mon", duration_min=60)
    rows = {r["title"]: r for r in app.do("series_list")}
    gym, laundry = rows["Gym with Sam"], rows["Laundry"]
    assert gym["fixed"] is True and laundry["fixed"] is False
    first = min((i for i in app.table("items") if i["series_id"] == gym["id"]), key=lambda i: i["start_utc"])
    assert gym["next_id"] == first["id"]
    assert "FREQ=WEEKLY" in gym["rule"] and "BYDAY=MO" in gym["rule"]


# 24 Dec, the audit: a repeating event's "Next" was its first time ever, weeks gone (nothing marks a past event done),
# and "Before your next break" counted breaks from there, so it offered one already over.


def listed(app: App, title: str) -> dict:
    return next(r for r in app.do("series_list") if r["title"] == title)


def gym_since_september(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-09-01T09:00")
    app.do("add", title="Gym", when="fixed", start="2026-09-02T19:00", end="2026-09-02T20:00", every="wed")
    for day in ("2026-09-20", "2026-10-10", "2026-10-19"):  # the nights that make the later weeks
        app.at(f"{day}T09:00").do("materialize")
    return app


def test_next_is_the_next_time_from_now_weeks_after_its_first(tmp_path: Path) -> None:
    app = gym_since_september(tmp_path)
    row = listed(app, "Gym")
    assert row["next"] == "2026-10-21T19:00"
    (opened,) = [i for i in app.table("items") if i["id"] == row["next_id"]]
    assert opened["occurrence_date"] == "2026-10-21"


@pytest.mark.parametrize(("now", "following"), [("19:59", "2026-10-21"), ("20:00", "2026-10-28")])
def test_one_you_are_at_is_still_the_next_until_it_ends(tmp_path: Path, now: str, following: str) -> None:
    app = gym_since_september(tmp_path)
    app.at(f"2026-10-21T{now}")
    assert listed(app, "Gym")["next"] == f"{following}T19:00"


def test_next_passes_over_a_time_you_skipped(tmp_path: Path) -> None:
    app = gym_since_september(tmp_path)
    app.do("skip", id=listed(app, "Gym")["next_id"])
    assert listed(app, "Gym")["next"] == "2026-10-28T19:00"


def test_an_event_whose_times_are_all_over_has_none_coming(tmp_path: Path) -> None:
    """ "None coming up", as the page says for a repeat with no next; a calendar's own may have none for a while."""
    app = new_app(tmp_path)
    days = ("2026-10-20", "2026-10-27")
    google = FakeGoogle({"Work@group": [
        event(f"c_{n}", "Class", f"{d}T10:00", f"{d}T11:00", recurringEventId="c") for n, d in enumerate(days)
    ]}, rules={"c": "FREQ=WEEKLY;BYDAY=TU"})  # fmt: skip
    read(app, google)
    app.at("2026-10-21T09:00")
    assert listed(app, "Class")["next"] == "2026-10-27T10:00"
    app.at("2026-11-02T09:00")
    assert (listed(app, "Class")["next"], listed(app, "Class")["next_id"]) == (None, None)


def test_a_to_do_that_is_late_is_still_the_one_to_open(tmp_path: Path) -> None:
    """Its next is the oldest one still open: that's the one to do, whatever day it was due."""
    app = new_app(tmp_path)
    app.do("series_add", title="Laundry", every="mon", duration_min=60)
    first = listed(app, "Laundry")["next_id"]
    app.at("2026-11-04T09:00").do("materialize")
    assert listed(app, "Laundry")["next_id"] == first


# 24 Dec, the audit: "May 25 · 17 more times" with 32 to come: only the times already made, 17 weeks of them, counted.


@pytest.mark.parametrize(
    ("every", "end", "left"),
    [
        ("tue", {"last": "2027-05-25"}, 32),
        ("rrule:FREQ=DAILY", {"times": 200}, 200),
        ("tue", {"last": "2026-11-03"}, 3),
    ],
)
def test_the_times_left_are_all_of_them_up_to_its_end(tmp_path: Path, every: str, end: dict, left: int) -> None:
    app = new_app(tmp_path)
    app.do("add", title="Gym", when="fixed", start="2026-10-20T07:00", end="2026-10-20T08:00", every=every)
    app.do("series_end", id=1, **end)
    assert listed(app, "Gym")["left"] == left
    app.at("2026-10-20T07:30")  # it's on: still one of them
    assert listed(app, "Gym")["left"] == left
    app.at("2026-10-20T08:00")  # over: one less, as the next one is the one after
    assert listed(app, "Gym")["left"] == left - 1


def test_a_skipped_time_is_not_one_left_nor_one_a_rule_leaves_out(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("add", title="Gym", when="fixed", start="2026-10-20T07:00", end="2026-10-20T08:00",
           every="rrule:FREQ=WEEKLY;BYDAY=TU;EXDATE=20270518T070000")  # fmt: skip
    app.do("series_end", id=1, last="2027-05-25")
    app.do("skip", id=listed(app, "Gym")["next_id"])
    assert listed(app, "Gym")["left"] == 30


def test_a_repeat_switched_off_has_none_left_to_come(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("add", title="Gym", when="fixed", start="2026-10-20T07:00", end="2026-10-20T08:00", every="tue")
    app.do("series_end", id=1, last="2027-05-25")
    app.do("series_stop", id=1)
    assert listed(app, "Gym")["left"] == 0


def test_a_calendars_own_repeat_counts_past_the_weeks_read_so_far(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    days = [date(2026, 10, 20) + timedelta(days=7 * n) for n in range(4)]
    google = FakeGoogle({"Work@group": [
        event(f"c_{n}", "Class", f"{d}T10:00", f"{d}T11:00", recurringEventId="c") for n, d in enumerate(days)
    ]}, rules={"c": "FREQ=WEEKLY;BYDAY=TU;UNTIL=20270525T140000Z"})  # fmt: skip
    read(app, google)
    assert (listed(app, "Class")["ends"], listed(app, "Class")["left"]) == ("2027-05-25", 32)


def test_a_repeat_with_no_real_end_is_counted_without_hanging(tmp_path: Path) -> None:
    """Some calendars write "never" as the last day of the year 9999."""
    app = new_app(tmp_path)
    app.do("add", title="Pill", when="fixed", start="2026-10-20T07:00", end="2026-10-20T07:15",
           every="rrule:FREQ=DAILY;UNTIL=99991231T235959")  # fmt: skip
    assert listed(app, "Pill")["left"] is None
