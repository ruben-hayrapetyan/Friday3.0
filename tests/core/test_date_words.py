"""Dates Friday writes for you are in US order (13 Dec, the user chose "Thursday, Nov 12"): the month before the day,
a comma after the weekday, and a time after a comma; within the week ahead a day is its weekday alone, as before.
Glass box: core/dates.py's helpers; black box: the sentences that use them. (No sentence of the server's says a year;
the web's monthDay does, web/src/lib/format.test.ts.)"""

import json
from datetime import date, datetime

from friday.commands.inbox import event_words
from friday.commands.reviews import back_on
from friday.core.dates import day_words, moment_words, month_day
from friday.core.time import clock_set
from friday.planner.views import day_name, few_days

THURSDAY = date(2026, 11, 12)


def test_a_day_has_its_month_first_and_a_comma_after_its_weekday() -> None:
    assert day_words(THURSDAY) == "Thu, Nov 12"
    assert day_words(date(2026, 11, 6)) == "Fri, Nov 6"  # no leading zero
    assert month_day(date(2026, 11, 6)) == "Nov 6"


def test_a_time_follows_the_date_after_a_comma_on_your_clock() -> None:
    assert moment_words(datetime(2026, 11, 6, 17, 0)) == "Fri, Nov 6, 5pm"
    assert moment_words(datetime(2026, 11, 6, 14, 30)) == "Fri, Nov 6, 2:30pm"
    with clock_set("24h"):
        assert moment_words(datetime(2026, 11, 6, 17, 0)) == "Fri, Nov 6, 17:00"


def test_within_the_week_a_day_is_its_weekday_alone_and_further_off_its_date_in_us_order() -> None:
    assert day_name(date(2026, 11, 17), THURSDAY) == "Tue"
    assert day_name(date(2026, 11, 18), THURSDAY) == "Wed"  # six days on: still the week
    assert day_name(date(2026, 11, 19), THURSDAY) == "Thu, Nov 19"  # seven: the date
    assert few_days([date(2026, 11, 13), date(2026, 11, 20)], THURSDAY) == "Fri and Fri, Nov 20"
    assert back_on(date(2026, 11, 14), THURSDAY) == "Sunday"
    assert back_on(date(2026, 11, 20), THURSDAY) == "Sat, Nov 21"


def test_a_calendar_event_in_the_inbox_says_its_days_in_us_order() -> None:
    timed = json.dumps({"summary": "Talk", "start": {"dateTime": "2026-12-13T09:00:00+00:00"},
                        "end": {"dateTime": "2026-12-14T10:30:00+00:00"}})  # fmt: skip
    assert event_words(timed, "UTC") == "Talk\nSun, Dec 13, 9am – Mon, Dec 14, 10:30am"
