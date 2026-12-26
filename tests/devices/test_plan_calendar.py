"""Your plan on Google, as a calendar called "Friday", from two computers with one account (25 Dec, change 1): one
calendar, whichever publishes to it, and never read back as events by the other."""

from collections.abc import Callable
from typing import Any

import pytest

from friday.commands.fetching import gone_calendars, sync
from friday.commands.google import publish_plan
from friday.commands.registry import run
from friday.sim.fakes import Events, FakeGoogle, event
from tests.devices.test_link import Around, Device, around, join, settled  # noqa: F401 (a fixture)
from tests.devices.test_second_computer import CLASSES, as_one, pair, titles  # noqa: F401 (a fixture)

READ = {"read": ["Classes", "Friday"], "trusted": ["Classes", "Friday"]}


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle({CLASSES: [event("a1", "CS 1110 Lecture", "2026-10-20T10:00", "2026-10-20T11:15")]})


def publishes(device: Device, google: FakeGoogle) -> None:
    """Every calendar of the account is read, and the plan put on it."""
    device.do("settings_set", key="gcal", value=READ | {"publish": True, "publish_debounce_s": 0})


def a_round(devices: tuple[Device, ...], google: FakeGoogle, nth: int) -> None:
    """What each does by itself every few minutes (server/jobs.py): the plan published, the calendars read, and one
    that's no longer listed read no more."""
    for d in devices:
        settled(list(devices))
        now_utc = d.app.now_utc + 10 * nth
        publish_plan(d.conn, now_utc, google=google)
        sync(d.conn, now_utc, google=google)
        for calendar, mac in gone_calendars(d.conn, 1):
            run(d.conn, "calendar_set", {"id": calendar, "mac": mac, "on": False}, now_utc=now_utc, actor="job")
    settled(list(devices))


def fridays(google: FakeGoogle) -> dict[str, list[str]]:
    return {c: sorted(e["summary"] for e in events) for c, events in google.calendars_by_id.items() if c != CLASSES}


@pytest.mark.parametrize("bring", [True, False])
@pytest.mark.parametrize("before", ["neither", "the first", "both"])
def test_two_computers_put_the_plan_on_one_calendar(
    pair: tuple[Device, Device],  # noqa: F811
    google: FakeGoogle,
    before: str,
    bring: bool,
) -> None:
    first, second = pair
    first.do("add", text="essay due tue 17:00 ~2h")
    second.do("add", text="essay due tue 17:00 ~2h")
    for d in pair[: {"neither": 0, "the first": 1, "both": 2}[before]]:
        publishes(d, google)
        d.makes_its_plan()
        publish_plan(d.conn, d.app.now_utc, google=google)
    join(first, second, bring=bring)
    settled(list(pair))
    for d in pair:
        publishes(d, google)
    for nth in range(1, 5):
        a_round(pair, google, nth)
    assert sorted(fridays(google).values()) == [*([[]] if before == "both" else []), ["essay"]]
    assert titles(first) == titles(second) == ["CS 1110 Lecture", "essay"]
    for d in pair:
        assert [c["name"] for c in d.app.do("google_calendars")] == ["Classes"]
    as_one([first, second])


def test_only_one_computer_has_it_on(pair: tuple[Device, Device], google: FakeGoogle) -> None:  # noqa: F811
    """The other reads all the account's calendars, that one not."""
    first, second = pair
    join(first, second)
    first.do("add", text="essay due tue 17:00 ~2h")
    publishes(first, google)
    second.do("settings_set", key="gcal", value=READ)
    for nth in range(1, 4):
        a_round(pair, google, nth)
    assert list(fridays(google).values()) == [["essay"]]
    assert titles(first) == titles(second) == ["CS 1110 Lecture", "essay"]


class AtOnce(FakeGoogle):
    """Google, with the other computer publishing just as the first has made one of its events there."""

    then: Callable[[], object] | None = None

    def events(self) -> Events:
        return Meanwhile(self)


class Meanwhile(Events):
    google: AtOnce

    def insert(self, calendarId: str, body: dict[str, Any]) -> Any:  # noqa: N803 (Google's name)
        made = super().insert(calendarId, body)
        then, self.google.then = self.google.then, None
        if then is not None:
            then()
        return made


def test_both_at_once_leave_nothing_twice(pair: tuple[Device, Device]) -> None:  # noqa: F811
    first, second = pair
    google = AtOnce({CLASSES: []})
    join(first, second)
    for n, day in enumerate(("tue", "wed", "thu")):
        first.do("add", text=f"essay {n} due {day} 17:00 ~2h")
    for d in pair:
        publishes(d, google)
    a_round(pair, google, 1)
    for n, day in enumerate(("tue", "wed", "thu")):
        first.do("add", text=f"report {n} due {day} 17:00 ~1h")
    settled(list(pair))
    google.then = lambda: publish_plan(second.conn, second.app.now_utc + 20, google=google)
    publish_plan(first.conn, first.app.now_utc + 20, google=google)
    assert google.then is None
    ((_, there),) = fridays(google).items()
    assert there == sorted(b["title"] for b in first.app.do("plan")["blocks"]) and len(there) >= 6


def test_deleted_in_google_its_made_again_once(pair: tuple[Device, Device], google: FakeGoogle) -> None:  # noqa: F811
    first, second = pair
    join(first, second)
    first.do("add", text="essay due tue 17:00 ~2h")
    for d in pair:
        publishes(d, google)
    a_round(pair, google, 1)
    ((friday, _),) = fridays(google).items()
    del google.calendars_by_id[friday]
    first.do("add", text="lab report due wed 17:00 ~2h")
    for nth in (2, 3, 4):
        a_round(pair, google, nth)
    assert list(fridays(google).values()) == [["essay", "lab report"]]


def test_the_macs_copy_of_it_starts_off_on_the_other_computer(
    pair: tuple[Device, Device],  # noqa: F811
    google: FakeGoogle,
) -> None:
    first, second = pair
    join(first, second)
    first.do("add", text="essay due tue 17:00 ~2h")
    publishes(first, google)
    a_round(pair, google, 1)
    window = {"since": "2026-10-18T00:00:00-04:00", "until": "2026-11-16T00:00:00-05:00"}
    copy = {"id": "plan", "name": "Friday", "account": "Google", "type": "caldav", "writable": True}
    second.app.do("mac_sync", calendars=[copy], events=[], **window)
    assert [(c["name"], c["on"]) for c in second.app.do("mac_calendars")] == [("Friday", False)]
