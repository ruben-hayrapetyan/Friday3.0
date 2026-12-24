"""An event that left a calendar read only because its time passed out of the window read is not gone: what it made
stays, even when you moved it later in Friday (the user, 5 Dec: "i used to have math and chem and i just had to re-add
them": "Math 1920 HW13 due" on Thu 11pm in their Mac calendar matched their to-do, whose due they moved to Sunday; on
Saturday the Mac's window (from yesterday) no longer held Thursday's event, and the sync dropped the to-do as if the
event had been deleted. The same dropped HW11 and a Psych draft in November, and a room booking moved in October).
One deleted while still inside the window is gone, as before, and a feed read whole has no window."""

import json
from pathlib import Path

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.commands.lastread import input_moment
from friday.commands.suggesting import gone
from friday.core.time import parse_local, to_utc
from friday.planner.store import load_settings
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import TZ, App, new_app
from tests.sync.test_mac_calendars import HOME, mac_event

FAR = "2026-12-14T00:00:00-05:00"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-10-19T09:00")


def post(app: App, events: list[dict], since: str, until: str = FAR) -> None:
    """The Mac app posting what it holds from `since`, then the sync job."""
    app.do("mac_sync", calendars=[HOME], events=events, since=since, until=until)
    sync(app.conn, app.now_utc)


def todos(app: App) -> dict[str, dict]:
    return {i["title"]: i for i in app.table("items") if i["status"] == "todo"}


def dropped_by_sync(app: App) -> list[str]:
    return [
        json.loads(s["input"])["title"]
        for s in app.table("suggestions")
        if s["command"] == "drop" and s["status"] == "accepted"
    ]


DENTIST = mac_event("e1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
HW_DUE = mac_event("hw", "home", "Math 1920 HW13 due", "2026-10-22T23:00", "2026-10-22T23:59")


class TestTheMacsWindow:
    def test_an_event_moved_later_here_stays_when_its_calendar_time_passes(self, app: App) -> None:
        post(app, [DENTIST], "2026-10-18T09:00:00-04:00")
        app.do("edit", id=todos(app)["Dentist"]["id"], start="2026-10-26T10:00", end="2026-10-26T11:00")
        app.at("2026-10-22T09:00")  # the Mac now reads from yesterday: Tuesday's event is out of its window
        post(app, [], "2026-10-21T09:00:00-04:00")
        assert todos(app)["Dentist"]["start_utc"] == "2026-10-26T14:00Z"
        assert dropped_by_sync(app) == []

    def test_a_to_do_due_moved_later_stays_when_the_due_event_passes(self, app: App) -> None:
        """The user's case: the calendar's "due" event made the to-do; its due was moved two days on."""
        post(app, [HW_DUE], "2026-10-18T09:00:00-04:00")
        (waiting,) = [s for s in app.do("inbox")["suggestions"] if "HW13" in s["input"]["title"]]
        app.do("suggestion_accept", id=waiting["id"])
        (hw,) = [i for t, i in todos(app).items() if "HW13" in t]
        app.do("edit", id=hw["id"], due="2026-10-25T23:59")
        for day, since in (("2026-10-23", "2026-10-22"), ("2026-10-24", "2026-10-23"), ("2026-10-25", "2026-10-24")):
            app.at(f"{day}T09:00")  # each day the Mac reads from yesterday, holding the event while it's in that
            post(app, [HW_DUE] if since <= "2026-10-22" else [], f"{since}T09:00:00-04:00")
            assert [i["id"] for t, i in todos(app).items() if "HW13" in t] == [hw["id"]], day
        assert dropped_by_sync(app) == []

    def test_an_all_day_event_moved_later_stays_when_its_day_passes(self, app: App) -> None:
        app.do("settings_set", key="gcal", value={"include_all_day": True})
        trip = {"id": "t", "calendar": "home", "title": "Field trip", "start": "2026-10-20", "end": "2026-10-21",
                "all_day": True}  # fmt: skip
        post(app, [trip], "2026-10-18T09:00:00-04:00")
        trip_item = todos(app)["Field trip"]
        app.do("edit", id=trip_item["id"], start="2026-10-27T00:00", end="2026-10-28T00:00")
        app.at("2026-10-22T09:00")
        post(app, [], "2026-10-21T09:00:00-04:00")
        assert "Field trip" in todos(app)

    def test_one_deleted_inside_the_window_still_goes_even_when_moved_later_here(self, app: App) -> None:
        post(app, [DENTIST], "2026-10-18T09:00:00-04:00")
        app.do("edit", id=todos(app)["Dentist"]["id"], start="2026-10-26T10:00", end="2026-10-26T11:00")
        post(app, [], "2026-10-18T09:00:00-04:00")  # the window still holds Tuesday: it was deleted
        assert "Dentist" not in todos(app)
        assert dropped_by_sync(app) == ["Dentist"]

    def test_one_ending_as_the_window_starts_is_out_of_it(self, app: App) -> None:
        post(app, [DENTIST], "2026-10-18T09:00:00-04:00")
        app.do("edit", id=todos(app)["Dentist"]["id"], start="2026-10-26T10:00", end="2026-10-26T11:00")
        app.at("2026-10-21T09:00")
        post(app, [], "2026-10-20T11:00:00-04:00")  # Google's timeMin and EventKit leave out what ends then
        assert "Dentist" in todos(app)

    def test_it_comes_back_into_the_window_and_is_read_as_before(self, app: App) -> None:
        post(app, [DENTIST], "2026-10-18T09:00:00-04:00")
        app.at("2026-10-22T09:00")
        post(app, [], "2026-10-21T09:00:00-04:00")
        post(app, [DENTIST], "2026-10-18T09:00:00-04:00")
        assert len([t for t in todos(app) if t == "Dentist"]) == 1
        assert len(app.table("raw_inputs")) == 1


class TestGooglesWindow:
    """Google is read from a day before now: the same, through `read_google`."""

    def read(self, app: App, google: FakeGoogle) -> None:
        app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
        sync(app.conn, app.now_utc, google=google)

    def test_an_event_moved_later_here_stays_when_google_no_longer_reads_its_day(self, app: App) -> None:
        google = FakeGoogle({"Classes@group": [event("r", "Library room", "2026-10-20T10:00", "2026-10-20T11:00")]})
        self.read(app, google)
        app.do("edit", id=todos(app)["Library room"]["id"], start="2026-10-26T10:00", end="2026-10-26T11:00")
        app.at("2026-10-22T09:00")  # read from Wednesday 9am: Tuesday's event isn't listed
        self.read(app, google)
        assert "Library room" in todos(app)
        assert dropped_by_sync(app) == []

    def test_one_cancelled_in_google_while_ahead_still_goes(self, app: App) -> None:
        google = FakeGoogle({"Classes@group": [event("r", "Library room", "2026-10-20T10:00", "2026-10-20T11:00")]})
        self.read(app, google)
        app.do("edit", id=todos(app)["Library room"]["id"], start="2026-10-26T10:00", end="2026-10-26T11:00")
        google.calendars_by_id["Classes@group"].clear()
        app.at("2026-10-19T10:00")
        self.read(app, google)
        assert "Library room" not in todos(app)


class TestGoneItself:
    """`gone` on its own: the window's start decides, and only for an input that says when it ends."""

    def setup(self, app: App, content: str) -> tuple[dict, dict]:
        app.do("add", title="Seminar", start="2026-10-27T10:00", end="2026-10-27T11:00")
        item = todos(app)["Seminar"]
        app.conn.execute("INSERT INTO sources (user_id, kind, name, config, trusted) VALUES (1, 'mac', 'S', '{}', 1)")
        source = dict(app.conn.execute("SELECT * FROM sources WHERE name = 'S'").fetchone())
        raw = app.conn.execute(
            "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, title, content, "
            "status) VALUES (1, ?, 'x', '2026-10-19T13:00Z', 'h', 'Seminar', ?, 'extracted')",
            [source["id"], content],
        ).lastrowid
        app.conn.execute(
            "INSERT INTO suggestions (user_id, raw_input_id, command, input, quotes, confidence, status, created_utc, "
            "item_id) VALUES (1, ?, 'add', '{}', '{}', 1, 'accepted', '2026-10-19T13:00Z', ?)",
            [raw, item["id"]],
        )
        return source, item

    def run(self, app: App, source: dict, since: str | None) -> int:
        settings = load_settings(app.conn, 1)
        start = None if since is None else to_utc(parse_local(since), TZ)
        until = to_utc(parse_local("2026-12-01T00:00"), TZ)
        return gone(app.conn, source, set(), settings, app.now_utc, 1, until, start)

    TUESDAY = json.dumps({"summary": "Seminar", "start": {"dateTime": "2026-10-20T10:00:00-04:00"},
                          "end": {"dateTime": "2026-10-20T11:00:00-04:00"}})  # fmt: skip

    def test_ended_before_the_window_is_left_as_it_is(self, app: App) -> None:
        source, _ = self.setup(app, self.TUESDAY)
        assert self.run(app, source, "2026-10-21T09:00") == 0
        assert "Seminar" in todos(app)
        assert [r["status"] for r in app.table("raw_inputs")] == ["extracted"]

    def test_inside_the_window_it_is_gone(self, app: App) -> None:
        source, _ = self.setup(app, self.TUESDAY)
        assert self.run(app, source, "2026-10-20T09:00") == 1
        assert "Seminar" not in todos(app)

    @pytest.mark.parametrize("content", ["BEGIN:VEVENT\nSUMMARY:Seminar\nEND:VEVENT", "{}", '{"end": null}', "[]"])
    def test_an_input_that_doesnt_say_when_it_ends_is_gone_as_before(self, app: App, content: str) -> None:
        source, _ = self.setup(app, content)
        assert self.run(app, source, "2026-10-21T09:00") == 1

    def test_a_feed_read_whole_has_no_window(self, app: App) -> None:
        source, _ = self.setup(app, self.TUESDAY)
        assert self.run(app, source, None) == 1


class TestInputEnd:
    def test_a_timed_event_ends_at_its_end_in_utc(self) -> None:
        end = {"end": {"dateTime": "2026-10-22T23:59:00-04:00"}}
        assert input_moment(json.dumps(end), "end", TZ) == to_utc(parse_local("2026-10-22T23:59"), TZ)

    def test_an_all_day_one_ends_at_midnight_where_you_are(self) -> None:
        assert input_moment(json.dumps({"end": {"date": "2026-10-21"}}), "end", TZ) == to_utc(
            parse_local("2026-10-21T00:00"), TZ
        )

    @pytest.mark.parametrize("content", ["not json", "{}", "[]", '{"end": "soon"}', '{"end": {"dateTime": "x"}}'])
    def test_otherwise_none(self, content: str) -> None:
        assert input_moment(content, "end", TZ) is None


# Past the weeks a calendar is read (24 Dec, the audit)


def made_far_ahead(app: App, trusted: bool, start: str = "2027-02-10T14:00") -> FakeGoogle:
    """An event made here for a calendar that's read 12 weeks ahead, and read again since."""
    calendar = {"read": ["Work"], "trusted": ["Work"] if trusted else []}
    google = FakeGoogle({"Work@group": []})
    app.do("settings_set", key="gcal", value=calendar)
    sync(app.conn, app.now_utc, google=google)
    app.do("settings_set", key="gcal", value=calendar | {"new_events_to": "Work@group"})
    app.do("add", title="Conference", when="fixed", start=start, end=start[:11] + "18:00")
    write_events(app.conn, app.now_utc, google=google)
    sync(app.conn, app.now_utc + 60, google=google)
    assert len(google.calendars_by_id["Work@group"]) == 1 and set(todos(app)) == {"Conference"}
    return google


@pytest.mark.parametrize("trusted", [True, False])
def test_made_here_far_ahead_and_deleted_there_it_goes_once_its_week_is_read(app: App, trusted: bool) -> None:
    google = made_far_ahead(app, trusted)
    google.calendars_by_id["Work@group"].clear()
    app.at("2026-10-20T09:00")
    sync(app.conn, app.now_utc, google=google)
    assert set(todos(app)) == {"Conference"}  # its week isn't read yet: nothing says it's gone
    app.at("2026-12-15T09:00")
    sync(app.conn, app.now_utc, google=google)
    asked = [s["command"] for s in app.do("inbox")["suggestions"]]
    assert (set(todos(app)), asked) == ((set(), []) if trusted else ({"Conference"}, ["drop"]))


def test_still_there_it_stays_and_a_change_reaches_it(app: App) -> None:
    google = made_far_ahead(app, trusted=True)
    app.do("edit", id=todos(app)["Conference"]["id"], title="Conference (Boston)")
    write_events(app.conn, app.now_utc, google=google)
    app.at("2026-12-15T09:00")
    sync(app.conn, app.now_utc, google=google)
    assert set(todos(app)) == {"Conference (Boston)"} and app.do("inbox")["suggestions"] == []
    assert [e["summary"] for e in google.calendars_by_id["Work@group"]] == ["Conference (Boston)"]


def test_on_the_mac_far_ahead_too(app: App) -> None:
    """The Mac app reads a year; Friday makes its own weeks' events its own."""
    writable = HOME | {"writable": True}
    app.do("mac_sync", calendars=[writable], events=[], since="2026-10-18T00:00:00-04:00", until=FAR)
    sync(app.conn, app.now_utc)
    app.do("settings_set", key="gcal", value={"new_events_to": "home"})
    app.do("add", title="Conference", when="fixed", start="2027-02-10T14:00", end="2027-02-10T18:00")
    (job,) = app.do("mac_writes")
    its = {"id": "c1", "calendar": "home", "title": "Conference", "start": job["start"], "end": job["end"]}
    app.do("mac_written", id=job["id"], ok=True, event=its)
    post_year(app, [its], writable)
    post_year(app, [], writable)
    assert set(todos(app)) == {"Conference"}
    app.at("2027-01-05T09:00")
    post_year(app, [], writable, since="2027-01-04T00:00:00-05:00")
    assert todos(app) == {}


def post_year(app: App, events: list[dict], calendar: dict, since: str = "2026-10-18T00:00:00-04:00") -> None:
    app.do("mac_sync", calendars=[calendar], events=events, since=since, until="2027-10-18T00:00:00-04:00")
    sync(app.conn, app.now_utc + 1)
