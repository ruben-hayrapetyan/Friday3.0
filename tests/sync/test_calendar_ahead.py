"""Your calendars past Friday's own weeks (11 Dec, the user: "events far into the future don't show up ... events that
i have on my calendar no matter when should show up"): Friday makes its own what it reads in its twelve weeks, as
before; past them, the calendars it reads are read a year ahead and shown as they are (the phone's `ahead`), never an
item, a plan's or an Inbox question, until they come within those weeks. Friday's own events past the week go to the
phone too (`later`). The clock: Monday 19 October 2026, 9am in New York; Friday's weeks end Monday 11 January."""

import json
import re
from pathlib import Path

import pytest

from friday.commands import ahead
from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import calendar, mac_event

SINCE, YEAR = "2026-10-18T00:00:00-04:00", "2027-10-18T00:00:00-04:00"
HOME, LIBRARY = calendar("home", "Home"), calendar("library", "Library Rooms")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def post(app: App, calendars: list[dict], events: list[dict], until: str = YEAR, minutes_later: int = 0) -> None:
    """The Mac app posting a year, as it does now, then the job's next minute."""
    app.do("mac_sync", calendars=calendars, events=events, since=SINCE, until=until)
    sync(app.conn, app.now_utc + minutes_later)


def titles(app: App) -> set[str]:
    return {i["title"] for i in app.table("items")}


def shown(app: App) -> dict[str, dict]:
    return {e["title"]: e for e in app.do("phone_snapshot")["ahead"]}


def test_the_macs_year_past_fridays_weeks_is_shown_not_made_friday_s(app: App) -> None:
    soon = mac_event("s1", "home", "Dentist", "2026-11-03T10:00", "2026-11-03T11:00")
    spring = mac_event("f1", "home", "Flight to Denver", "2027-04-16T08:00", "2027-04-16T11:30", location="ITH")
    post(app, [HOME], [soon, spring])
    assert "Dentist" in titles(app) and "Flight to Denver" not in titles(app)  # Friday's: only within its weeks
    assert app.table("suggestions") == [] or all(s["status"] != "pending" for s in app.table("suggestions"))
    flight = shown(app)["Flight to Denver"]
    assert (flight["start"], flight["end"], flight["calendar"], flight["location"]) == (
        "2027-04-16T08:00", "2027-04-16T11:30", "Home", "ITH")  # fmt: skip
    assert flight["ahead"] is True and flight["id"] >= ahead.IDS
    assert flight["calendar_color"] is not None  # its calendar's own color, as Friday's events wear it
    window = json.loads(next(r["value"] for r in app.table("kv") if r["key"] == "mac_window"))
    assert window["until"] == app.now_utc + 12 * 7 * 1440  # what's dropped when gone: only within Friday's weeks


def test_an_all_day_one_ahead_runs_midnight_to_midnight(app: App) -> None:
    trip = {"id": "t1", "calendar": "home", "title": "Spring break", "start": "2027-03-13", "end": "2027-03-21",
            "all_day": True}  # fmt: skip
    post(app, [HOME], [trip])
    assert (shown(app)["Spring break"]["start"], shown(app)["Spring break"]["end"]) == (
        "2027-03-13T00:00",
        "2027-03-21T00:00",
    )


def test_only_the_calendars_friday_reads_and_one_on_two_calendars_once(app: App) -> None:
    party = lambda eid, cid: mac_event(eid, cid, "Party", "2027-04-02T20:00", "2027-04-02T23:00")  # noqa: E731
    post(app, [HOME, LIBRARY, calendar("bday", "Birthdays", type="birthday")],
         [party("p1", "home"), party("p2", "library"), mac_event("b1", "bday", "Sam's birthday", "2027-05-01T00:00",
                                                                  "2027-05-01T23:59")])  # fmt: skip
    assert [e["title"] for e in app.do("phone_snapshot")["ahead"]] == ["Party"]  # birthdays aren't read: not shown


def test_as_it_comes_within_fridays_weeks_it_becomes_friday_s(app: App) -> None:
    spring = mac_event("f1", "home", "Flight to Denver", "2027-01-20T08:00", "2027-01-20T11:30")
    post(app, [HOME], [spring])
    assert "Flight to Denver" in shown(app) and "Flight to Denver" not in titles(app)
    app.now_utc += 14 * 1440  # two weeks on: the 20th of January is within the twelve weeks
    post(app, [HOME], [spring])
    assert "Flight to Denver" in titles(app)
    assert "Flight to Denver" not in shown(app)  # once, as Friday's own


def test_a_mac_app_that_reads_only_fridays_weeks_keeps_what_was_ahead(app: App) -> None:
    post(app, [HOME], [mac_event("f1", "home", "Flight to Denver", "2027-04-16T08:00", "2027-04-16T11:30")])
    post(app, [HOME], [], until="2026-12-14T00:00:00-05:00", minutes_later=5)  # an older Mac app: twelve weeks
    assert "Flight to Denver" in shown(app)


def test_your_colors_and_hidden_calendars_as_friday_s_events_have_them(app: App) -> None:
    post(app, [HOME], [mac_event("f1", "home", "Flight to Denver", "2027-04-16T08:00", "2027-04-16T11:30")])
    app.do("settings_set", key="calendar_look", value={"colors": {"Home": "violet"}, "toolbar": ["Home"]})
    flight = shown(app)["Flight to Denver"]
    assert (flight["calendar_color"], flight["hidden_calendar"]) == ("violet", "Home")


CLASSES = "Classes@group"


def classes(*extra: dict) -> FakeGoogle:
    near = event("a1", "CS 1110 Lecture", "2026-10-20T10:00", "2026-10-20T11:15")
    return FakeGoogle({CLASSES: [near, *extra]})


def read(app: App, google: FakeGoogle, minutes_later: int = 0, trusted: bool = True) -> None:
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"] if trusted else []})
    sync(app.conn, app.now_utc + minutes_later, google=google)


def test_google_s_year_ahead_is_read_once_an_hour_and_shown(app: App) -> None:
    google = classes(event("z1", "Commencement", "2027-05-23T09:00", "2027-05-23T12:00"))
    read(app, google)
    assert "CS 1110 Lecture" in titles(app) and "Commencement" not in titles(app)
    assert shown(app)["Commencement"]["calendar"] == "Classes"
    google.calendars_by_id[CLASSES].append(event("z2", "Reunion", "2027-06-05T18:00", "2027-06-05T21:00"))
    read(app, google, minutes_later=20)
    assert "Reunion" not in shown(app)  # not this hour
    read(app, google, minutes_later=61)
    assert {"Commencement", "Reunion"} <= set(shown(app))


def test_an_untrusted_calendar_asks_about_its_weeks_only(app: App) -> None:
    """Past Friday's weeks nothing waits in the Inbox: a year of a calendar you don't trust would flood it."""
    read(app, classes(event("z1", "Commencement", "2027-05-23T09:00", "2027-05-23T12:00")), trusted=False)
    asked = [json.loads(s["input"]).get("title") for s in app.table("suggestions") if s["status"] == "pending"]
    assert "CS 1110 Lecture" in asked and "Commencement" not in asked
    assert "Commencement" in shown(app)


def test_a_year_ahead_that_cant_be_read_never_stops_the_sync(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    from friday.sync import gcal

    real = gcal.events

    def fails_ahead(service: object, calendar_id: str, time_min: str, time_max: str | None = None) -> list[dict]:
        if time_min > "2027-01-01":
            raise TimeoutError("Google didn't answer")
        return real(service, calendar_id, time_min, time_max)

    monkeypatch.setattr(gcal, "events", fails_ahead)
    read(app, classes(event("z1", "Commencement", "2027-05-23T09:00", "2027-05-23T12:00")))
    assert "CS 1110 Lecture" in titles(app) and shown(app) == {}


def test_the_phone_gets_friday_s_own_past_the_week_then_the_calendars_ahead(app: App) -> None:
    app.do("add", title="Advising", when="fixed", start="2026-11-09T14:00", end="2026-11-09T15:00", calendar="")
    post(app, [HOME], [mac_event("f1", "home", "Flight to Denver", "2027-04-16T08:00", "2027-04-16T11:30")])
    said = app.do("phone_snapshot")
    assert "Advising" not in [f["title"] for f in said["plan"]["fixed"]]  # three weeks on: past the week
    assert "Advising" in [f["title"] for f in said["later"]["fixed"]]  # Friday's own, as the week's are
    assert [e["title"] for e in said["ahead"]] == ["Flight to Denver"]
    assert all(e["start"] >= "2027-01-11" for e in said["ahead"])  # after Friday's weeks: never twice


def test_the_mac_app_reads_the_year_the_server_shows() -> None:
    swift = (Path(__file__).parents[2] / "Mac" / "Sources" / "CalendarBridge.swift").read_text()
    weeks = re.search(r"static let weeks = (\d+)", swift)
    assert weeks is not None and int(weeks.group(1)) == ahead.AHEAD_WEEKS


# Repeats past the year, as the calendar keeps them (11 Dec: "what's stopping the calendar from being shown 10 years
# ahead", then "do the proper fix"): sent once, drawn on the phone (iPhone/Sources/Repeats.swift), never time by time.

CLUB = {
    "id": "club",
    "summary": "Climbing Club",
    "start": {"dateTime": "2026-09-01T19:00:00-04:00"},
    "end": {"dateTime": "2026-09-01T21:00:00-04:00"},
    "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=TU,TH", "EXDATE;TZID=America/New_York:20271130T190000"],
}
MOVED = {
    "id": "club_1",
    "recurringEventId": "club",
    "summary": "Climbing Club (gym closed)",
    "originalStartTime": {"dateTime": "2027-12-02T19:00:00-05:00"},
    "start": {"dateTime": "2027-12-03T19:00:00-05:00"},
    "end": {"dateTime": "2027-12-03T21:00:00-05:00"},
}
CANCELLED = {
    "id": "club_2",
    "recurringEventId": "club",
    "status": "cancelled",
    "originalStartTime": {"dateTime": "2027-12-07T19:00:00-05:00"},
}
FLIGHT = {
    "id": "f2031",
    "summary": "Flight to Lisbon",
    "start": {"dateTime": "2031-06-20T18:00:00-04:00"},
    "end": {"dateTime": "2031-06-21T06:00:00-04:00"},
}
PAYDAY = {"id": "pay", "summary": "Payday", "start": {"date": "2026-09-30"}, "end": {"date": "2026-10-01"},
          "recurrence": ["RRULE:FREQ=MONTHLY;BYSETPOS=-1;BYDAY=MO,TU,WE,TH,FR"]}  # fmt: skip


def kept_by_google(monkeypatch: pytest.MonkeyPatch, *items: dict) -> None:
    from friday.sync import gcal

    monkeypatch.setattr(gcal, "series", lambda service, calendar_id, time_min: list(items))


def repeats_of(app: App) -> dict[str, dict]:
    return {r["title"]: r for r in app.do("phone_snapshot")["repeats"]}


def test_google_s_repeats_past_the_year_are_sent_once_with_whats_taken_out(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept_by_google(monkeypatch, CLUB, MOVED, CANCELLED, FLIGHT)
    read(app, classes())
    club = repeats_of(app)["Climbing Club"]
    assert (club["start"], club["minutes"], club["calendar"]) == ("2026-09-01T19:00", 120, "Classes")
    assert club["rule"] == {"freq": "WEEKLY", "interval": 1, "by_day": ["TU", "TH"], "by_month_day": [],
                            "by_month": [], "until": None, "wkst": "MO"}  # fmt: skip
    assert club["gone"] == ["2027-11-30T19:00", "2027-12-02T19:00", "2027-12-07T19:00"]  # EXDATE, moved, cancelled
    assert club["after"] == "2027-10-18T09:00"  # where the year read time by time ends
    ahead_titles = [e["title"] for e in app.do("phone_snapshot")["ahead"]]
    assert "Flight to Lisbon" in ahead_titles  # a one-off, however far
    assert "Climbing Club (gym closed)" in ahead_titles  # its moved time, where it went
    assert "Climbing Club" not in ahead_titles  # the repeat itself: once, as a rule
    assert not any(i["title"].startswith("Climbing") for i in app.table("items"))  # nothing of it Friday's


def test_a_repeat_the_phone_doesnt_draw_is_written_out_for_ten_years(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """The last weekday of each month (BYSETPOS): its times, not its rule."""
    kept_by_google(monkeypatch, PAYDAY)
    read(app, classes())
    assert "Payday" not in repeats_of(app)
    paydays = [e["start"] for e in app.do("phone_snapshot")["ahead"] if e["title"] == "Payday"]
    assert len(paydays) == 120 and paydays[0] == "2027-10-29T00:00" and paydays[-1].startswith("2037-09")  # Fridays


def test_the_macs_repeats_count_from_their_first_time(app: App) -> None:
    """The Mac app sends each repeat's rule, as Calendar keeps it, and its first time: every other Friday is counted
    from there; a counted one ends where its count does."""

    def times(series: str, title: str, first: str, rule: str, starts: list[str]) -> list[dict]:
        return [mac_event(f"{series}{n}", "home", title, at, at.replace("T18:00", "T19:00"), series=series, rule=rule,
                          series_start=f"{first}:00-04:00") for n, at in enumerate(starts)]  # fmt: skip

    fortnight = times("p", "Pottery", "2026-10-02T18:00", "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR",
                      ["2027-08-06T18:00", "2027-08-20T18:00"])  # fmt: skip
    counted = times("c", "Course", "2026-10-02T18:00", "FREQ=WEEKLY;BYDAY=FR;COUNT=60", ["2027-08-06T18:00"])
    post(app, [HOME], fortnight + counted)
    found = repeats_of(app)
    assert found["Pottery"]["start"] == "2026-10-02T18:00" and found["Pottery"]["rule"]["interval"] == 2
    assert found["Pottery"]["after"] == "2027-10-18T00:00"  # where the Mac app's year ends
    assert found["Course"]["rule"]["until"] == "2027-11-19T18:00"  # its sixtieth Friday


def test_repeats_come_from_the_calendars_friday_reads_only(app: App) -> None:
    post(app, [HOME, calendar("bday", "Birthdays", type="birthday")],
         [mac_event("b1", "bday", "Sam's birthday", "2027-05-01T09:00", "2027-05-01T10:00", series="b",
                    rule="FREQ=YEARLY")])  # fmt: skip
    assert repeats_of(app) == {}


# 23 Dec, the audit: a Google calendar and one of the Mac's of the same name were kept under that name, so the Mac's
# "Work", switched off, showed on the phone in place of Google's, which was then not read again that hour.


def test_two_calendars_of_one_name_keep_their_own_events_and_only_the_one_you_read_shows(app: App) -> None:
    google = classes(event("z1", "Commencement", "2027-05-23T09:00", "2027-05-23T12:00"))
    read(app, google)
    mac = calendar("mac-classes", "Classes")
    app.do("mac_sync", calendars=[mac], since=SINCE, until=YEAR,
           events=[mac_event("m1", "mac-classes", "Yoga retreat", "2027-05-01T09:00", "2027-05-01T10:00")])  # fmt: skip
    app.conn.execute("UPDATE sources SET enabled = 0 WHERE kind = 'mac'")
    assert set(shown(app)) == {"Commencement"}
    google.calendars_by_id[CLASSES].append(event("z2", "Reunion", "2027-06-05T18:00", "2027-06-05T21:00"))
    app.do("mac_sync", calendars=[mac], events=[], since=SINCE, until=YEAR)  # read a minute ago: Google's still due
    read(app, google, minutes_later=61)
    assert set(shown(app)) == {"Commencement", "Reunion"}


def test_what_an_earlier_friday_kept_by_name_alone_is_read_again(app: App) -> None:
    old = {"Classes": {"at": "2026-10-19T12:59Z", "events": [], "repeats": []}}
    app.conn.execute("INSERT INTO kv (user_id, key, value) VALUES (1, 'calendar_ahead', ?)", [json.dumps(old)])
    read(app, classes(event("z1", "Commencement", "2027-05-23T09:00", "2027-05-23T12:00")))
    assert set(shown(app)) == {"Commencement"}


# 23 Dec, the audit: "Mondays 9am" in Tokyo is Sundays 8pm in New York; its rule's Monday was drawn at the New York
# hour, a day late, and stayed at one hour while New York's clocks changed. A repeat its own zone puts elsewhere than
# yours would is written out by its own clock.


def far(app: App, title: str) -> list[str]:
    return [e["start"] for e in app.do("phone_snapshot")["ahead"] if e["title"] == title]


def in_zone(title: str, zone: str, first: str, rule: str, minutes: str) -> dict:
    return {"id": title, "summary": title, "start": {"dateTime": f"{first}{minutes}", "timeZone": zone},
            "end": {"dateTime": f"{first[:11]}{int(first[11:13]) + 1:02d}{first[13:]}{minutes}", "timeZone": zone},
            "recurrence": [f"RRULE:{rule}"]}  # fmt: skip


def test_a_repeat_kept_in_another_zone_is_on_its_own_days(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    kept_by_google(
        monkeypatch, in_zone("Standup", "Asia/Tokyo", "2026-10-19T09:00:00", "FREQ=WEEKLY;BYDAY=MO", "+09:00")
    )
    read(app, classes())
    assert "Standup" not in repeats_of(app)
    times = far(app, "Standup")
    assert times[:4] == ["2027-10-24T20:00", "2027-10-31T20:00", "2027-11-07T19:00", "2027-11-14T19:00"]  # Sundays


def test_one_taken_out_of_such_a_repeat_stays_out(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    standup = in_zone("Standup", "Asia/Tokyo", "2026-10-19T09:00:00", "FREQ=WEEKLY;BYDAY=MO", "+09:00")
    standup["recurrence"].append("EXDATE;TZID=Asia/Tokyo:20271101T090000")
    kept_by_google(monkeypatch, standup)
    read(app, classes())
    assert far(app, "Standup")[:2] == ["2027-10-24T20:00", "2027-11-07T19:00"]


@pytest.mark.parametrize(("zone", "offset"), [("America/New_York", "-04:00"), ("America/Toronto", "-04:00")])
def test_a_repeat_whose_zone_keeps_your_clock_is_still_sent_once(
    app: App, monkeypatch: pytest.MonkeyPatch, zone: str, offset: str
) -> None:
    kept_by_google(monkeypatch, in_zone("Seminar", zone, "2026-10-20T19:00:00", "FREQ=WEEKLY;BYDAY=TU", offset))
    read(app, classes())
    assert repeats_of(app)["Seminar"]["rule"]["by_day"] == ["TU"] and far(app, "Seminar") == []


# 24 Dec, the audit: away in Chicago, an hour behind all year, each of your New York repeats went to the phone as ten
# years of events


@pytest.mark.parametrize(("first", "rule", "start", "days", "month_days"), [
    ("2026-10-20T19:00:00", "FREQ=WEEKLY;BYDAY=TU,TH", "2026-10-20T18:00", ["TU", "TH"], []),
    ("2026-10-20T00:30:00", "FREQ=WEEKLY;BYDAY=TU,TH", "2026-10-19T23:30", ["MO", "WE"], []),  # the day before there
    ("2026-10-20T00:30:00", "FREQ=WEEKLY", "2026-10-19T23:30", [], []),
    ("2026-10-15T00:30:00", "FREQ=MONTHLY;BYMONTHDAY=15", "2026-10-14T23:30", [], [14]),
])  # fmt: skip
def test_away_where_the_clock_is_always_as_far_off_a_repeat_is_still_sent_once(
    app: App, monkeypatch: pytest.MonkeyPatch, first: str, rule: str, start: str, days: list[str], month_days: list[int]
) -> None:
    app.do("settings_set", key="time", value=app.do("settings")["time"] | {"timezone": "America/Chicago"})
    kept_by_google(monkeypatch, in_zone("Seminar", "America/New_York", first, rule, "-04:00"))
    read(app, classes())
    seminar = repeats_of(app)["Seminar"]
    assert (seminar["start"], seminar["rule"]["by_day"], seminar["rule"]["by_month_day"]) == (start, days, month_days)
    assert far(app, "Seminar") == []


def test_one_whose_days_cant_be_said_there_is_still_written_out(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """The second Tuesday in New York is the Monday before it in Chicago, the first Monday or the second."""
    app.do("settings_set", key="time", value=app.do("settings")["time"] | {"timezone": "America/Chicago"})
    board = in_zone("Board", "America/New_York", "2026-11-10T00:30:00", "FREQ=MONTHLY;BYDAY=2TU", "-05:00")
    kept_by_google(monkeypatch, board)
    read(app, classes())
    assert "Board" not in repeats_of(app)
    assert far(app, "Board")[:3] == ["2027-11-08T23:30", "2027-12-13T23:30", "2028-01-10T23:30"]


def test_your_home_class_seen_from_vienna_is_on_the_day_it_is_there(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    app.do("settings_set", key="time", value=app.do("settings")["time"] | {"timezone": "Europe/Vienna"})
    club = in_zone("Late class", "America/New_York", "2026-10-20T20:00:00", "FREQ=WEEKLY;BYDAY=TU", "-04:00")
    kept_by_google(monkeypatch, club)
    read(app, classes())
    assert far(app, "Late class")[:2] == ["2027-10-20T02:00", "2027-10-27T02:00"]  # Wednesdays, 2am there


# 24 Dec: the Mac's said nothing of their own zone, so the same meeting read from Calendar was still drawn a day late


@pytest.mark.parametrize("first", [{"series_start": "2026-10-18T20:00:00-04:00"}, {}])
def test_the_macs_repeat_kept_in_another_zone_is_on_its_own_days(app: App, first: dict) -> None:
    standup = mac_event("s1", "home", "Standup", "2026-10-18T20:00", "2026-10-18T21:00", series="s", zone="Asia/Tokyo",
                        rule="FREQ=WEEKLY;BYDAY=MO", **first)  # fmt: skip
    post(app, [HOME], [standup])
    assert "Standup" not in repeats_of(app)
    assert far(app, "Standup")[:4] == ["2027-10-24T20:00", "2027-10-31T20:00", "2027-11-07T19:00", "2027-11-14T19:00"]


@pytest.mark.parametrize("zone", ["America/New_York", "America/Toronto", None, "Nowhere/AtAll"])
def test_the_macs_repeat_by_your_own_clock_is_still_sent_once(app: App, zone: str | None) -> None:
    club = mac_event("c1", "home", "Club", "2026-10-20T19:00", "2026-10-20T20:00", series="c", zone=zone,
                     rule="FREQ=WEEKLY;BYDAY=TU", series_start="2026-10-20T19:00:00-04:00")  # fmt: skip
    post(app, [HOME], [club])
    assert repeats_of(app)["Club"]["rule"]["by_day"] == ["TU"] and far(app, "Club") == []
