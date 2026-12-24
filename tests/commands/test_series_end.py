"""A repeating event's stop date (4 Dec, the user: "add functionality for making an repeat have a stop date"; "not for
repeated tasks rather repeated events"; their choices: the editor's Ends row with "Make this the last one" on its card
and "until …" in Settings → Repeating, saved to the calendar too, and gone from the list once ended). series_end: on a
day, after so many times, at one of its times, or never. Black box through the commands; glass box on the rule
helpers and the sync's answer for a calendar repeat's later times."""

from datetime import date, datetime
from pathlib import Path

import pytest

from friday.commands.suggesting import said_of_series
from friday.core.items import FieldError
from friday.core.recurrence import last_day, with_end
from friday.planner.store import EventLink
from tests.commands.helpers import App, new_app

TITLE = "CS 2112 Lecture"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


def lecture(app: App, calendar: bool = False) -> int:
    """Tuesdays and Thursdays 10:10-11:25am from tomorrow; `calendar`: a calendar's own repeat, as a read leaves it."""
    made = app.do("series_add", title=TITLE, every="tue,thu", when="fixed", start="2026-10-20T10:10",
                  end="2026-10-20T11:25", start_date="2026-10-20")  # fmt: skip
    if calendar:
        app.conn.execute("UPDATE series SET external_id = 'gcal:cs2112' WHERE id = ?", [made["id"]])
    return made["id"]


def days(app: App, status: str = "todo") -> list[str]:
    return sorted(i["occurrence_date"] for i in app.table("items") if i["title"] == TITLE and i["status"] == status)


def series_row(app: App, series: int) -> dict:
    return next(s for s in app.table("series") if s["id"] == series)


def listed(app: App, series: int) -> dict | None:
    return next((r for r in app.do("series_list") if r["id"] == series), None)


# --- black box: Friday's own repeating event ------------------------------------------------------------------------


def test_ends_on_a_day_its_times_that_day_kept(app: App) -> None:
    series = lecture(app)
    assert len(days(app)) > 6
    out = app.do("series_end", id=series, last="2026-10-29")
    assert days(app) == ["2026-10-20", "2026-10-22", "2026-10-27", "2026-10-29"]
    assert "until Oct 29" in out["description"]
    app.do("materialize")  # the nightly job makes none after it
    assert days(app)[-1] == "2026-10-29"


def test_ends_after_so_many_times(app: App) -> None:
    series = lecture(app)
    app.do("series_end", id=series, times=3)
    assert days(app) == ["2026-10-20", "2026-10-22", "2026-10-27"]
    assert (listed(app, series)["ends"], listed(app, series)["left"]) == ("2026-10-27", 3)


def test_make_this_the_last_one(app: App) -> None:
    series = lecture(app)
    third = next(i for i in app.table("items") if i["title"] == TITLE and i["occurrence_date"] == "2026-10-27")
    app.do("series_end", id=series, last_id=third["id"])
    assert days(app) == ["2026-10-20", "2026-10-22", "2026-10-27"]


def test_never_brings_the_times_back(app: App) -> None:
    series = lecture(app)
    before = days(app)
    app.do("series_end", id=series, last="2026-10-22")
    assert days(app) == ["2026-10-20", "2026-10-22"]
    out = app.do("series_end", id=series)
    assert days(app) == before and "until" not in out["description"]
    assert listed(app, series)["ends"] is None


def test_a_later_day_brings_back_the_times_up_to_it(app: App) -> None:
    series = lecture(app)
    app.do("series_end", id=series, last="2026-10-22")
    app.do("series_end", id=series, last="2026-11-05")
    assert days(app) == ["2026-10-20", "2026-10-22", "2026-10-27", "2026-10-29", "2026-11-03", "2026-11-05"]


def test_what_you_did_stays(app: App) -> None:
    series = lecture(app)
    first = next(i for i in app.table("items") if i["title"] == TITLE and i["occurrence_date"] == "2026-10-20")
    app.at("2026-10-20T12:00").do("done", id=first["id"])
    app.do("series_end", id=series, last="2026-10-20")
    assert days(app, "done") == ["2026-10-20"] and days(app) == []


def test_not_before_it_starts(app: App) -> None:
    series = lecture(app)
    with pytest.raises(FieldError, match="starts Oct 20"):
        app.do("series_end", id=series, last="2026-10-15")
    other = lecture(app)
    stranger = next(i for i in app.table("items") if i["series_id"] == other)
    with pytest.raises(FieldError, match="isn't one of this repeat's times"):
        app.do("series_end", id=series, last_id=stranger["id"])


# 24 Dec, the audit: "Before your next break" offered a break already over, and the end it sent, ten days ago, took
# every time still to come.


@pytest.mark.parametrize("calendar", [False, True])
@pytest.mark.parametrize("end", [{"last": "2026-10-30"}, {"times": 2}])
def test_an_end_that_is_over_never_takes_the_times_to_come(app: App, calendar: bool, end: dict) -> None:
    series = lecture(app, calendar=calendar)
    app.at("2026-11-02T09:00")
    before, row = days(app), series_row(app, series)
    with pytest.raises(FieldError, match="CS 2112 Lecture has times still to come") as said:
        app.do("series_end", id=series, **end)
    assert "Nov 2" in str(said.value) and "Make this the last one" in str(said.value)  # and how to end it
    assert (days(app), series_row(app, series)) == (before, row)


def test_today_is_the_earliest_day_it_can_end_by_hand(app: App) -> None:
    series = lecture(app)
    app.at("2026-11-02T09:00").do("series_end", id=series, last="2026-11-02")
    assert days(app)[-1] == "2026-10-29"  # nothing on the day itself: none are left


def test_one_of_its_past_times_can_be_made_the_last(app: App) -> None:
    """Said of one time ("Make this the last one"), it's plainly what was asked."""
    series = lecture(app)
    third = next(i for i in app.table("items") if i["title"] == TITLE and i["occurrence_date"] == "2026-10-27")
    app.at("2026-11-02T09:00").do("series_end", id=series, last_id=third["id"])
    assert days(app) == ["2026-10-20", "2026-10-22", "2026-10-27"]


def test_a_repeat_with_none_to_come_can_be_given_an_earlier_end(app: App) -> None:
    series = lecture(app)
    app.do("series_end", id=series, last="2026-10-29")
    app.at("2026-11-02T09:00").do("series_end", id=series, last="2026-10-27")
    assert days(app)[-1] == "2026-10-27"


def test_once_ended_it_leaves_settings_repeating(app: App) -> None:
    series = lecture(app)
    app.do("series_end", id=series, last="2026-10-22")
    assert listed(app, series)["ends"] == "2026-10-22"  # still to come: listed, saying until when
    app.at("2026-10-23T09:00")
    assert listed(app, series) is None  # its last time is past


def test_its_times_on_your_calendar_go_from_there_and_come_back(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """Friday's own repeating event saved to a calendar: each time is an event there, deleted with it and saved again
    when a later date brings it back."""
    series = lecture(app)
    import friday.commands.series as series_module

    ids = [i["id"] for i in app.table("items") if i["title"] == TITLE]
    links = {i: EventLink(1, "Google", "cal", f"e{i}", "gcal") for i in ids}
    monkeypatch.setattr(series_module, "event_links", lambda conn, user_id=1: links)
    app.do("series_end", id=series, last="2026-10-22")
    gone = [i["id"] for i in app.table("items") if i["title"] == TITLE and i["status"] == "dropped"]
    assert gone and days(app) == ["2026-10-20", "2026-10-22"]
    assert json_ids(series_row(app, series)["ended_items"]) == sorted(gone)
    app.do("series_end", id=series)
    assert set(gone) <= {i["id"] for i in app.table("items") if i["title"] == TITLE and i["status"] == "todo"}
    assert json_ids(series_row(app, series)["ended_items"]) == []


def json_ids(text: str) -> list[int]:
    import json

    return sorted(json.loads(text))


# --- black box: a calendar's own repeat -----------------------------------------------------------------------------


def test_a_calendars_repeat_ends_in_friday_and_its_rule_stays(app: App) -> None:
    series = lecture(app, calendar=True)
    rule = series_row(app, series)["rrule"]
    app.do("series_end", id=series, last="2026-10-27")
    assert days(app) == ["2026-10-20", "2026-10-22", "2026-10-27"]
    row = series_row(app, series)
    assert (row["rrule"], row["ends_on"]) == (rule, "2026-10-27")
    assert listed(app, series)["ends"] == "2026-10-27"
    app.do("series_end", id=series)
    assert series_row(app, series)["ends_on"] is None


def test_the_calendars_later_times_are_turned_down(app: App) -> None:
    series = lecture(app, calendar=True)
    assert said_of_series(app.conn, "repeat:cs2112", "2026-11-10T10:10") == "accepted"
    app.do("series_end", id=series, last="2026-10-27")
    assert said_of_series(app.conn, "repeat:cs2112", "2026-10-27T10:10") == "accepted"  # its last day still comes in
    assert said_of_series(app.conn, "repeat:cs2112", "2026-10-29T10:10") == "rejected"
    assert said_of_series(app.conn, "repeat:cs2112") == "accepted"  # with no time said, as before


# --- glass box ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rule", "last", "times", "out"),
    [
        ("FREQ=WEEKLY;BYDAY=TU,TH", date(2026, 12, 10), None, "FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261210T235959"),
        ("FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4", date(2026, 12, 10), None, "FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261210T235959"),
        ("FREQ=DAILY;UNTIL=20261101T235959", None, 5, "FREQ=DAILY;COUNT=5"),
        ("FREQ=DAILY;UNTIL=20261101T235959", None, None, "FREQ=DAILY"),
    ],
)
def test_with_end(rule: str, last: date | None, times: int | None, out: str) -> None:
    assert with_end(rule, last, times) == out


def test_last_day() -> None:
    tue = datetime(2026, 10, 20, 10, 10)
    assert last_day("FREQ=WEEKLY;BYDAY=TU,TH;COUNT=3", tue) == date(2026, 10, 27)
    assert last_day("FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261210T235959", tue) == date(2026, 12, 10)
    assert last_day("FREQ=WEEKLY;BYDAY=TU,TH", tue) is None
