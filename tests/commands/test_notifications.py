"""What the Mac and each iPhone tell you (21 Dec, approved: UI/goals-4-2/notifications.html; the user then chose "Only
Friday's own"): an event kept only in Friday alerts as its Alert says; one on a calendar alerts from that calendar's
own app (Friday keeps its alert in step there), so never twice. And what's waiting in the Inbox, each thing once:
the devices keep what they told, so the server says what's waiting and whether the Inbox switch is on.

Black box: Monday 19 Oct 2026, 9am in New York.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.commands.helpers import App, new_app

HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def told(app: App) -> dict[str, Any]:
    return app.do("notifications")


def alerts(app: App) -> dict[str, dict[str, Any]]:
    return {a["title"]: a for a in told(app)["events"]}


def test_an_event_kept_in_friday_alerts_when_its_alert_says(app: App) -> None:
    made = app.do("add", title="Advisor meeting", when="fixed", start="2026-10-19T15:00", end="2026-10-19T15:30")[
        "item"
    ]
    (alert,) = told(app)["events"]
    assert alert["id"] == made["id"] and alert["title"] == "Advisor meeting" and alert["start"] == "2026-10-19T15:00"
    assert datetime.fromisoformat(alert["at"]) == datetime.fromisoformat("2026-10-19T14:50:00-04:00")


def test_an_all_day_one_the_day_before_at_9am_and_one_at_its_start(app: App) -> None:
    app.do("add", title="Remy's Birthday", when="fixed", start="2026-10-22T00:00", end="2026-10-23T00:00")
    app.do("add", title="Gym", when="fixed", start="2026-10-20T07:00", end="2026-10-20T08:00", alert_min=0)
    said = alerts(app)
    assert datetime.fromisoformat(said["Remy's Birthday"]["at"]) == datetime.fromisoformat("2026-10-21T09:00:00-04:00")
    assert said["Remy's Birthday"]["all_day"] is True
    assert datetime.fromisoformat(said["Gym"]["at"]) == datetime.fromisoformat("2026-10-20T07:00:00-04:00")


def test_none_without_an_alert_past_its_alert_or_deleted(app: App) -> None:
    app.do("add", title="Quiet one", when="fixed", start="2026-10-19T15:00", end="2026-10-19T16:00", alert_min=None)
    app.do("add", title="Soon", when="fixed", start="2026-10-19T09:05", end="2026-10-19T09:30")  # its alert was 8:55
    gone = app.do("add", title="Called off", when="fixed", start="2026-10-20T10:00", end="2026-10-20T11:00")["item"]
    app.do("drop", id=gone["id"])
    assert told(app)["events"] == []


def test_one_on_a_calendar_alerts_from_its_own_app_not_friday(app: App) -> None:
    from friday.commands.fetching import read_mac  # noqa: PLC0415
    from friday.planner.store import load_settings  # noqa: PLC0415

    event = {"id": "DENTIST@1", "calendar": "home", "title": "Dentist", "start": "2026-10-20T10:00:00-04:00",
             "end": "2026-10-20T11:00:00-04:00", "alert_min": 15}  # fmt: skip
    app.do("mac_sync", calendars=[HOME], events=[event], since="2026-10-18T00:00:00-04:00",
           until="2026-12-01T00:00:00-05:00")  # fmt: skip
    read_mac(app.conn, load_settings(app.conn, 1), app.now_utc, 1)
    assert any(r["title"] == "Dentist" and r["alert_min"] == 15 for r in app.table("items"))
    assert "Dentist" not in alerts(app)


def reading(app: App, alert: int | None, minutes: int = 0) -> None:
    """The Mac's Work calendar, which takes no changes from Friday, read with its one event at this alert."""
    from friday.commands.fetching import read_mac  # noqa: PLC0415
    from friday.planner.store import load_settings  # noqa: PLC0415

    work = HOME | {"id": "work", "name": "Work", "writable": False}
    event = {"id": "STANDUP", "calendar": "work", "title": "Standup", "start": "2026-10-20T10:00:00-04:00",
             "end": "2026-10-20T10:15:00-04:00", "alert_min": alert}  # fmt: skip
    app.do("mac_sync", calendars=[work], events=[event], since="2026-10-18T00:00:00-04:00",
           until="2026-12-01T00:00:00-05:00")  # fmt: skip
    read_mac(app.conn, load_settings(app.conn, 1), app.now_utc + minutes, 1)


@pytest.mark.parametrize("own", [15, None])
def test_an_alert_set_here_on_a_calendar_friday_doesnt_save_to_is_fridays_to_ring(app: App, own: int | None) -> None:
    """23 Dec, the last audit: the event's panel took the alert, its calendar never heard of it, and nothing rang."""
    reading(app, own)
    (standup,) = [i for i in app.table("items") if i["title"] == "Standup"]
    assert "Standup" not in alerts(app)  # its own rings from its calendar's app
    app.do("edit", id=standup["id"], alert_min=60)
    said = alerts(app)["Standup"]
    assert datetime.fromisoformat(said["at"]) == datetime.fromisoformat("2026-10-20T09:00:00-04:00")
    reading(app, own, 1)  # read again: still yours
    assert "Standup" in alerts(app)
    app.do("edit", id=standup["id"], alert_min=own)  # back to its calendar's: that app's again, never twice
    assert "Standup" not in alerts(app)
    app.do("edit", id=standup["id"], alert_min=60)
    reading(app, 30, 2)  # changed on its calendar since: followed, and rung there
    assert "Standup" not in alerts(app)


def test_one_youre_not_going_to_doesnt_alert(app: App) -> None:
    """23 Dec, the last audit: an event you skipped still rang."""
    made = app.do("add", title="Salsa", when="fixed", start="2026-10-20T15:00", end="2026-10-20T16:00")["item"]
    app.do("event_choice", id=made["id"], choice="skip")
    assert "Salsa" not in alerts(app)
    app.do("event_choice", id=made["id"], choice="through")  # worked through, it's still on: it alerts
    assert "Salsa" in alerts(app)
    app.do("event_choice", id=made["id"], choice="going")
    assert "Salsa" in alerts(app)


def test_a_repeat_a_break_pauses_doesnt_alert_on_its_days(app: App) -> None:
    app.do("add", title="Lecture", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:15", every="day",
           alert_min=15)  # fmt: skip
    made = app.do("vacation_add", name="Fall break", start="2026-10-21", end="2026-10-23")["vacation"]
    days = [a["start"][:10] for a in told(app)["events"] if a["title"] == "Lecture"]
    assert days[:2] == ["2026-10-20", "2026-10-24"]
    app.do("vacation_delete", id=made["id"])
    assert "2026-10-22" in [a["start"][:10] for a in told(app)["events"]]


def test_every_time_of_a_repeat_within_the_next_two_weeks(app: App) -> None:
    app.do("add", title="Lecture", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:15", every="week",
           alert_min=15)  # fmt: skip
    times = [a["start"] for a in told(app)["events"] if a["title"] == "Lecture"]
    assert times == ["2026-10-20T14:00", "2026-10-27T14:00"]  # the third, 3 Nov, is past the two weeks


def test_nearest_first(app: App) -> None:
    app.do("add", title="Later", when="fixed", start="2026-10-23T15:00", end="2026-10-23T16:00")
    app.do("add", title="Sooner", when="fixed", start="2026-10-20T15:00", end="2026-10-20T16:00")
    assert [a["title"] for a in told(app)["events"]] == ["Sooner", "Later"]


def test_after_a_move_to_another_zone_an_event_alerts_at_its_own_moment(app: App) -> None:
    """C87: an event keeps its real moment when you move; its alert is that moment less its minutes, said with the
    new zone's offset."""
    app.do("add", title="Advisor call", when="fixed", start="2026-10-20T15:00", end="2026-10-20T15:30")
    time = app.do("settings")["time"]
    app.do("settings_set", key="time", value={**time, "timezone": "Europe/Vienna"})
    (alert,) = told(app)["events"]
    assert alert["start"] == "2026-10-20T21:00"  # Vienna's clock
    at = datetime.fromisoformat(alert["at"])
    assert at == datetime.fromisoformat("2026-10-20T14:50:00-04:00") and at.utcoffset().total_seconds() == 2 * 3600


def test_the_inbox_says_whats_waiting_and_whether_to_tell(app: App) -> None:
    said = told(app)
    assert said["inbox"] is True and said["waiting"] == [] and said["clock"] == "12h"  # the banners' times
    app.conn.execute(
        "INSERT INTO suggestions (user_id, command, input, status, created_utc) VALUES "
        "(1, 'add', '{\"title\": \"Problem set 6\"}', 'pending', '2026-10-19T13:00Z')"
    )
    (waiting,) = told(app)["waiting"]
    assert waiting["title"] == "Problem set 6" and waiting["key"].startswith("suggestion:")
    app.do("settings_set", key="notify", value={**app.do("settings")["notify"], "inbox": False})
    said = told(app)
    assert said["inbox"] is False and len(said["waiting"]) == 1  # still said: the devices keep it as seen, not told


def test_the_phones_snapshot_carries_the_same(app: App) -> None:
    app.do("add", title="Advisor meeting", when="fixed", start="2026-10-19T15:00", end="2026-10-19T15:30")
    assert app.do("phone_snapshot")["notifications"] == told(app)
