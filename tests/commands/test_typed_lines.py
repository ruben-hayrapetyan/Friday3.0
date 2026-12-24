"""Typed lines, added: what the audit of 23 Dec found saved wrong, end to end (the readings themselves are in
tests/core/test_quickadd_said_in_words.py)."""

from pathlib import Path

import pytest

from friday.core.time import parse_utc, to_local
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-12-23T15:00", horizon_days=14)  # a Wednesday


def local(stored: str | None) -> str:
    return f"{to_local(parse_utc(stored), TZ):%a %m-%d %H:%M}" if stored else ""


def test_a_range_in_words_is_saved_with_its_day_and_both_its_times(app: App) -> None:
    item = app.do("add", text="meeting tomorrow 3pm to 4pm")["item"]
    assert (item["title"], item["start"], item["end"]) == ("meeting", "2026-12-24T15:00", "2026-12-24T16:00")


def test_a_due_every_friday_is_a_weekly_assignment_due_then(app: App) -> None:
    app.do("add", text="pset due every friday 5pm")
    made = app.table("items")
    assert {(i["title"], i["preset"], i["when_kind"]) for i in made} == {("pset", "Assignment", "window")}
    assert [local(i["due_utc"]) for i in made][:2] == ["Fri 12-25 17:00", "Fri 01-01 17:00"]


def test_a_daily_due_whose_time_has_gone_today_starts_tomorrow(app: App) -> None:
    app.do("add", text="stretch log every day due 2pm")
    assert local(app.table("items")[0]["due_utc"]) == "Thu 12-24 14:00"


def test_rent_on_the_first_falls_on_the_first(app: App) -> None:
    app.do("add", text="rent every month on the 1st")
    made = app.table("items")
    assert {i["title"] for i in made} == {"rent"}
    assert all(i["occurrence_date"].endswith("-01") for i in made) and made


@pytest.mark.parametrize("text", ["rent on the 1st of every month", "rent every month on the 1st", "rent every 1st"])
def test_and_is_due_that_day_as_said_once_it_is(app: App, text: str) -> None:
    """24 Dec, the audit: each was due a whole month later, so Friday could plan the rent for the 27th."""
    app.do("add", text=text)
    first = app.table("items")[0]
    assert (local(first["release_utc"]), local(first["due_utc"])) == ("Fri 01-01 04:00", "Sat 01-02 04:00")


def test_mon_to_fri_with_a_time_is_those_five_days(app: App) -> None:
    app.do("add", text="gym mon-fri 7am")
    starts = [local(i["start_utc"]) for i in app.table("items")]
    assert {s[:3] for s in starts} == {"Mon", "Tue", "Wed", "Thu", "Fri"} and {s[-5:] for s in starts} == {"07:00"}


def test_a_numbered_lab_makes_no_tag(app: App) -> None:
    item = app.do("add", text="lab #3 due fri")["item"]
    assert (item["title"], item["area"]) == ("lab #3", None) and app.table("areas") == []


def test_a_form_for_next_year_makes_no_tag_and_is_a_task(app: App) -> None:
    for more in ({"text": "File FAFSA 2027 due mar 1"}, {"title": "File FAFSA 2027", "due": "2027-03-01T17:00"}):
        item = app.do("add", **more)["item"]
        assert (item["preset"], item["area"]) == ("Task", None)
    assert app.do("parse", text="File FAFSA 2027 due mar 1")["fields"].get("area") is None
    app.do("area_add", name="CS 2027")
    assert app.do("add", text="CS 2027 worksheet due mar 1")["item"]["area"] == "CS 2027"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("exercise 30m", "Errand"),
        ("buy paper towels", "Errand"),
        ("pick up lab results", "Errand"),
        ("prep for camping trip due fri", "Task"),
        ("get ready for party due fri", "Task"),
        ("read chapter 3 due fri", "Reading"),
        ("prep for midterm due fri", "Exam prep"),
    ],
)
def test_an_everyday_to_do_isnt_schoolwork(app: App, text: str, kind: str) -> None:
    assert app.do("add", text=text)["item"]["preset"] == kind
