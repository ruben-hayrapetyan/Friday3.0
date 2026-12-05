"""A calendar's own repeating event ended in Friday is ended on its calendar too (4 Dec, the user: "update the stop
date for calendar into google and mac calendars"): where Friday saves changes to that calendar, `series_end` queues an
end_repeat write on one of its times, which the Mac app makes (only the rule's end changes) and Friday sends to Google
(on the repeat its times come from, its other lines kept); elsewhere it ends in Friday only, as before. Black box
through the commands and what the Mac app and Google are sent; Google's side inside. Monday 19 Oct 2026."""

import json
from pathlib import Path

import pytest

from friday.commands.eventwrites import write_events
from friday.sim.fakes import FakeGoogle, event
from friday.sync import gcal
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import HOME, WRITABLE, mac_event, post

TEN_AM = 1_792_504_800  # Tuesday 20 Oct 2026, 10am New York, in Unix seconds


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def weekly_gym(app: App, calendar: dict) -> int:
    """Gym on Tuesdays at 10am on the Mac's Home calendar, five weeks of it read."""
    times = [
        mac_event(
            f"GYM@{TEN_AM + n * 7 * 86400}", "home", "Gym", f"2026-{day}T10:00", f"2026-{day}T11:00", series="GYM"
        )  # fmt: skip
        for n, day in enumerate(("10-20", "10-27", "11-03", "11-10", "11-17"))
    ]
    post(app, [calendar], times)
    series = {i["series_id"] for i in app.table("items") if i["title"] == "Gym"}
    assert len(series) == 1 and None not in series, series
    return series.pop()


def end_jobs(app: App) -> list[dict]:
    return [j for j in app.do("mac_writes") if j["op"] == "end_repeat"]


# --- the Mac's calendars --------------------------------------------------------------------------------------------


def test_on_a_mac_calendar_friday_saves_to_the_mac_app_ends_it_there(app: App) -> None:
    series = weekly_gym(app, WRITABLE)
    app.do("series_end", id=series, last="2026-11-03")
    (job,) = end_jobs(app)
    assert job["rule"] == "UNTIL=20261103" and job["calendar"] == "home" and job["event"].startswith("GYM@")
    out = app.do("mac_written", id=job["id"], ok=True)
    assert out["message"] == "Its end is in your calendar" and end_jobs(app) == []


def test_never_takes_the_end_away_there_too(app: App) -> None:
    series = weekly_gym(app, WRITABLE)
    app.do("series_end", id=series, last="2026-11-03")
    app.do("series_end", id=series)
    (job,) = end_jobs(app)  # the one not sent yet is replaced, not sent twice
    assert job["rule"] == ""


def test_make_this_the_last_one_ends_it_on_that_day(app: App) -> None:
    series = weekly_gym(app, WRITABLE)
    third = next(i for i in app.table("items") if i["title"] == "Gym" and i["occurrence_date"] == "2026-11-03")
    app.do("series_end", id=series, last_id=third["id"])
    (job,) = end_jobs(app)
    assert job["rule"] == "UNTIL=20261103"


def test_after_so_many_times_is_sent_as_its_day(app: App) -> None:
    series = weekly_gym(app, WRITABLE)
    app.do("series_end", id=series, times=2)  # the calendar's repeat may have begun before Friday saw it: a day
    (job,) = end_jobs(app)
    assert job["rule"] == "UNTIL=20261027"


def test_a_calendar_friday_doesnt_save_to_keeps_its_repeat(app: App) -> None:
    series = weekly_gym(app, HOME)  # not writable
    app.do("series_end", id=series, last="2026-11-03")
    assert end_jobs(app) == [] and not [w for w in app.table("event_writes") if w["op"] == "end_repeat"]
    assert next(s for s in app.table("series") if s["id"] == series)["ends_on"] == "2026-11-03"  # in Friday only


def test_friday_s_own_repeats_still_end_by_their_times(app: App) -> None:
    made = app.do("series_add", title="Choir", every="wed", when="fixed", start="2026-10-21T19:00",
                  end="2026-10-21T20:00", start_date="2026-10-21")  # fmt: skip
    app.do("series_end", id=made["id"], last="2026-11-04")
    assert not [w for w in app.table("event_writes") if w["op"] == "end_repeat"]


# --- Google ---------------------------------------------------------------------------------------------------------


def lectures() -> FakeGoogle:
    times = [
        event(
            f"chem_{n}", "CHEM 2090, Lecture", f"2026-10-{day}T12:20", f"2026-10-{day}T13:10", recurringEventId="chem"
        )  # fmt: skip
        for n, day in enumerate((20, 22, 27, 29), start=1)
    ]
    return FakeGoogle({"School@group": times}, rules={"chem": "FREQ=WEEKLY;BYDAY=TU,TH"})


class TestGoogleInside:
    def test_ends_the_repeat_its_times_come_from_after_that_day(self) -> None:
        google = lectures()
        assert gcal.end_repeat(google, "School@group", "chem_2", "UNTIL=20261022", "America/New_York")
        # the day's last second in New York, in UTC as Google asks: Oct 22 23:59:59 EDT
        assert google.rules["chem"] == "FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261023T035959Z"
        left = [e["id"] for e in google.calendars_by_id["School@group"]]
        assert left == ["chem_1", "chem_2"]

    def test_never_takes_its_end_away_and_keeps_its_other_lines(self) -> None:
        google = lectures()
        google.rules["chem"] = "FREQ=WEEKLY;BYDAY=TU,TH;COUNT=8"
        gcal.end_repeat(google, "School@group", "chem_1", "", "America/New_York")
        assert google.patches[-1] == {"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=TU,TH"]}

    def test_an_event_that_doesnt_repeat_is_left_alone(self) -> None:
        google = FakeGoogle({"School@group": [event("once", "Talk", "2026-10-20T12:00", "2026-10-20T13:00")]})
        assert gcal.end_repeat(google, "School@group", "once", "UNTIL=20261022", "America/New_York") is False
        assert google.patches == []


def test_the_write_goes_to_google_for_a_google_calendars_repeat(app: App) -> None:
    google = lectures()
    app.conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (1, 'google_calendars', ?)",
        [json.dumps([{"id": "School@group", "name": "School", "writable": True}])],
    )
    app.do("settings_set", key="gcal", value={"read": ["School"], "trusted": ["School"]})
    from friday.commands.fetching import sync

    sync(app.conn, app.now_utc, google=google)  # a trusted calendar's repeat comes in as one, without asking
    series = next(s["id"] for s in app.table("series") if s["external_id"] == "gcal:chem")
    app.do("series_end", id=series, last="2026-10-22")
    assert [w["rule"] for w in app.table("event_writes") if w["op"] == "end_repeat"] == ["UNTIL=20261022"]
    write_events(app.conn, app.now_utc, google=google)
    assert google.rules["chem"].endswith("UNTIL=20261023T035959Z")
    assert all(w["done_utc"] for w in app.table("event_writes") if w["op"] == "end_repeat")
