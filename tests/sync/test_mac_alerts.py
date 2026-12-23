"""A whole-day event's alert on the day itself, as the Mac's Calendar offers ("On day of event (9 AM)").

23 Dec, the audit: its alarm is after the day's midnight, so it was sent as 0 minutes before, and Friday said "On the
day at 12am". It's sent as it is now: minutes before the start, below 0 after it (-540: 9am on the day)."""

from pathlib import Path

import pytest

from friday.commands.eventwrites import event_body
from friday.planner.store import load_item
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import HOME, calendar, events, mac_event, post, shown

NINE_ON_THE_DAY = -9 * 60


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def fair(alert: int | None) -> dict:
    return {"id": "fair", "calendar": "home", "title": "Career fair", "start": "2026-10-23", "end": "2026-10-24",
            "all_day": True, "alert_min": alert}  # fmt: skip


def test_an_alert_on_the_day_itself_comes_in_as_it_is(app: App) -> None:
    post(app, [HOME], [fair(NINE_ON_THE_DAY)])
    assert shown(app, "Career fair")["alert_min"] == NINE_ON_THE_DAY
    post(app, [HOME], [fair(15 * 60)], minutes_later=5)  # changed there: the day before at 9am
    assert shown(app, "Career fair")["alert_min"] == 15 * 60
    post(app, [HOME], [fair(NINE_ON_THE_DAY)], minutes_later=10)
    assert shown(app, "Career fair")["alert_min"] == NINE_ON_THE_DAY


def test_a_timed_events_alert_is_never_after_its_start(app: App) -> None:
    late = mac_event("l1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00", alert_min=-5)
    post(app, [HOME], [late])
    assert shown(app, "Dentist")["alert_min"] == 0


def test_an_alert_past_its_day_is_refused(app: App) -> None:
    with pytest.raises(ValueError, match="alert_min"):
        post(app, [HOME], [fair(-24 * 60)])


def test_googles_calendar_is_never_sent_one_it_would_refuse(app: App) -> None:
    """Google takes a reminder from 0 minutes before: a whole-day event moved there from the Mac's keeps its day's."""
    post(app, [calendar("home", "Home", writable=True)], [fair(NINE_ON_THE_DAY)])
    item = load_item(app.conn, events(app)["Career fair"]["id"], 1)
    assert item is not None
    assert event_body(item, "America/New_York")["reminders"]["overrides"] == [{"method": "popup", "minutes": 0}]
