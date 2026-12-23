"""The day a Microsoft To Do task is due (23 Dec, the audit: only the first ten characters of its time were read, and
never the zone beside it). Graph gives a day as a moment: a midnight in its own zone, or your midnight put in UTC.
Either way it's the day you picked, east of Greenwich too."""

from pathlib import Path

import pytest

from friday.integrations import microsoft, sync
from tests.commands.helpers import new_app
from tests.integrations.contract import World
from tests.integrations.fake_microsoft import HARNESS


def test_a_day_picked_in_berlin_is_that_day_in_friday(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = HARNESS.fake(HARNESS.token)
    monkeypatch.setitem(sync.TRANSPORTS, "microsoft_todo", fake.transport)
    w = World(HARNESS, new_app(tmp_path), fake)
    w.app.do("settings_set", key="time", value={"timezone": "Europe/Berlin", "horizon_days": 7})
    task = fake.add("Pay rent", "2026-10-23")
    fake.tasks[task]["dueDateTime"] = {"dateTime": "2026-10-22T22:00:00.0000000", "timeZone": "UTC"}
    w.connect()
    w.sync()
    assert w.item("Pay rent")["due"] == "2026-10-23T23:59"


@pytest.mark.parametrize(("when", "zone", "yours", "day"), [
    ("2026-10-23T00:00:00.0000000", "UTC", "America/New_York", "2026-10-23"),  # a plain day
    ("2026-10-23T00:00:00.0000000", "UTC", "Pacific/Auckland", "2026-10-23"),
    ("2026-10-22T22:00:00.0000000", "UTC", "Europe/Berlin", "2026-10-23"),  # Berlin's midnight, in summer time
    ("2026-12-10T23:00:00.0000000", "UTC", "Europe/Berlin", "2026-12-11"),
    ("2026-10-22T11:00:00.0000000", "UTC", "Pacific/Auckland", "2026-10-23"),
    ("2026-10-23T04:00:00.0000000", "UTC", "America/New_York", "2026-10-23"),
    ("2026-10-23T00:00:00.0000000", "W. Europe Standard Time", "Europe/Berlin", "2026-10-23"),
    ("2026-10-22T22:00:00.0000000", "UTC", None, "2026-10-22"),  # no zone of yours known: its day as it is
])  # fmt: skip
def test_its_the_day_you_picked(when: str, zone: str, yours: str | None, day: str) -> None:
    assert microsoft.day_of({"dateTime": when, "timeZone": zone}, yours) == day


def test_a_task_with_no_due_has_no_day() -> None:
    assert (
        microsoft.day_of(None, "Europe/Berlin") is None
        and microsoft.day_of({"dateTime": None}, "Europe/Berlin") is None
    )
