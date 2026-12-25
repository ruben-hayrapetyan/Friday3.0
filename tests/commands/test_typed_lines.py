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


# A repeat whose due has a day of its own (24 Dec, the audit). Its dues were counted from the day the line was typed,
# so "pset every friday due sunday", typed on a Monday, was due every Thursday.


def dues(tmp_path: Path, now: str, **line: object) -> tuple[list[str], list[str]]:
    app = new_app(tmp_path, now=now, horizon_days=14)
    app.do("add", **line)
    made = sorted(app.table("items"), key=lambda i: i["due_utc"])
    assert len(made) > 3
    return [local(i["release_utc"]) for i in made][:4], [local(i["due_utc"]) for i in made][:4]


FRIDAYS_AT_5 = "Fri 10-23 17:00, Fri 10-30 17:00, Fri 11-06 17:00"
THE_5TH = "Thu 11-05 23:59, Sat 12-05 23:59, Tue 01-05 23:59"


@pytest.mark.parametrize(
    ("text", "opens", "due"),
    [
        ("pset every friday due sunday", "Fri 10-23", "Sun 10-25 23:59, Sun 11-01 23:59, Sun 11-08 23:59"),
        # last Friday's is still open: due this Wednesday
        ("pset every friday due wed", "Fri 10-16", "Wed 10-21 23:59, Wed 10-28 23:59, Wed 11-04 23:59"),
        ("pset every friday due friday 5pm", "Fri 10-23", FRIDAYS_AT_5),
        ("pset due friday 5pm every friday", "Fri 10-23", FRIDAYS_AT_5),
        ("pset every friday due 5pm", "Fri 10-23", FRIDAYS_AT_5),
        ("rent every month on the 1st due the 5th", "Sun 11-01", THE_5TH),
        ("rent on the 1st of every month due the 5th", "Sun 11-01", THE_5TH),
        ("pset every other friday due sunday", "Fri 10-23", "Sun 10-25 23:59, Sun 11-08 23:59, Sun 11-22 23:59"),
        ("groceries every week due sunday", "Mon 10-19", "Sun 10-25 23:59, Sun 11-01 23:59, Sun 11-08 23:59"),
    ],
)
def test_a_repeat_on_one_day_due_on_another_is_due_then(tmp_path: Path, text: str, opens: str, due: str) -> None:
    released, came_due = dues(tmp_path, "2026-10-19T14:00", text=text)
    assert (released[0], ", ".join(came_due[:3])) == (f"{opens} 04:00", due)


@pytest.mark.parametrize("now", [f"2026-10-{day}T14:00" for day in range(19, 26)])
def test_whatever_day_its_typed_on(tmp_path: Path, now: str) -> None:
    _, came_due = dues(tmp_path, now, text="pset every friday due sunday")
    assert {d[:3] for d in came_due} == {"Sun"}


@pytest.mark.parametrize("now", [f"2026-10-{day}T14:00" for day in range(19, 26)])
def test_due_on_its_own_day_whatever_day_its_typed_on(tmp_path: Path, now: str) -> None:
    _, came_due = dues(tmp_path, now, text="pset every friday due friday 5pm")
    assert {(d[:3], d[-5:]) for d in came_due} == {("Fri", "17:00")}


@pytest.mark.parametrize(
    "line",
    [{"text": "pset every friday", "due": "2026-10-25T23:59"}, {"text": "pset due sunday", "every": "fri"},
     {"text": "pset every monday due wed", "every": "fri", "due": "2026-10-25T23:59"}],
)  # fmt: skip
def test_the_same_with_the_due_or_the_repeat_picked(tmp_path: Path, line: dict[str, str]) -> None:
    _, came_due = dues(tmp_path, "2026-10-19T14:00", **line)
    assert came_due[:3] == ["Sun 10-25 23:59", "Sun 11-01 23:59", "Sun 11-08 23:59"]


@pytest.mark.parametrize("line", [{"text": "pset due 5pm", "every": "fri"}, {"text": "pset due today", "every": "fri"}])
def test_a_due_today_with_a_repeat_picked_is_due_on_the_repeats_days(tmp_path: Path, line: dict[str, str]) -> None:
    _, came_due = dues(tmp_path, "2026-10-19T14:00", **line)
    assert {d[:3] for d in came_due} == {"Fri"}


def test_a_monthly_bill_is_due_the_same_day_every_month(tmp_path: Path) -> None:
    """ "Rent every month due the 1st", typed on the 24th, was due 8 days after each 24th: March 4."""
    app = new_app(tmp_path, now="2026-12-24T14:00", horizon_days=14)
    app.do("add", text="rent every month due the 1st")
    made = sorted(app.table("items"), key=lambda i: i["due_utc"])
    assert [local(i["due_utc"]) for i in made] == [
        "Fri 01-01 23:59",
        "Mon 02-01 23:59",
        "Mon 03-01 23:59",
        "Thu 04-01 23:59",
    ]
    # and each opens as long before it as the first does, so it can be planned earlier
    assert [local(i["release_utc"]) for i in made][:2] == ["Thu 12-24 04:00", "Sun 01-24 04:00"]


def test_a_bill_due_the_last_day_is_due_every_months_last(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-12-24T14:00", horizon_days=14)
    app.do("add", text="rent every month due the 31st")
    made = sorted(app.table("items"), key=lambda i: i["due_utc"])
    assert [local(i["due_utc"])[4:9] for i in made] == ["12-31", "01-31", "02-28", "03-31"]


@pytest.mark.parametrize(
    ("now", "text", "first"),
    [
        ("2026-12-26T14:00", "pset due every other friday", ["Fri 01-01", "Fri 01-15", "Fri 01-29"]),
        ("2026-12-24T14:00", "laundry every other tue ~1h", ["Tue 12-29", "Tue 01-12", "Tue 01-26"]),
        ("2026-12-24T14:00", "laundry every 2w sat ~1h", ["Sat 12-26", "Sat 01-09", "Sat 01-23"]),
        ("2026-12-26T14:00", "pset due every 3w fri 5pm", ["Fri 01-01", "Fri 01-22", "Fri 02-12"]),
        ("2026-12-24T14:00", "stretch every other tue 11:30am-2pm ~30m", ["Tue 12-29", "Tue 01-12", "Tue 01-26"]),
    ],
)
def test_every_other_week_starts_with_the_coming_one(tmp_path: Path, now: str, text: str, first: list[str]) -> None:
    """The first was skipped: "pset due every other friday", typed on a Saturday, began in two weeks."""
    released, came_due = dues(tmp_path, now, text=text)
    assert [r[:9] for r in released][:3] == first
    if "due" in text:
        assert [d[:9] for d in came_due][:3] == first


# 24 Dec, the user's answers, saved as read (the readings are in tests/core/test_quickadd_hours_and_work.py).


def test_a_party_from_ten_to_one_is_over_after_midnight(app: App) -> None:
    item = app.do("add", text="party fri 10pm-1")["item"]
    assert (item["title"], item["start"], item["end"]) == ("party", "2026-12-25T22:00", "2026-12-26T01:00")


def test_a_lab_every_thursday_is_on_the_calendar_from_one_to_four(app: App) -> None:
    app.do("add", text="Lab every Thursday 1-4")
    made = app.table("items")
    assert {(i["title"], i["preset"], i["when_kind"]) for i in made} == {("Lab", "Class", "fixed")}
    assert [(local(i["start_utc"]), local(i["end_utc"])) for i in made][:2] == [
        ("Thu 12-24 13:00", "Thu 12-24 16:00"),
        ("Thu 12-31 13:00", "Thu 12-31 16:00"),
    ]


def test_ten_hours_of_an_essay_are_work_due_then(app: App) -> None:
    item = app.do("add", text="essay 10h Mon 3pm")["item"]
    assert (item["title"], item["preset"], item["due"], item["start"]) == (
        "essay",
        "Assignment",
        "2026-12-28T15:00",
        None,
    )
    assert app.table("items")[0]["duration_units"] == 40
    exam = app.do("add", text="exam 3h mon 9am")["item"]
    assert (exam["start"], exam["end"]) == ("2026-12-28T09:00", "2026-12-28T12:00")
