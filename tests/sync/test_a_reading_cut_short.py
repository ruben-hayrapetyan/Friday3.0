"""A calendar's reading that something happens to on the way (23 Dec, the audit): Friday quit, or one write failed,
between keeping an event and suggesting it, and it never came in; a calendar switched off while it was read filled the
plan all the same; an event made on the Mac meanwhile was taken for gone, as the reading under way hadn't it.

What each needs: an event kept but not yet suggested is unread; a calendar that's off isn't read; and a reading only
says what's gone of the events Friday had when it began."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands import fetching, suggesting
from friday.commands.fetching import sync
from friday.planner.store import kv_get
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import HOME, UNTIL, calendar, mac_event

SINCE = "2026-10-18T00:00:00-04:00"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


def meetings(n: int = 5) -> list[dict[str, Any]]:
    return [event(f"m{i}", f"Meeting {i}", f"2026-10-2{i}T14:00", f"2026-10-2{i}T15:00") for i in range(n)]


def read(app: App, google: FakeGoogle, minutes: int = 0, *also: str) -> None:
    names = ["Work", *also]
    app.do("settings_set", key="gcal", value={"read": names, "trusted": names})
    sync(app.conn, app.now_utc + minutes, google=google)


def todo(app: App) -> list[str]:
    return sorted(i["title"] for i in app.table("items") if i["status"] == "todo")


def during(monkeypatch: pytest.MonkeyPatch, happens: Callable[[], None]) -> None:
    """Something happens while new events wait to be sorted (the AI takes minutes for a first read), once."""
    ordinary, done = suggesting.sort_fresh, []

    def slow(*args: Any, **kwargs: Any) -> Any:
        if not done:
            done.append(True)
            happens()
        return ordinary(*args, **kwargs)

    monkeypatch.setattr(suggesting, "sort_fresh", slow)


class Quit(BaseException):
    """Friday quits: nothing after it runs."""


def test_quit_while_its_sorted_the_events_come_in_at_the_next_reading(app: App, monkeypatch: Any) -> None:
    google = FakeGoogle({"Work@group": meetings()})

    def quit_now() -> None:
        raise Quit

    during(monkeypatch, quit_now)
    with pytest.raises(Quit):
        read(app, google)
    assert todo(app) == []
    read(app, google, 60)
    assert todo(app) == [f"Meeting {i}" for i in range(5)]


def test_quit_halfway_each_comes_in_once(app: App, monkeypatch: Any) -> None:
    google, ordinary, left = FakeGoogle({"Work@group": meetings()}), suggesting.suggest, [2]

    def quits(*args: Any, **kwargs: Any) -> int:
        if not left[0]:
            raise Quit
        left[0] -= 1
        return ordinary(*args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(suggesting, "suggest", quits)
        with pytest.raises(Quit):
            read(app, google)
    assert len(todo(app)) == 2
    for minutes in (60, 120):
        read(app, google, minutes)
        assert todo(app) == [f"Meeting {i}" for i in range(5)]


def test_one_event_that_fails_leaves_the_others_to_come_in(app: App, monkeypatch: Any) -> None:
    """And it's tried again at each reading, whether or not it has changed."""
    google, ordinary, broken = FakeGoogle({"Work@group": meetings()}), suggesting.suggest, [True]

    def fails(*args: Any, **kwargs: Any) -> int:
        if broken[0] and "Meeting 2" in str(args[5]):
            raise RuntimeError("database is locked")
        return ordinary(*args, **kwargs)

    monkeypatch.setattr(suggesting, "suggest", fails)
    read(app, google)
    assert todo(app) == ["Meeting 0", "Meeting 1", "Meeting 3", "Meeting 4"]
    broken[0] = False
    read(app, google, 60)
    assert todo(app) == [f"Meeting {i}" for i in range(5)]


def test_an_event_kept_and_not_yet_read_keeps_when_it_came(app: App) -> None:
    """Slack's mentions wait like that for the AI: read again unchanged, one isn't newer than it is."""
    source = app.conn.execute("INSERT INTO sources (user_id, kind, name) VALUES (1, 'slack', 'Slack')").lastrowid
    found = suggesting.Found("s1", "hash", "Can you send it?", "Can you send it?", [])
    first = suggesting.store(app.conn, source, found, app.now_utc, 1)
    assert suggesting.store(app.conn, source, found, app.now_utc + 60, 1) == first  # still to read
    ((received,),) = app.conn.execute("SELECT received_utc FROM raw_inputs").fetchall()
    assert received == "2026-10-19T13:00Z"
    app.conn.execute("UPDATE raw_inputs SET status = 'extracted'")
    assert suggesting.store(app.conn, source, found, app.now_utc + 60, 1) is None


# Cancelled there (24 Dec, the audit: the ones not reached stayed in the plan for good)


@pytest.mark.parametrize("trusted", [True, False])
def test_quit_while_the_cancelled_are_taken_out_the_rest_go_at_the_next_reading(
    app: App, monkeypatch: Any, trusted: bool
) -> None:
    google, ordinary, left = FakeGoogle({"Work@group": meetings()}), suggesting.suggest, [2]
    read(app, google)
    if not trusted:
        app.do("calendar_set", id="Work@group", trusted=False)
    google.calendars_by_id["Work@group"] = []

    def quits(*args: Any, **kwargs: Any) -> int:
        if not left[0]:
            raise Quit
        left[0] -= 1
        return ordinary(*args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(suggesting, "suggest", quits)
        with pytest.raises(Quit):
            sync(app.conn, app.now_utc + 60, google=google)
    for minutes in (120, 180):
        sync(app.conn, app.now_utc + minutes, google=google)
        asked = [s["input"]["title"] for s in app.do("inbox")["suggestions"]]
        assert (todo(app), sorted(asked)) == (([], []) if trusted else (todo(app), [f"Meeting {i}" for i in range(5)]))


def test_one_cancelled_that_fails_leaves_the_others_to_go(app: App, monkeypatch: Any) -> None:
    google, ordinary, broken = FakeGoogle({"Work@group": meetings()}), suggesting.suggest, [True]
    read(app, google)
    google.calendars_by_id["Work@group"] = []

    def fails(*args: Any, **kwargs: Any) -> int:
        if broken[0] and "Meeting 2" in str(args[5]):
            raise RuntimeError("database is locked")
        return ordinary(*args, **kwargs)

    monkeypatch.setattr(suggesting, "suggest", fails)
    read(app, google, 60)
    assert todo(app) == ["Meeting 2"]
    broken[0] = False
    read(app, google, 120)
    assert todo(app) == []


# Switched off meanwhile


@pytest.mark.parametrize("off", ["Work@group", "Late@group"])
def test_a_calendar_switched_off_while_its_read_brings_nothing_in(app: App, monkeypatch: Any, off: str) -> None:
    """The one being read, or one the reading hasn't come to yet."""
    lunch = event("l1", "Lunch", "2026-10-23T12:00", "2026-10-23T13:00")
    google = FakeGoogle({"Work@group": meetings(), "Late@group": [lunch]})
    during(monkeypatch, lambda: app.do("calendar_set", id=off, on=False))
    read(app, google, 0, "Late")
    left = ["Lunch"] if off == "Work@group" else [f"Meeting {i}" for i in range(5)]
    assert todo(app) == left
    read(app, google, 60, "Late")
    assert todo(app) == left
    app.do("calendar_set", id=off, on=True)  # and on again, all of it is there
    app.do("calendar_set", id=off, trusted=True)
    read(app, google, 61, "Late")
    assert todo(app) == ["Lunch", *(f"Meeting {i}" for i in range(5))]


# Made or moved on the Mac meanwhile


WORK = calendar("work", "Work", writable=True)
OWN = HOME | {"writable": True}


def post(app: App, events: list[dict[str, Any]], minutes: int) -> None:
    app.do("mac_sync", calendars=[OWN, WORK], events=events, since=SINCE, until=UNTIL)
    sync(app.conn, app.now_utc + minutes)


DENTIST = mac_event("d1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
LUNCH = mac_event("n1", "home", "Lunch with Sam", "2026-10-23T12:00", "2026-10-23T13:00")


def make_all(app: App) -> list[str]:
    """The Mac app's part: each change made, and said."""
    done = []
    for job in app.do("mac_writes"):
        its = {"id": "n1", "calendar": job["to"] or job["calendar"], "title": job["title"] or "Dentist",
               "start": "2026-10-23T12:00:00-04:00", "end": "2026-10-23T13:00:00-04:00", "all_day": False,
               "location": "", "alert_min": (job["alerts"] or [None])[0]}  # fmt: skip
        if job["op"] == "move":
            its |= DENTIST | {"calendar": job["to"]}
        app.do("mac_written", id=job["id"], ok=True, event=its)
        done.append(job["op"])
    return done


def test_an_event_added_here_while_its_calendar_is_read_stays(app: App, monkeypatch: Any) -> None:
    app.do("mac_sync", calendars=[OWN, WORK], events=[DENTIST], since=SINCE, until=UNTIL)

    def add_one() -> None:
        app.do("add", title="Lunch with Sam", when="fixed", start="2026-10-23T12:00", end="2026-10-23T13:00",
               calendar="home")  # fmt: skip
        assert make_all(app) == ["create"]

    during(monkeypatch, add_one)
    sync(app.conn, app.now_utc)
    assert todo(app) == ["Dentist", "Lunch with Sam"]
    post(app, [DENTIST, LUNCH], 1)
    assert todo(app) == ["Dentist", "Lunch with Sam"]


def test_an_event_moved_here_while_another_calendar_is_read_stays(app: App, monkeypatch: Any) -> None:
    """Home is being read when Dentist moves on to Work, which is read next, from what the Mac app has said since."""
    post(app, [DENTIST], 0)
    its = next(i["id"] for i in app.table("items") if i["title"] == "Dentist")
    app.do("mac_sync", calendars=[OWN, WORK], events=[DENTIST, LUNCH], since=SINCE, until=UNTIL)

    def move_it() -> None:
        app.do("event_calendar", id=its, calendar="work")
        assert make_all(app) == ["move"]

    during(monkeypatch, move_it)
    sync(app.conn, app.now_utc + 1)
    assert todo(app) == ["Dentist", "Lunch with Sam"]
    assert app.do("item", id=its)["item"]["calendar"] == "Work"


@pytest.mark.parametrize("read_first", [True, False])
def test_an_event_moved_here_before_the_macs_next_posting_stays(app: App, read_first: bool) -> None:
    """py-calendars#4: the posting read next is from before the move (the Mac app posted, then made the move)."""
    post(app, [DENTIST], 0)
    its = next(i["id"] for i in app.table("items") if i["title"] == "Dentist")
    if not read_first:
        app.do("mac_sync", calendars=[OWN, WORK], events=[DENTIST], since=SINCE, until=UNTIL)
    app.do("event_calendar", id=its, calendar="work")
    assert make_all(app) == ["move"]
    app.do("sync_now")
    for minutes in (1, 2):
        sync(app.conn, app.now_utc + minutes)
        assert todo(app) == ["Dentist"] and app.do("item", id=its)["item"]["calendar"] == "Work"
    post(app, [DENTIST | {"calendar": "work"}], 3)
    assert todo(app) == ["Dentist"] and app.do("item", id=its)["item"]["calendar"] == "Work"
    assert app.do("inbox")["set_aside"] == []


class TestAChoiceMadeWhileCalendarsAreRead:
    """24 Dec, the audit: a first reading takes minutes, and that's when a calendar's kind is set and all-day events
    are switched on; a calendar read the old way after that kept it for good, as unchanged at every later reading."""

    LUNCH = event("a1", "Lunch with Sam", "2026-10-20T12:00", "2026-10-20T13:00")
    RETREAT = event("b2", "Retreat", "2026-10-22T10:00", "2026-10-22T15:00")
    BREAK = {"id": "b3", "summary": "Fall break", "start": {"date": "2026-10-23"}, "end": {"date": "2026-10-24"}}

    def choose_while(self, monkeypatch: pytest.MonkeyPatch, name: str, choose: Callable[[], None]) -> None:
        """You choose while the calendar called `name` is read, once."""
        ordinary, done = fetching.take, []

        def slow(conn: Any, source: dict[str, Any], read: Callable[[], Any], *rest: Any) -> int:
            def reading() -> Any:
                found = read()
                if source["name"] == name and not done:
                    done.append(True)
                    choose()
                return found

            return ordinary(conn, source, reading, *rest)

        monkeypatch.setattr(fetching, "take", slow)

    def google(self, app: App, **more: Any) -> FakeGoogle:
        app.do("settings_set", key="gcal", value={"read": ["A", "B"], "trusted": []} | more)
        return FakeGoogle({"A@group": [self.LUNCH], "B@group": [self.RETREAT, self.BREAK]})

    def then(self, app: App, **more: Any) -> dict[str, Any]:
        """What's asked about after the next readings: each once, with its kind."""
        for minutes in (0, 1, 2, 61):
            sync(app.conn, app.now_utc + minutes, **more)
        asked = [s["input"] for s in app.do("inbox")["suggestions"]]
        assert len({a["title"] for a in asked}) == len(asked), asked
        return {a["title"]: a.get("preset") for a in asked}

    @pytest.mark.parametrize("reading", ["A", "B"])  # one ahead of it, or itself
    def test_a_calendars_kind_is_its_kind(self, app: App, monkeypatch: pytest.MonkeyPatch, reading: str) -> None:
        google = self.google(app)
        self.choose_while(monkeypatch, reading, lambda: app.do("calendar_set", id="B@group", kind="Class"))
        assert self.then(app, google=google)["Retreat"] == "Class"

    @pytest.mark.parametrize("reading", ["A", "B"])
    def test_all_day_events_switched_on_come_in(self, app: App, monkeypatch: pytest.MonkeyPatch, reading: str) -> None:
        google = self.google(app, include_all_day=False)
        now = {"read": ["A", "B"], "trusted": [], "include_all_day": True}
        self.choose_while(monkeypatch, reading, lambda: app.do("settings_set", key="gcal", value=now))
        assert set(self.then(app, google=google)) == {"Lunch with Sam", "Retreat", "Fall break"}

    @pytest.mark.parametrize("reading", ["A", "B"])
    def test_the_macs_are_read_as_you_chose_too(self, app: App, monkeypatch: pytest.MonkeyPatch, reading: str) -> None:
        calendars = [calendar("a", "A"), calendar("b", "B")]
        events = [mac_event("a1", "a", "Lunch with Sam", "2026-10-20T12:00", "2026-10-20T13:00"),
                  mac_event("b2", "b", "Retreat", "2026-10-22T10:00", "2026-10-22T15:00")]  # fmt: skip
        app.do("mac_sync", calendars=calendars, events=events, since=SINCE, until=UNTIL)
        for name in ("a", "b"):
            app.do("calendar_set", id=name, mac=True, on=True, trusted=False)
        self.choose_while(monkeypatch, reading.upper(), lambda: app.do("calendar_set", id="b", mac=True, kind="Class"))
        assert self.then(app)["Retreat"] == "Class"

    def test_a_links_all_day_events_too(self, app: App, monkeypatch: pytest.MonkeyPatch) -> None:
        app.do("settings_set", key="gcal", value={"include_all_day": False})
        app.do("source_add", name="School", url="https://example.edu/feed.ics", trusted=False)
        text = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//t//EN", "BEGIN:VEVENT", "UID:b",
                            "SUMMARY:Fall break", "DTSTART;VALUE=DATE:20261023", "DTEND;VALUE=DATE:20261024",
                            "END:VEVENT", "END:VCALENDAR", ""])  # fmt: skip
        now = {"include_all_day": True}
        self.choose_while(monkeypatch, "School", lambda: app.do("settings_set", key="gcal", value=now))
        assert set(self.then(app, fetch=lambda url: text)) == {"Fall break"}

    def test_one_no_longer_trusted_is_asked_about(self, app: App, monkeypatch: pytest.MonkeyPatch) -> None:
        google = self.google(app, trusted=["A", "B"])
        self.choose_while(monkeypatch, "A", lambda: app.do("calendar_set", id="B@group", trusted=False))
        assert "Retreat" in self.then(app, google=google) and todo(app) == ["Lunch with Sam"]

    def test_with_nothing_chosen_the_next_minute_reads_nothing(self, app: App) -> None:
        sync(app.conn, app.now_utc, google=self.google(app))
        assert kv_get(app.conn, "sync_now", None, 1) is None


def test_read_now_pressed_as_a_pass_begins_is_read_at_the_next(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """24 Dec, the audit: saved between the pass looking for it and clearing it, "Syncing within a minute" was thrown
    away, and nothing was read for half an hour."""
    google = FakeGoogle({"Work@group": []})
    read(app, google)
    ordinary, pressed = fetching.kv_get, []

    def looked(conn: Any, key: str, *rest: Any) -> Any:
        found = ordinary(conn, key, *rest)
        if key == "sync_now" and not pressed:
            pressed.append(app.do("sync_now"))
        return found

    monkeypatch.setattr(fetching, "kv_get", looked)
    sync(app.conn, app.now_utc + 1, google=google)
    google.calendars_by_id["Work@group"] = meetings(1)
    sync(app.conn, app.now_utc + 2, google=google)
    assert todo(app) == ["Meeting 0"]
