"""A repeat on a day some months don't have (24 Dec, the user's answer: "Every month on the 31st" was simply skipped in
the shorter months): Friday's own to-dos and routines take the shorter month's last day (`SKIP=BACKWARD`, as the
calendar standard, RFC 7529, calls it) and go back to their own day after. A calendar's events still pass such a month
over, as Google does."""

from datetime import date, datetime

import pytest

from friday.core.recurrence import (
    day_due_on,
    describe,
    is_valid_rule,
    last_day,
    next_occurrence,
    occurrences,
    on_last_days,
    rule_days,
)


def days(rule: str, start: datetime, until: datetime) -> list[str]:
    return [f"{t:%m-%d}" for t in occurrences(rule, start, start, until)]


@pytest.mark.parametrize(
    ("rule", "start", "expected"),
    [
        ("FREQ=MONTHLY;BYMONTHDAY=31", "2026-10-31", "10-31 11-30 12-31 01-31 02-28 03-31 04-30 05-31"),
        ("FREQ=MONTHLY;BYMONTHDAY=30", "2026-10-30", "10-30 11-30 12-30 01-30 02-28 03-30 04-30 05-30"),
        ("FREQ=MONTHLY;BYMONTHDAY=29", "2026-10-29", "10-29 11-29 12-29 01-29 02-28 03-29 04-29 05-29"),
        ("FREQ=MONTHLY", "2026-10-31", "10-31 11-30 12-31 01-31 02-28 03-31 04-30 05-31"),  # its start says the day
        ("FREQ=MONTHLY", "2026-10-28", "10-28 11-28 12-28 01-28 02-28 03-28 04-28 05-28"),
        ("FREQ=MONTHLY;BYMONTHDAY=1,31", "2027-02-01", "02-01 02-28 03-01 03-31 04-01 04-30 05-01 05-31"),
        ("FREQ=MONTHLY;BYMONTHDAY=30,31", "2027-01-30", "01-30 01-31 02-28 03-30 03-31 04-30 05-30 05-31"),  # once
        ("FREQ=MONTHLY;BYMONTHDAY=28,30", "2027-01-28", "01-28 01-30 02-28 03-28 03-30 04-28 04-30 05-28 05-30"),
        ("FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=31", "2026-12-31", "12-31 02-28 04-30"),
        ("FREQ=MONTHLY;BYMONTHDAY=31;COUNT=4", "2026-12-31", "12-31 01-31 02-28 03-31"),  # four times, not two
        ("FREQ=MONTHLY;BYMONTHDAY=31;UNTIL=20270228T235959", "2026-12-31", "12-31 01-31 02-28"),
        ("FREQ=MONTHLY;BYMONTHDAY=31;EXDATE=20270228T040000", "2026-12-31", "12-31 01-31 03-31 04-30 05-31"),
        ("FREQ=MONTHLY;BYMONTHDAY=-1", "2026-12-31", "12-31 01-31 02-28 03-31 04-30 05-31"),
        ("FREQ=MONTHLY;BYDAY=5FR", "2027-01-29", "01-29 04-30"),  # a fifth Friday is no day of the month: as before
        ("FREQ=WEEKLY;BYDAY=SU", "2027-05-02", "05-02 05-09 05-16 05-23 05-30"),
    ],
)  # fmt: skip
def test_a_shorter_month_has_it_on_its_last_day(rule: str, start: str, expected: str) -> None:
    began = datetime.fromisoformat(f"{start}T04:00")
    assert days(on_last_days(rule), began, datetime(2027, 6, 1)) == expected.split()


def test_a_leap_february_has_its_29th() -> None:
    for rule in ("FREQ=MONTHLY;BYMONTHDAY=29", "FREQ=MONTHLY;BYMONTHDAY=30"):
        began = datetime(2028, 1, int(rule[-2:]), 4)
        assert days(on_last_days(rule), began, datetime(2028, 3, 1))[-1] == "02-29"


@pytest.mark.parametrize("rule", ["FREQ=YEARLY", "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29"])
def test_a_29th_of_february_is_the_28th_in_other_years(rule: str) -> None:
    began = datetime(2028, 2, 29, 4)
    found = occurrences(on_last_days(rule), began, began, datetime(2033, 1, 1))
    assert [t.date().isoformat() for t in found] == [
        "2028-02-29",
        "2029-02-28",
        "2030-02-28",
        "2031-02-28",
        "2032-02-29",
    ]


@pytest.mark.parametrize("rule", ["FREQ=MONTHLY;BYMONTHDAY=31", "FREQ=MONTHLY"])
def test_an_event_still_passes_a_shorter_month_over(rule: str) -> None:
    assert days(rule, datetime(2026, 12, 31, 9), datetime(2027, 6, 1)) == ["12-31", "01-31", "03-31", "05-31"]


@pytest.mark.parametrize("rule", ["FREQ=MONTHLY;BYMONTHDAY=31", "FREQ=MONTHLY"])
def test_the_one_after_a_shorter_months_is_on_its_own_day_again(rule: str) -> None:
    began, own = datetime(2026, 12, 31, 4), on_last_days(rule)
    assert next_occurrence(own, began, datetime(2027, 1, 31, 4)) == datetime(2027, 2, 28, 4)
    assert next_occurrence(own, began, datetime(2027, 2, 28, 4)) == datetime(2027, 3, 31, 4)


def test_one_that_starts_on_a_shorter_months_day_keeps_the_day_it_was_on() -> None:
    """Changed from February on, the later part starts on 28 Feb: without its day it stayed on the 28th for good."""
    kept = on_last_days("FREQ=MONTHLY", own_day=31)
    assert days(kept, datetime(2027, 2, 28, 4), datetime(2027, 6, 1)) == ["02-28", "03-31", "04-30", "05-31"]
    yearly = on_last_days("FREQ=YEARLY", own_day=29)
    assert next_occurrence(yearly, datetime(2031, 2, 28, 4), datetime(2031, 3, 1)) == datetime(2032, 2, 29, 4)


def test_the_days_and_the_end_it_has_agree() -> None:
    rule, began = on_last_days("FREQ=MONTHLY;BYMONTHDAY=31"), datetime(2026, 12, 31, 4)
    assert rule_days(rule, date(2027, 2, 1), date(2027, 3, 31)) == [date(2027, 2, 28), date(2027, 3, 31)]
    assert day_due_on(rule, date(2027, 3, 2)) == date(2027, 2, 28)
    assert last_day(f"{rule};COUNT=3", began) == date(2027, 2, 28)


def test_it_is_said() -> None:
    assert describe(on_last_days("FREQ=MONTHLY;BYMONTHDAY=31")) == "Monthly on the 31st, or a shorter month's last day"
    assert describe(on_last_days("FREQ=MONTHLY;BYMONTHDAY=1,30;COUNT=3")) == (
        "Monthly on the 1st and 30th, or a shorter month's last day, 3 times"
    )
    for rule in ("FREQ=MONTHLY;BYMONTHDAY=28", "FREQ=MONTHLY;BYMONTHDAY=-1", "FREQ=MONTHLY", "FREQ=MONTHLY;BYDAY=2TU"):
        assert describe(on_last_days(rule)) == describe(rule)
    assert describe("FREQ=MONTHLY;BYMONTHDAY=31") == "Monthly on the 31st"  # an event's


def test_a_rule_with_its_own_day_kept_is_a_rule() -> None:
    assert is_valid_rule("FREQ=MONTHLY;X-DAY=31") and not is_valid_rule("FREQ=MONTHLY;X-DAY=X")
    assert describe("FREQ=MONTHLY;X-DAY=31") == "Monthly"
