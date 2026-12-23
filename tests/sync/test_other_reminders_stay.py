"""An alert changed here changes only the event's alert in Google (23 Dec, the last audit): its email reminder, and a
pop-up further out than the alert, were taken off with it. As the Mac app does with a Mac calendar's alarms
(Mac/Tests/main.swift): the alert is the nearest pop-up; ones further out stay, a nearer one goes."""

from pathlib import Path
from typing import Any

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app

EMAIL = {"method": "email", "minutes": 1440}
WEEK_OUT = {"method": "popup", "minutes": 10080}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def popup(minutes: int) -> dict[str, Any]:
    return {"method": "popup", "minutes": minutes}


def reading(app: App, reminders: dict[str, Any] | None, defaults: list[dict[str, Any]] | None = None) -> FakeGoogle:
    its = event("d1", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
    its |= {"reminders": reminders} if reminders is not None else {}
    google = FakeGoogle({"Classes@group": [its]}, reminders={"Classes@group": defaults or []})
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
    sync(app.conn, app.now_utc + 60, google=google)
    return google


def dentist(app: App) -> dict[str, Any]:
    (its,) = [i for i in app.table("items") if i["title"] == "Dentist"]
    return its


def alert(app: App, google: FakeGoogle, minutes: int | None) -> list[dict[str, Any]]:
    """The event's reminders in Google once its alert is set here and saved."""
    app.do("edit", id=dentist(app)["id"], alert_min=minutes)
    write_events(app.conn, app.now_utc, google=google)
    (its,) = google.calendars_by_id["Classes@group"]
    assert its["reminders"]["useDefault"] is False
    return its["reminders"]["overrides"]


def own(*reminders: dict[str, Any]) -> dict[str, Any]:
    return {"useDefault": False, "overrides": list(reminders)}


@pytest.mark.parametrize(
    ("had", "minutes", "has"),
    [
        ([popup(10), EMAIL], 30, [popup(30), EMAIL]),
        ([EMAIL], 30, [popup(30), EMAIL]),  # no pop-up before: one now
        ([popup(10), EMAIL], None, [EMAIL]),  # no alert: its pop-ups go, the email isn't one
        ([popup(10), WEEK_OUT, EMAIL], 30, [popup(30), WEEK_OUT, EMAIL]),
        ([popup(10), popup(60)], 1440, [popup(1440)]),  # a nearer one would ring as its alert
        ([popup(10), popup(60)], 60, [popup(60)]),  # never the same twice
        ([], 30, [popup(30)]),
    ],
)
def test_only_the_alert_changes(app: App, had: list, minutes: int | None, has: list) -> None:
    google = reading(app, own(*had))
    assert alert(app, google, minutes) == has
    sync(app.conn, app.now_utc + 120, google=google)
    assert dentist(app)["alert_min"] == minutes, "read back as you set it"


def test_one_on_its_calendars_own_reminders_keeps_the_rest_of_them(app: App) -> None:
    google = reading(app, {"useDefault": True}, defaults=[popup(10), EMAIL])
    assert dentist(app)["alert_min"] == 10
    assert alert(app, google, 30) == [popup(30), EMAIL]


def test_a_save_that_leaves_the_alert_alone_leaves_its_reminders_alone(app: App) -> None:
    google = reading(app, own(popup(10), EMAIL))
    app.do("edit", id=dentist(app)["id"], start="2026-10-20T12:00", end="2026-10-20T13:00")
    write_events(app.conn, app.now_utc, google=google)
    assert "reminders" not in google.patches[-1]


def test_google_takes_five_at_most(app: App) -> None:
    far = [popup(m) for m in (2880, 4320, 5760, 7200)]
    google = reading(app, own(popup(10), *far))
    assert alert(app, google, 30) == [popup(30), *far]
    google = reading(app, None)
    google.calendars_by_id["Classes@group"][0]["reminders"] = own(EMAIL, *far)  # none of them within a day
    assert alert(app, google, 60) == [popup(60), EMAIL, *far[:3]]


def test_an_event_gone_from_google_is_still_made_again(app: App) -> None:
    google = reading(app, own(popup(10)))
    google.calendars_by_id["Classes@group"].clear()
    app.do("edit", id=dentist(app)["id"], alert_min=30)
    write_events(app.conn, app.now_utc, google=google)
    (its,) = google.calendars_by_id["Classes@group"]
    assert its["reminders"]["overrides"] == [popup(30)]
