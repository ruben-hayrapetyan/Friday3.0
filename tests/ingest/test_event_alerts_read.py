"""An event's alert as its calendar has it (21 Dec, approved: UI/goals-4-2/notifications.html, "one from your calendars
keeps the alert it has there"): a calendar file's alarm (VALARM), a Google event's reminder or its calendar's default
one. Minutes before the event starts; none is no alert, said, so Friday doesn't give it its own 10 minutes.
"""

from typing import Any

from friday.ingest import ics
from friday.sync import gcal

TZ = "America/New_York"
READ = ics.reading(r"^(due|deadline)[: ]", r"\bexam\b", r"\blecture\b", kind="Event")


def feed(alarm: str = "", when: str = "DTSTART:20261023T210000Z\r\nDTEND:20261023T220000Z\r\n") -> ics.Found:
    text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:a\r\nSUMMARY:Dentist\r\n" + when + alarm
            + "END:VEVENT\r\nEND:VCALENDAR\r\n")  # fmt: skip
    (found,) = ics.parse_feed(text, TZ, READ)
    return found


def alarm(trigger: str) -> str:
    return f"BEGIN:VALARM\r\nACTION:DISPLAY\r\nDESCRIPTION:Reminder\r\nTRIGGER{trigger}\r\nEND:VALARM\r\n"


# a calendar file


def test_a_calendar_files_event_brings_its_alarm() -> None:
    found = feed(alarm(":-PT15M"))
    assert found.event.alert_min == 15
    assert found.proposals[0].input["alert_min"] == 15


def test_one_with_no_alarm_says_none() -> None:
    found = feed()
    assert found.event.alert_min is None
    assert "alert_min" in found.proposals[0].input and found.proposals[0].input["alert_min"] is None


def test_at_its_start_and_at_a_set_moment() -> None:
    assert feed(alarm(":PT0S")).event.alert_min == 0
    assert feed(alarm(";VALUE=DATE-TIME:20261023T205000Z")).event.alert_min == 10  # 4:50pm for 5pm


def test_an_all_day_ones_alarm_counts_from_its_midnight() -> None:
    day = "DTSTART;VALUE=DATE:20261023\r\nDTEND;VALUE=DATE:20261024\r\n"
    assert feed(alarm(":-PT15H"), when=day).event.alert_min == 15 * 60  # the day before at 9am


def test_an_all_day_ones_alarm_on_the_day_is_at_its_hour() -> None:
    """24 Dec, the audit: 9am on the day read "On the day at 12am", as on the Mac until 23 Dec; and one at a moment
    counted from midnight in UTC, hours off from yours."""
    day = "DTSTART;VALUE=DATE:20261023\r\nDTEND;VALUE=DATE:20261024\r\n"
    assert feed(alarm(":PT9H"), when=day).event.alert_min == -9 * 60
    assert feed(alarm(":-PT15H") + alarm(":PT9H"), when=day).event.alert_min == -9 * 60  # the nearest it
    assert feed(alarm(":PT30H"), when=day).event.alert_min == 1 - 24 * 60  # as late as Friday says one
    assert feed(alarm(";VALUE=DATE-TIME:20261023T130000Z"), when=day).event.alert_min == -9 * 60  # 9am in New York
    assert feed(alarm(";VALUE=DATE-TIME:20261022T130000Z"), when=day).event.alert_min == 15 * 60


def test_a_moment_counts_from_the_start_on_your_clock() -> None:
    mine = "DTSTART:20261023T170000\r\nDTEND:20261023T180000\r\n"  # 5pm, in no zone
    assert feed(alarm(";VALUE=DATE-TIME:20261023T205000Z"), when=mine).event.alert_min == 10
    assert feed(alarm(";VALUE=DATE-TIME:20261023T165000"), when=mine).event.alert_min == 10
    day = "DTSTART;VALUE=DATE:20261023\r\nDTEND;VALUE=DATE:20261024\r\n"
    assert feed(alarm(";VALUE=DATE-TIME:20261023T090000"), when=day).event.alert_min == -9 * 60


def test_a_timed_ones_is_never_after_it_starts() -> None:
    assert feed(alarm(":PT10M")).event.alert_min == 0
    assert feed(alarm(";VALUE=DATE-TIME:20261023T213000Z")).event.alert_min == 0


def test_of_two_alarms_the_one_nearest_the_event() -> None:
    assert feed(alarm(":-PT10M") + alarm(":-P1D")).event.alert_min == 10
    assert feed(alarm(":-P1D") + alarm(":-PT10M")).event.alert_min == 10


# Google


def google(reminders: dict[str, Any] | None, default: int | None = None) -> ics.Found:
    event: dict[str, Any] = {"id": "g1", "summary": "Dentist", "start": {"dateTime": "2026-10-23T17:00:00-04:00"},
                             "end": {"dateTime": "2026-10-23T18:00:00-04:00"}}  # fmt: skip
    if reminders is not None:
        event["reminders"] = reminders
    found = ics.google_event(event, TZ, READ, default_alert=default)
    assert found is not None
    return found


def test_a_google_events_own_reminder() -> None:
    found = google(
        {"useDefault": False, "overrides": [{"method": "popup", "minutes": 30}, {"method": "email", "minutes": 60}]}
    )
    assert found.event.alert_min == 30 and found.proposals[0].input["alert_min"] == 30


def test_of_two_the_one_nearest_the_event() -> None:
    reminders = {
        "useDefault": False,
        "overrides": [{"method": "popup", "minutes": 1440}, {"method": "popup", "minutes": 10}],
    }
    assert google(reminders).event.alert_min == 10


def test_its_calendars_default_one_unless_it_has_none() -> None:
    assert google({"useDefault": True}, default=10).event.alert_min == 10
    assert google(None, default=15).event.alert_min == 15  # no say: the calendar's
    assert google({"useDefault": False}, default=10).event.alert_min is None  # its own: none
    assert google({"useDefault": True}).event.alert_min is None  # a calendar with no default


def test_an_alert_changed_in_google_isnt_a_change_to_ask_about() -> None:
    """Its alert is kept quietly as Google says it (suggesting.keep_alerts), never an Inbox question."""
    assert (
        google({"useDefault": False, "overrides": [{"method": "popup", "minutes": 30}]}).content_hash
        == google({"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]}).content_hash
    )


class Calendars:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items

    def list(self, **_: Any) -> "Calendars":
        return self

    def execute(self) -> dict[str, Any]:
        return {"items": self.items}


class Service:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items

    def calendarList(self) -> Calendars:  # noqa: N802 (Google's name)
        return Calendars(self.items)


def test_a_google_calendars_default_alert() -> None:
    reminders = [{"method": "email", "minutes": 60}, {"method": "popup", "minutes": 10}]
    listed = gcal.calendars(Service([{"id": "a", "summary": "Cornell", "defaultReminders": reminders},
                                     {"id": "b", "summary": "Birthdays"}]))  # fmt: skip
    assert [c["alert"] for c in listed] == [10, None]
