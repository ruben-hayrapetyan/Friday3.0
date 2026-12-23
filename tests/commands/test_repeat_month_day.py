"""An event on one of the Mac's calendars made to repeat by the day of the month repeats from that day.

23 Dec, the audit: "every month 15" for an event on the 20th was taken, and the calendar and Friday then disagreed on
its days. It's refused as a weekday that isn't the event's own is: move it first."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import calendar, events, mac_event, post

WRITABLE = calendar("home", "Home", writable=True)


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    post(app, [WRITABLE], [mac_event("rent@1", "home", "Rent", "2026-10-20T10:00", "2026-10-20T11:00")])
    return app


def test_a_month_day_that_isnt_the_events_is_refused_and_its_own_is_taken(app: App) -> None:
    rent = events(app)["Rent"]["id"]
    with pytest.raises(FieldError, match="Rent is on the 20th: repeat it from there, or move it first"):
        app.do("repeat", id=rent, every="month 15")
    assert app.do("mac_writes") == []
    app.do("repeat", id=rent, every="month 20")
    (job,) = app.do("mac_writes")
    assert (job["op"], job["rule"]) == ("repeat", "FREQ=MONTHLY;BYMONTHDAY=20")


@pytest.mark.parametrize("start, own", [("2026-10-21T10:00", "21st"), ("2026-10-22T10:00", "22nd"),
                                        ("2026-10-23T10:00", "23rd"), ("2026-10-31T10:00", "31st")])  # fmt: skip
def test_the_day_is_said_as_its_said(app: App, start: str, own: str) -> None:
    post(app, [WRITABLE], [mac_event("gym@1", "home", "Gym", start, start.replace("10:00", "11:00"))], 5)
    with pytest.raises(FieldError, match=f"Gym is on the {own}"):
        app.do("repeat", id=events(app)["Gym"]["id"], every="month 15")
