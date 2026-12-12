"""Writes tests/phone/repeats.json: repeats as calendars keep them, the parts the phone gets for each
(`core/repeats.for_phone`), and the times each falls on, day by day, as `dateutil` expands it. The phone's drawing
(iPhone/Sources/Repeats.swift) is held to it by iPhone/Tests; tests/phone/test_repeats.py checks it's current.

    PYTHONPATH=src:. uv run python -m tests.phone.repeats
"""

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from friday.core import repeats

TZ = "America/New_York"
FILE = Path(__file__).with_name("repeats.json")
# a fall and a winter a year on (the clocks change in both), a June, and a winter ten years on
SPANS = (("2027-10-15", "2028-03-31"), ("2028-06-01", "2028-06-12"), ("2035-01-01", "2035-02-28"))
CASES: list[dict[str, Any]] = [
    {"name": "a club on Tuesdays and Thursdays", "rule": "FREQ=WEEKLY;BYDAY=TU,TH", "start": "2026-09-01T19:00",
     "minutes": 120},
    {"name": "every other Monday", "rule": "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO", "start": "2026-09-07T10:00",
     "minutes": 60},
    {"name": "every other weekend, weeks from Sunday", "rule": "FREQ=WEEKLY;INTERVAL=2;BYDAY=SA,SU;WKST=SU",
     "start": "2026-09-05T09:00", "minutes": 90},
    {"name": "every other weekend, weeks from Monday", "rule": "FREQ=WEEKLY;INTERVAL=2;BYDAY=SA,SU;WKST=MO",
     "start": "2026-09-05T09:00", "minutes": 90},
    {"name": "the 15th", "rule": "FREQ=MONTHLY;BYMONTHDAY=15", "start": "2026-09-15T12:00", "minutes": 30},
    {"name": "the 31st, in months that have one", "rule": "FREQ=MONTHLY", "start": "2026-08-31T08:00", "minutes": 15},
    {"name": "the second Tuesday", "rule": "FREQ=MONTHLY;BYDAY=2TU", "start": "2026-09-08T18:30", "minutes": 60},
    {"name": "the last Friday", "rule": "FREQ=MONTHLY;BYDAY=-1FR", "start": "2026-09-25T17:00", "minutes": 120},
    {"name": "a month's last day", "rule": "FREQ=MONTHLY;BYMONTHDAY=-1", "start": "2026-09-30T23:00", "minutes": 30},
    {"name": "every Monday of every other month", "rule": "FREQ=MONTHLY;INTERVAL=2;BYDAY=MO",
     "start": "2026-09-07T07:00",
     "minutes": 30},
    {"name": "a birthday", "rule": "FREQ=YEARLY", "start": "2000-03-14T00:00", "minutes": 1440, "all_day": True},
    {"name": "the 29th of February", "rule": "FREQ=YEARLY", "start": "2024-02-29T00:00", "minutes": 1440,
     "all_day": True},
    {"name": "Thanksgiving", "rule": "FREQ=YEARLY;BYMONTH=11;BYDAY=4TH", "start": "2026-11-26T00:00", "minutes": 1440,
     "all_day": True},
    {"name": "a long weekend away each June", "rule": "FREQ=YEARLY", "start": "2027-06-04T00:00", "minutes": 4320,
     "all_day": True},
    {"name": "every third day", "rule": "FREQ=DAILY;INTERVAL=3", "start": "2026-09-01T06:30", "minutes": 45},
    {"name": "weekdays", "rule": "FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR", "start": "2026-09-01T08:00", "minutes": 30},
    {"name": "Wednesdays until spring", "rule": "FREQ=WEEKLY;BYDAY=WE;UNTIL=20280301", "start": "2026-09-02T16:00",
     "minutes": 60},
    {"name": "Wednesdays until a UTC time", "rule": "FREQ=WEEKLY;BYDAY=WE;UNTIL=20280301T045959Z",
     "start": "2026-09-02T16:00", "minutes": 60},
    {"name": "sixty Fridays", "rule": "FREQ=WEEKLY;BYDAY=FR;COUNT=60", "start": "2026-09-04T15:00", "minutes": 60},
    {"name": "Thursdays, two taken out", "rule": "FREQ=WEEKLY;BYDAY=TH", "start": "2026-09-03T11:00",
     "minutes": 50,
     "except": ["2027-11-25T11:00", "2028-01-06T11:00"]},
]  # fmt: skip


def days(first: str, last: str) -> list[str]:
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return [(start + timedelta(days=n)).isoformat() for n in range((end - start).days + 1)]


def case(spec: dict[str, Any]) -> dict[str, Any]:
    parts = repeats.parse(spec["rule"])
    gone = set(spec.get("except", []))
    after = "2027-10-15T00:00"  # what the calendar was read to: drawn from here
    on: dict[str, list[str]] = {}
    for first, last in SPANS:
        for day in days(first, last):
            nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
            on[day] = repeats.times(parts, spec["start"], TZ, max(after, f"{day}T00:00"), f"{nxt}T00:00", gone)
    return {
        "name": spec["name"], "rule": spec["rule"], "start": spec["start"], "minutes": spec["minutes"],
        "all_day": spec.get("all_day", False), "except": sorted(gone), "after": after,
        "repeat": repeats.for_phone(spec["rule"], spec["start"], TZ), "starts": on,
    }  # fmt: skip


def made() -> dict[str, Any]:
    return {"tz": TZ, "cases": [case(c) for c in CASES]}


if __name__ == "__main__":
    FILE.write_text(json.dumps(made(), indent=1, sort_keys=True) + "\n")
    print(f"wrote {FILE}")
