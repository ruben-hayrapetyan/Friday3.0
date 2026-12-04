"""Quick-add reads "in 3 days", "in a week", "in two weeks" as a day from today (4 Dec: "due in 3 days" stayed in the
title with no due; only "in 3d" was read)."""

from datetime import date, datetime
from pathlib import Path

import pytest

from friday.core.dates import read_ahead, read_date
from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import parse
from tests.commands.helpers import new_app

NOW = datetime(2026, 10, 18, 10, 0)  # Sunday
TODAY = NOW.date()


def quick(text: str) -> dict:
    return parse(text, NOW, presets=DEFAULT_PRESETS).fields


# glass box: the count and the unit
@pytest.mark.parametrize(
    ("words", "ahead"),
    [
        (["3", "days"], (3, "d", 2)),
        (["1", "day"], (1, "d", 2)),
        (["a", "day"], (1, "d", 2)),
        (["an", "hour"], (1, "h", 2)),
        (["one", "week"], (1, "w", 2)),
        (["2", "weeks"], (2, "w", 2)),
        (["two", "wks"], (2, "w", 2)),
        (["twelve", "days"], (12, "d", 2)),
        (["0", "days"], (0, "d", 2)),
        (["3d"], (3, "d", 1)),
        (["2w"], (2, "w", 1)),
        (["2wks", "later"], (2, "w", 1)),
        (["1.5h"], (1.5, "h", 1)),
        (["1.5", "hours"], (1.5, "h", 2)),
        (["30", "min"], (30, "m", 2)),
        (["45m"], (45, "m", 1)),
        (["2", "hrs"], (2, "h", 2)),
    ],
)
def test_read_ahead(words: list[str], ahead: tuple) -> None:
    assert read_ahead(words) == ahead


@pytest.mark.parametrize(
    "words", [["3", "people"], ["a", "month"], ["three"], [], ["days"], ["few", "days"], ["3x"], ["+3d"], ["d", "3"]]
)
def test_what_isnt_a_time_ahead(words: list[str]) -> None:
    assert read_ahead(words) is None


def test_read_date_uses_the_three_words() -> None:
    assert read_date(["in", "3", "days", "5pm"], 0, TODAY) == (date(2026, 10, 21), 3)
    assert read_date(["in", "a", "week"], 0, TODAY) == (date(2026, 10, 25), 3)
    assert read_date(["in", "3d"], 0, TODAY) == (date(2026, 10, 21), 2)  # the short form as before
    assert read_date(["in", "2w"], 0, TODAY) == (date(2026, 11, 1), 2)
    assert read_date(["in", "2", "hours"], 0, TODAY) is None  # a time, not a date: read_due's
    assert read_date(["in", "1.5", "days"], 0, TODAY) is None  # half a day isn't a date
    assert read_date(["in", "+3d"], 0, TODAY) is None  # as before


# black box: what a line comes out as
@pytest.mark.parametrize(
    ("text", "title", "due"),
    [
        ("tax forms due in 3 days", "tax forms", "2026-10-21T23:59"),
        ("tax forms due in 3d", "tax forms", "2026-10-21T23:59"),
        ("Essay Due In 3 Days", "Essay", "2026-10-21T23:59"),
        ("essay due in three days", "essay", "2026-10-21T23:59"),
        ("essay due in a day", "essay", "2026-10-19T23:59"),
        ("essay due in 1 day", "essay", "2026-10-19T23:59"),
        ("essay due in a week", "essay", "2026-10-25T23:59"),
        ("essay due in one week", "essay", "2026-10-25T23:59"),
        ("essay due in 2 weeks", "essay", "2026-11-01T23:59"),
        ("essay due in two weeks", "essay", "2026-11-01T23:59"),
        ("essay due in 3 days 5pm", "essay", "2026-10-21T17:00"),
        ("essay due in 3 days at 9am", "essay", "2026-10-21T09:00"),
        ("essay by in 3 days", "essay", "2026-10-21T23:59"),
        ("call mom in 3 days", "call mom", "2026-10-21T23:59"),
        ("groceries in two days ~1h", "groceries", "2026-10-20T23:59"),
        ("essay due in 2w", "essay", "2026-11-01T23:59"),
        ("essay due in 2 wks", "essay", "2026-11-01T23:59"),
        ("essay due in 3days", "essay", "2026-10-21T23:59"),
        # hours and minutes from now (10:00), after "due" or "by"
        ("essay due in 2 hours", "essay", "2026-10-18T12:00"),
        ("essay due in an hour", "essay", "2026-10-18T11:00"),
        ("essay due in 1.5h", "essay", "2026-10-18T11:30"),
        ("form by in 30 min", "form", "2026-10-18T10:30"),
        ("form due in 45m", "form", "2026-10-18T10:45"),
        ("form due in 16 hours", "form", "2026-10-19T02:00"),
    ],
)
def test_a_line_with_days_or_weeks_from_now_has_that_due(text: str, title: str, due: str) -> None:
    fields = quick(text)
    assert (fields["title"], fields.get("due_local")) == (title, due)


@pytest.mark.parametrize(
    "text",
    [
        "check in 3 people",
        "meet in 2 hours",  # no "due": maybe how long, so left as said
        "finish essay in 2 hours",
        "join in a minute",
        "essay due in",
        "sign in a week later?",
    ],
)
def test_words_that_only_look_like_it_stay_in_the_title(text: str) -> None:
    fields = quick(text)
    if text == "sign in a week later?":  # "in a week" is said, so it is read; the rest stays
        assert fields.get("due_local") == "2026-10-25T23:59" and fields["title"] == "sign later?"
        return
    assert fields["title"] == text and "due_local" not in fields


def test_every_three_days_is_still_a_repeat_not_a_due() -> None:
    fields = quick("water plants every 3 days")
    assert "due_local" not in fields and fields.get("rrule") == "FREQ=DAILY;INTERVAL=3"


def test_a_repeat_until_two_weeks_from_now() -> None:
    fields = quick("stretch every day until in 2 weeks")
    assert fields["rrule"].startswith("FREQ=DAILY;UNTIL=20261101")
    assert fields["title"] == "stretch"


# the whole system: an add through the commands
def test_add_stores_the_due_three_days_on(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.at("2026-10-18T10:00")
    item = app.do("add", text="lab report due in 3 days ~2h")["item"]
    assert (item["title"], item["due"], item["duration_min"]) == ("lab report", "2026-10-21T23:59", 120)


def test_the_due_pickers_server_reading_of_words_it_cant_read_itself(tmp_path: Path) -> None:
    # DuePicker (web todo/Pickers.tsx) reads "in 3 days" itself and sends what it can't, as "x due <words>", to parse
    app = new_app(tmp_path).at("2026-10-18T10:00")
    assert app.do("parse", text="x due in two weeks")["fields"]["due_local"] == "2026-11-01T23:59"
    assert app.do("parse", text="x due in twelve hours")["fields"]["due_local"] == "2026-10-18T22:00"
