"""What you change on an event last stays, here and on its calendar, however soon you change it again (23 Dec, the
last audit): an alert set on an event Friday had just made never reached Google, and the next reading, up to half an
hour later, put the old one back; one changed and changed back stayed changed on the calendar, its title and place too.

One idea for all three: once a save is on the calendar, it's what Friday last read of the event. Black box over the
calendar's side, Google's (`write_events`, then `sync`) and the Mac app's (`mac_writes`, `mac_written`, `mac_sync`).
"""

from pathlib import Path
from typing import Any

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app

SINCE, UNTIL = "2026-10-18T00:00:00-04:00", "2026-12-14T00:00:00-05:00"
HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}
FIELDS = {"alert_min": (10, 60, 30), "title": ("Dentist", "Dentist (Ithaca)", "Orthodontist"),
          "location": ("12 Main St", "Cayuga Medical", "8 Elm St")}  # fmt: skip


class Google:
    """A Google calendar Friday reads and saves new events to, with one event, Dentist."""

    def __init__(self, app: App) -> None:
        self.app, self.minutes = app, 0
        its = event("d1", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
        its |= {"location": "12 Main St", "reminders": popup(10)}
        self.google = FakeGoogle({"Classes@group": [its]})
        app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
        self.read()
        app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"],
                                                  "new_events_to": "Classes@group"})  # fmt: skip

    def events(self) -> list[dict[str, Any]]:
        return self.google.calendars_by_id["Classes@group"]

    def read(self) -> None:
        self.minutes += 60
        sync(self.app.conn, self.app.now_utc + self.minutes, google=self.google)

    def save(self) -> None:
        write_events(self.app.conn, self.app.now_utc, google=self.google)

    def has(self, title_start: str) -> dict[str, Any]:
        (its,) = [e for e in self.events() if e["summary"].startswith(title_start)]
        alert = next((r["minutes"] for r in its["reminders"]["overrides"]), None)
        return {"title": its["summary"], "location": its.get("location", ""), "alert_min": alert}

    def set(self, field: str, value: Any) -> None:
        """Changed there, by you or someone else."""
        (its,) = self.events()
        its |= {"reminders": popup(value)} if field == "alert_min" else {"location": value}


class Mac:
    """One of the Mac's calendars, as the Mac app plays it: what's asked of it made, then said."""

    def __init__(self, app: App) -> None:
        self.app, self.minutes = app, 0
        self.held = [{"id": "d1", "calendar": "home", "title": "Dentist", "start": "2026-10-20T10:00:00-04:00",
                      "end": "2026-10-20T11:00:00-04:00", "location": "12 Main St", "alert_min": 10}]  # fmt: skip
        self.read()
        app.do("settings_set", key="gcal", value={"new_events_to": "home"})

    def read(self) -> None:
        self.minutes += 1
        self.app.do("mac_sync", calendars=[HOME], events=self.held, since=SINCE, until=UNTIL)
        sync(self.app.conn, self.app.now_utc + self.minutes)

    def asked(self) -> list[dict[str, Any]]:
        return self.app.do("mac_writes")

    def make(self, job: dict[str, Any]) -> dict[str, Any]:
        """What the Mac app does with one change."""
        if job["op"] == "create":
            its = {"id": f"new{job['id']}", "calendar": "home", "title": job["title"],
                   "location": job["location"] or "", "alert_min": (job["alerts"] or [None])[0]}  # fmt: skip
            self.held.append(its)
        else:
            (its,) = [e for e in self.held if e["id"] == job["event"].split("@")[0]]
            its |= {k: job[k] for k in ("title", "location") if job[k] is not None}
            its |= {"alert_min": (job["alerts"] or [None])[0]} if job["alerts"] is not None else {}
        if job["start"] is not None:  # since 23 Dec a change of its title, place or alert alone leaves its times
            its |= {k: job[k].replace("Z", "+00:00") for k in ("start", "end")} | {"all_day": job["all_day"]}
        return its

    def say(self, job: dict[str, Any], its: dict[str, Any]) -> None:
        self.app.do("mac_written", id=job["id"], ok=True, event=dict(its))

    def save(self) -> None:
        for job in self.asked():
            self.say(job, self.make(job))

    def has(self, title_start: str) -> dict[str, Any]:
        (its,) = [e for e in self.held if e["title"].startswith(title_start)]
        return {k: its[k] for k in ("title", "location", "alert_min")}

    def set(self, field: str, value: Any) -> None:
        self.held[0][field] = value


def popup(minutes: int | None) -> dict[str, Any]:
    return {"useDefault": False, "overrides": [] if minutes is None else [{"method": "popup", "minutes": minutes}]}


@pytest.fixture(params=[Google, Mac])
def side(request: pytest.FixtureRequest, tmp_path: Path) -> Google | Mac:
    return request.param(new_app(tmp_path))


def item(side: Google | Mac, title_start: str) -> dict[str, Any]:
    (its,) = [i for i in side.app.table("items") if i["status"] == "todo" and i["title"].startswith(title_start)]
    return its


def same_everywhere(side: Google | Mac, start: str, field: str, value: Any) -> None:
    for _ in range(2):
        assert side.has(start)[field] == value, "on the calendar"
        assert item(side, start)[field] == value, "in Friday"
        side.save()
        side.read()


@pytest.mark.parametrize("field", FIELDS)
def test_changed_on_an_event_just_made_here(side: Google | Mac, field: str) -> None:
    values = {"title": "Study group (Olin)", "location": "Olin 155", "alert_min": 60}
    made = side.app.do("add", title="Study group", when="fixed", start="2026-10-21T15:00", end="2026-10-21T16:00")
    side.save()
    side.app.do("edit", id=made["item"]["id"], **{field: values[field]})
    side.save()
    same_everywhere(side, "Study group", field, values[field])


@pytest.mark.parametrize("field", FIELDS)
def test_changed_and_changed_back_before_the_next_reading(side: Google | Mac, field: str) -> None:
    first, then, _ = FIELDS[field]
    its = item(side, "Dentist")["id"]
    side.app.do("edit", id=its, **{field: then})
    side.save()
    side.app.do("edit", id=its, **{field: first})
    side.save()
    same_everywhere(side, "Dentist", field, first)


@pytest.mark.parametrize("field", ["alert_min", "location"])
def test_taken_off_then_put_back(side: Google | Mac, field: str) -> None:
    first = FIELDS[field][0]
    its = item(side, "Dentist")["id"]
    side.app.do("edit", id=its, **{field: None})
    side.save()
    assert not side.has("Dentist")[field]
    side.app.do("edit", id=its, **{field: first})
    side.save()
    same_everywhere(side, "Dentist", field, first)


@pytest.mark.parametrize("field", ["alert_min", "location"])
def test_the_calendars_own_change_is_never_written_over(side: Google | Mac, field: str) -> None:
    """You move it here just after it changed there: only its times go, and Friday follows what changed there."""
    theirs = FIELDS[field][2]
    its = item(side, "Dentist")["id"]
    side.set(field, theirs)
    side.app.do("edit", id=its, start="2026-10-20T12:00", end="2026-10-20T13:00")
    side.save()
    side.read()
    side.app.do("edit", id=its, start="2026-10-20T13:00", end="2026-10-20T14:00")
    side.save()
    same_everywhere(side, "Dentist", field, theirs)


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("back", [True, False])
def test_changed_again_while_the_mac_app_makes_it(tmp_path: Path, field: str, back: bool) -> None:
    """The Mac app was handed the first change and is still making it as you change it again."""
    side = Mac(new_app(tmp_path))
    first, then, other = FIELDS[field]
    last = first if back else other
    its = item(side, "Dentist")["id"]
    side.app.do("edit", id=its, **{field: then})
    (job,) = side.asked()
    made = dict(side.make(job))
    side.app.do("edit", id=its, **{field: last})
    side.say(job, made)
    side.save()
    start = "Ortho" if last == "Orthodontist" else "Dentist"
    same_everywhere(side, start, field, last)


@pytest.mark.parametrize(
    ("field", "first", "last"),
    [("alert_min", 10, 60), ("alert_min", None, 60), ("alert_min", 60, None), ("location", None, "Olin 155"),
     ("title", "Study group", "Study group (Olin)"), ("location", "Olin 155", None)],
)  # fmt: skip
def test_changed_while_the_mac_app_makes_a_new_one(tmp_path: Path, field: str, first: Any, last: Any) -> None:
    side = Mac(new_app(tmp_path))
    asked = {"title": "Study group", "alert_min": 10} | {field: first}
    made = side.app.do("add", when="fixed", start="2026-10-21T15:00", end="2026-10-21T16:00", **asked)["item"]
    (job,) = side.asked()
    its = dict(side.make(job))
    side.app.do("edit", id=made["id"], **{field: last})
    side.say(job, its)
    side.save()
    for _ in range(2):
        assert (side.has("Study group")[field] or None) == last, "on the calendar"
        assert item(side, "Study group")[field] == last, "in Friday"
        side.save()
        side.read()


@pytest.mark.parametrize("day", [False, True])
def test_moved_while_the_mac_app_makes_a_new_one(tmp_path: Path, day: bool) -> None:
    side = Mac(new_app(tmp_path))
    was = ("2026-10-21T00:00", "2026-10-22T00:00") if day else ("2026-10-21T15:00", "2026-10-21T16:00")
    made = side.app.do("add", title="Study group", when="fixed", start=was[0], end=was[1])["item"]
    (job,) = side.asked()
    its = dict(side.make(job))
    side.app.do("edit", id=made["id"], start="2026-10-21T17:00", end="2026-10-21T18:00")
    side.say(job, its)
    side.save()
    side.read()
    assert side.app.do("item", id=made["id"])["item"]["start"] == "2026-10-21T17:00"
    assert [e["start"] for e in side.held if e["title"] == "Study group"] == ["2026-10-21T21:00:00+00:00"]


@pytest.mark.parametrize("day", [False, True])
def test_one_left_alone_is_saved_once(side: Google | Mac, day: bool) -> None:
    was = ("2026-10-21T00:00", "2026-10-22T00:00") if day else ("2026-10-21T15:00", "2026-10-21T16:00")
    side.app.do(
        "add", title="Study group", when="fixed", start=was[0], end=was[1], location="Olin 155", notes="Bring it"
    )
    side.save()
    assert [w["done_utc"] is not None for w in side.app.table("event_writes")] == [True]
    side.read()
    assert len(side.app.table("event_writes")) == 1 and side.app.do("inbox")["suggestions"] == []


@pytest.mark.parametrize("new", [True, False])
def test_an_alert_the_calendar_didnt_take_isnt_promised_here(tmp_path: Path, new: bool) -> None:
    """Some calendars keep no alerts: the event comes back without one, and Friday says so too."""
    side = Mac(new_app(tmp_path))
    if new:
        side.app.do("add", title="Study group", when="fixed", start="2026-10-21T15:00", end="2026-10-21T16:00")
    else:
        side.app.do("edit", id=item(side, "Dentist")["id"], alert_min=60)
    for _ in range(3):
        for job in side.asked():
            its = side.make(job)
            its["alert_min"] = None
            side.say(job, its)
        side.read()
    assert item(side, "Study group" if new else "Dentist")["alert_min"] is None
    assert len(side.app.table("event_writes")) == (2 if new else 1) and side.asked() == []


def test_a_mac_app_from_before_alerts_takes_none_off(tmp_path: Path) -> None:
    side = Mac(new_app(tmp_path))
    side.app.do("add", title="Study group", when="fixed", start="2026-10-21T15:00", end="2026-10-21T16:00")
    (job,) = side.asked()
    side.say(job, {k: v for k, v in side.make(job).items() if k != "alert_min"})
    assert item(side, "Study group")["alert_min"] == 10 and side.asked() == []
