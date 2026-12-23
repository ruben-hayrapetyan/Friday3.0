"""A calendar link's times, however its service writes them (11 Nov, checking the school and shift services' feeds:
their help pages don't say): in UTC (Moodle, Canvas), in a named zone (TZID), or floating (no zone at all, meant as
your own clock): each comes in at the same moment on your clock; a whole day is read as a day."""

from datetime import date

import pytest

from friday.core.recurrence import last_day, occurrences
from friday.core.time import parse_local
from friday.ingest.ics import local, parse_feed, reading

TZ = "America/New_York"


def test_utc_named_zone_floating_and_whole_day_times_land_on_your_clock() -> None:
    from icalendar import Calendar

    feed = Calendar.from_ical(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
        "BEGIN:VEVENT\r\nUID:a\r\nDTSTART:20261023T210000Z\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:b\r\nDTSTART;TZID=America/Chicago:20261023T160000\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:c\r\nDTSTART:20261023T170000\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:d\r\nDTSTART;VALUE=DATE:20261023\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    starts = {str(e["UID"]): local(e.decoded("DTSTART"), TZ) for e in feed.walk("VEVENT")}
    assert starts["a"] == starts["b"] == starts["c"] == "2026-10-23T17:00", starts
    assert starts["d"] is None  # a whole day isn't a time: read as a day, by whole_days


def test_an_event_with_no_length_or_ending_before_it_starts_is_friday_s_smallest_block() -> None:
    """11 Nov: an event in a Family calendar (read as events) was refused, "end_utc: must be after the start"; such
    a moment comes in as fifteen minutes from its start. A calendar read by the rules still takes one as a due."""
    from friday.ingest.ics import classify, reading

    events = reading(r"\bdue\b", r"\bexam\b", r"\blecture\b", kind="Event")
    for end in ("2026-10-23T17:00", "2026-10-23T16:00"):
        (p,) = classify("Pick up Ani", "2026-10-23T17:00", end, None, None, events)
        assert (p.input["start"], p.input["end"]) == ("2026-10-23T17:00", "2026-10-23T17:15"), p.input
    rules = reading(r"\bdue\b", r"\bexam\b", r"\blecture\b")
    (due,) = classify("Problem set 5", "2026-10-23T23:59", "2026-10-23T23:59", None, None, rules)
    assert due.input == {"title": "Problem set 5", "preset": "Assignment", "due": "2026-10-23T23:59"}


# 23 Dec, the audit: a feed writes a repeat's end in UTC. The end of 10 Dec in New York is 11 Dec there, so a class on
# Fridays had one more, on a day it doesn't meet, and in Tokyo the last one, on the morning of the 10th, was lost.


@pytest.mark.parametrize(
    ("tz", "until", "at", "last"),
    [
        ("America/New_York", "20261211T045959Z", "10:00", "2026-12-09"),  # the end of 10 Dec, a Thursday
        ("America/New_York", "20261211T150000Z", "10:00", "2026-12-11"),  # as Canvas writes it: the last one's start
        ("Asia/Tokyo", "20261208T230000Z", "08:00", "2026-12-09"),  # 9 Dec, 8am
        ("Europe/Vienna", "20261211T225959Z", "10:00", "2026-12-11"),
        ("America/New_York", "20261210", "10:00", "2026-12-09"),  # a date alone
    ],
)
def test_a_repeats_end_in_utc_is_the_day_it_is_on_your_clock(tz: str, until: str, at: str, last: str) -> None:
    rule = f"FREQ=WEEKLY;UNTIL={until};BYDAY=MO,WE,FR"
    feed = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:c\r\nSUMMARY:MATH 1920 Lecture\r\n"
        f"DTSTART;TZID={tz}:20261019T{at.replace(':', '')}00\r\nDTEND;TZID={tz}:20261019T{at[:2]}5000\r\n"
        f"RRULE:{rule}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    ((found,),) = [f.proposals for f in parse_feed(feed, tz, reading(r"\bdue\b", r"\bexam\b", r"\blecture\b"))]
    kept = found.input["every"].removeprefix("rrule:")
    first = parse_local(f"2026-10-19T{at}")
    times = occurrences(kept, first, first, parse_local("2027-01-01T00:00"))
    assert times[-1].date().isoformat() == last
    assert last_day(kept, first) in (times[-1].date(), date(2026, 12, 10))
