"""Notifications, the whole system (21 Dec, approved: UI/goals-4-2/notifications.html; the user chose "Only Friday's
own"): a real `fridayd serve` asked what the Mac app asks each minute (`notifications`): an event kept only in Friday
at its alert, one from the Mac's Calendar not (its calendar alerts it), and the Inbox switch as Settings sets it."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.system.test_beat_plan_system import TZ, Friday

HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("notifications"))
    yield server
    server.stop()


def test_fridays_own_event_alerts_and_a_calendars_doesnt(friday: Friday) -> None:
    now = datetime.now(ZoneInfo(TZ))
    start = (now + timedelta(days=1)).replace(hour=15, minute=0, second=0, microsecond=0)
    local = f"{start:%Y-%m-%dT%H:%M}"
    end = f"{start + timedelta(minutes=30):%Y-%m-%dT%H:%M}"
    friday.c("add", title="Advisor meeting", when="fixed", start=local, end=end, calendar="")  # only in Friday
    dentist = start + timedelta(hours=2)
    event = {"id": f"DENTIST@{int(dentist.timestamp())}", "calendar": "home", "title": "Dentist", "alert_min": 15,
             "start": dentist.isoformat(), "end": (dentist + timedelta(hours=1)).isoformat()}  # fmt: skip
    friday.c("mac_sync", calendars=[HOME], events=[event], since=(now - timedelta(days=1)).isoformat(),
             until=(now + timedelta(days=60)).isoformat())  # fmt: skip
    friday.until(lambda: any(e["title"] == "Dentist" for e in friday.q("events", text="Dentist", limit="5")))
    told = friday.q("notifications")
    (advisor,) = [e for e in told["events"] if e["title"] == "Advisor meeting"]
    assert datetime.fromisoformat(advisor["at"]) == start - timedelta(minutes=10)
    assert all(e["title"] != "Dentist" for e in told["events"]), "its calendar alerts it, never Friday too"


def test_the_inbox_switch_as_settings_sets_it(friday: Friday) -> None:
    assert friday.q("notifications")["inbox"] is True
    notify = friday.q("settings")["notify"]
    friday.c("settings_set", key="notify", value={**notify, "inbox": False})
    assert friday.q("notifications")["inbox"] is False
    friday.c("settings_set", key="notify", value={**notify, "inbox": True})
