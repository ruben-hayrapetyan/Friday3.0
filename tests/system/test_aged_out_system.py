"""An event that leaves the Mac app's window because its time passed is not deleted, over a real `fridayd serve`
(5 Dec: the user's "Math 1920 HW13" was dropped when Thursday's "HW13 due" left a window from Friday, its due moved to
Sunday in Friday). The Mac app's side is played over HTTP as it plays it; the sync job runs on its own."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.system.test_beat_plan_system import TZ, Friday

MAC = {"X-Friday-Client": "mac"}
HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#2a6c9c"}


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("aged"))
    yield server
    server.stop()


def post(friday: Friday, events: list[dict[str, Any]], since: datetime) -> None:
    now = datetime.now(ZoneInfo(TZ))
    body = {"calendars": [HOME], "events": events, "since": since.isoformat(),
            "until": (now + timedelta(days=30)).isoformat()}  # fmt: skip
    answer = friday.http.post("/api/c/mac_sync", headers=MAC, json=body)
    assert answer.status_code == 200, answer.text


def on_day(friday: Friday, day: datetime, title: str) -> dict | None:
    d = day.date().isoformat()
    found = [f for f in friday.q("plan", start=f"{d}T00:00", end=f"{d}T23:59")["fixed"] if f["title"] == title]
    return found[0] if found else None


def test_an_event_moved_later_here_stays_once_its_time_leaves_the_macs_window(friday: Friday) -> None:
    now = datetime.now(ZoneInfo(TZ)).replace(second=0, microsecond=0)
    start = (now + timedelta(days=1)).replace(hour=9, minute=0)  # ahead when read: a past one never comes in
    end = start + timedelta(hours=1)
    post(friday, [{"id": "r1", "calendar": "home", "title": "Room booking", "start": start.isoformat(),
                   "end": end.isoformat()}], now - timedelta(days=1))  # fmt: skip
    booked = friday.until(lambda: on_day(friday, start, "Room booking"), timeout=180)  # the sync job, within the minute
    later = (now + timedelta(days=3)).replace(hour=10, minute=0)
    friday.c("edit", id=booked["id"], start=later.strftime("%Y-%m-%dT%H:%M"),
             end=(later + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"))  # fmt: skip
    # Time passes: the Mac's window starts after the booking ended, so it isn't listed; a new event shows the sync ran.
    marker = (now + timedelta(days=2)).replace(hour=15, minute=0)
    post(friday, [{"id": "m1", "calendar": "home", "title": "Marker", "start": marker.isoformat(),
                   "end": (marker + timedelta(hours=1)).isoformat()}], end + timedelta(minutes=30))  # fmt: skip
    friday.until(lambda: on_day(friday, marker, "Marker"), timeout=180)
    kept = friday.q("item", id=booked["id"])["item"]
    assert kept["status"] == "todo" and kept["start"] == later.strftime("%Y-%m-%dT%H:%M")


def test_one_deleted_while_still_in_the_window_goes(friday: Friday) -> None:
    now = datetime.now(ZoneInfo(TZ)).replace(second=0, microsecond=0)
    at = (now + timedelta(days=3)).replace(hour=9, minute=0)
    event = {"id": "d1", "calendar": "home", "title": "Dentist", "start": at.isoformat(),
             "end": (at + timedelta(hours=1)).isoformat()}  # fmt: skip
    post(friday, [event], now - timedelta(days=1))
    dentist = friday.until(lambda: on_day(friday, at, "Dentist"), timeout=180)
    post(friday, [], now - timedelta(days=1))
    friday.until(lambda: friday.q("item", id=dentist["id"])["item"]["status"] == "dropped", timeout=180)
