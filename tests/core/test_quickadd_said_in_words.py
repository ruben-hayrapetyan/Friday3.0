"""What a typed line means, said the ways people say it (the audit, 23 Dec): a time range in words, a time already
gone, tonight's small hours, a due in two parts, a due that repeats, numbers that aren't dates, a day of the month, and
"mon-fri" with a time. What Friday can't be sure of stays in the title: nothing typed is silently dropped."""

from datetime import datetime

import pytest

from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import parse

WEDNESDAY = datetime(2026, 12, 23, 15, 0)
AREAS = ["CS 1110"]


def quick(text: str, now: datetime = WEDNESDAY, areas: list[str] = AREAS) -> dict:
    return parse(text, now, areas=areas, presets=DEFAULT_PRESETS).fields


def times(text: str, now: datetime = WEDNESDAY) -> tuple[str, str | None, str | None]:
    fields = quick(text, now)
    return fields["title"], fields.get("start_local"), fields.get("end_local")


def due(text: str, now: datetime = WEDNESDAY) -> tuple[str, str | None]:
    fields = quick(text, now)
    assert "start_local" not in fields, fields
    return fields["title"], fields.get("due_local")


# "meeting tomorrow 3pm to 4pm" was "meeting to", today at 4pm: only a dash, "from" or "between" made a range
THREE_TO_FOUR = [
    "3pm to 4pm", "3 to 4pm", "3pm - 4pm", "3 - 4pm", "3pm-4pm", "3-4pm", "3pm till 4pm", "3pm until 4pm",
    "3PM To 4PM", "15:00 to 16:00", "15:00-16:00", "3:00 to 4:00", "3pm – 4pm", "3–4pm", "3pm- 4pm", "3pm -4pm",
]  # fmt: skip


@pytest.mark.parametrize("said", THREE_TO_FOUR)
@pytest.mark.parametrize(
    "line", ["meeting tomorrow {}", "meeting {} tomorrow", "tomorrow {} meeting", "{} meeting tomorrow",
             "meeting tomorrow at {}", "meeting at {} tomorrow", "meeting tomorrow from {}", "meeting from {} tomorrow",
             "meeting 12/24 {}", "meeting thu {}"]
)  # fmt: skip
def test_a_time_range_is_one_time_however_its_said(said: str, line: str) -> None:
    assert times(line.format(said)) == ("meeting", "2026-12-24T15:00", "2026-12-24T16:00")


@pytest.mark.parametrize(
    ("said", "start", "end"),
    [
        ("9am to noon", "24T09:00", "24T12:00"),
        ("noon to 1pm", "24T12:00", "24T13:00"),
        ("noon-1pm", "24T12:00", "24T13:00"),
        ("11 to 1pm", "24T11:00", "24T13:00"),
        ("10:30 to 11:45am", "24T10:30", "24T11:45"),
        ("6:15 to 7:30", "24T18:15", "24T19:30"),
        ("3 to 4:30", "24T15:00", "24T16:30"),
        ("9pm to midnight", "24T21:00", "25T00:00"),  # 23 Dec, two fixes became one: midnight itself, not 11:59pm
        ("11pm to 1am", "24T23:00", "25T01:00"),  # past midnight: the end is the next day's
        ("11pm-1am", "24T23:00", "25T01:00"),
        ("between 3 and 4pm", "24T15:00", "24T16:00"),
        ("between 3pm and 4pm", "24T15:00", "24T16:00"),
        ("between 11pm and 1am", "24T23:00", "25T01:00"),
    ],
)
def test_ranges_of_other_hours(said: str, start: str, end: str) -> None:
    assert times(f"party tomorrow {said}") == ("party", f"2026-12-{start}", f"2026-12-{end}")


@pytest.mark.parametrize(
    ("text", "title", "start"),
    [
        ("flight fri 3pm sat 5pm", "flight sat 5pm", "2026-12-25T15:00"),
        ("call mom tomorrow 3pm 4pm", "call mom 4pm", "2026-12-24T15:00"),
        ("call mom at 5pm at 6pm", "call mom at 6pm", "2026-12-23T17:00"),
        ("flight fri 3pm sat", "flight sat", "2026-12-25T15:00"),
    ],
)
def test_a_second_time_stays_in_the_title_and_never_replaces_the_first(text: str, title: str, start: str) -> None:
    assert times(text)[:2] == (title, start)


@pytest.mark.parametrize("text", ["read 3 to 4 chapters", "work 9 to 5", "road to nowhere", "ratio 2 to 1"])
def test_to_between_other_words_is_only_a_word(text: str) -> None:
    fields = quick(text)
    assert fields["title"] == text and not {"start_local", "due_local"} & set(fields)


# "party tonight 1am" was 1am this morning, 19 hours ago
MONDAY_8PM = datetime(2026, 10, 19, 20, 0)
TUESDAY_1AM = datetime(2026, 10, 20, 1, 0)


@pytest.mark.parametrize(
    ("text", "now", "start"),
    [
        ("party tonight 1am", MONDAY_8PM, "2026-10-20T01:00"),
        ("party tonight at 12:30am", MONDAY_8PM, "2026-10-20T00:30"),
        ("party 1am tonight", MONDAY_8PM, "2026-10-20T01:00"),
        ("Party Tonight 1AM", MONDAY_8PM, "2026-10-20T01:00"),
        ("party tonight@1am", MONDAY_8PM, "2026-10-20T01:00"),
        ("tonight 1am party", MONDAY_8PM, "2026-10-20T01:00"),
        ("party tonight from 1am to 3am", MONDAY_8PM, "2026-10-20T01:00"),
        ("party 1am-3am tonight", MONDAY_8PM, "2026-10-20T01:00"),
        ("party tonight 1:00am", MONDAY_8PM, "2026-10-20T01:00"),
        ("party tonight 01:00", MONDAY_8PM, "2026-10-20T01:00"),
        ("party tonight 11pm to 1am", MONDAY_8PM, "2026-10-19T23:00"),
        ("party tonight 9pm", MONDAY_8PM, "2026-10-19T21:00"),
        ("party today 1am", MONDAY_8PM, "2026-10-19T01:00"),  # "today" is said of what happened too: as before
        ("party tonight 2am", TUESDAY_1AM, "2026-10-20T02:00"),
        ("party tonight 9pm", TUESDAY_1AM, "2026-10-20T21:00"),  # after midnight, tonight is the one to come
    ],
)
def test_tonights_small_hours_are_after_midnight(text: str, now: datetime, start: str) -> None:
    title, begins, ends = times(text, now)
    assert (title.lower(), begins) == ("party", start) and ends > begins


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("essay due tonight 12:30am", "2026-10-20T00:30"),
        ("essay due tonight at 12:30am", "2026-10-20T00:30"),
        ("essay due 12:30am tonight", "2026-10-20T00:30"),
        ("essay due tonight by 1am", "2026-10-20T01:00"),
        ("essay due tonight 11pm", "2026-10-19T23:00"),
        ("essay due tonight", "2026-10-19T23:59"),
    ],
)
def test_a_due_tonight_after_midnight(text: str, read: str) -> None:
    assert due(text, MONDAY_8PM) == ("essay", read)


# "call mom wed 2pm", said that Wednesday at 3pm, was an hour ago; "essay due 2pm" was late as it was added
@pytest.mark.parametrize(
    ("text", "start"),
    [
        ("call mom wed 2pm", "2026-12-30T14:00"),
        ("call mom wed 2pm 30m", "2026-12-30T14:00"),
        ("call mom Wednesday 2PM", "2026-12-30T14:00"),
        ("call mom 2pm wed", "2026-12-30T14:00"),
        ("call mom wed at 14:00", "2026-12-30T14:00"),
        ("call mom at wed 2pm", "2026-12-30T14:00"),
        ("call mom wed@2pm", "2026-12-30T14:00"),
        ("call mom wed 1pm to 2pm", "2026-12-30T13:00"),
        ("call mom on wed from 1pm to 2pm", "2026-12-30T13:00"),
        ("call mom wed 5pm", "2026-12-23T17:00"),
        ("call mom wed 2-4pm", "2026-12-23T14:00"),  # it's on now
        ("call mom 2pm", "2026-12-23T14:00"),  # a time alone may be what you did: written down as said
        ("call mom today 2pm", "2026-12-23T14:00"),
        ("call mom next wed 2pm", "2026-12-30T14:00"),
    ],
)
def test_a_weekday_whose_time_has_gone_is_next_weeks(text: str, start: str) -> None:
    assert times(text)[:2] == ("call mom", start)


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("essay due 2pm", "2026-12-24T14:00"),
        ("essay by 2pm", "2026-12-24T14:00"),
        ("essay due at 14:00", "2026-12-24T14:00"),
        ("essay due 5pm", "2026-12-23T17:00"),
        ("essay due today 2pm", "2026-12-23T14:00"),  # today was said
        ("essay due 2pm today", "2026-12-23T14:00"),
        ("essay due wed 2pm", "2026-12-30T14:00"),
        ("essay due wed 5pm", "2026-12-23T17:00"),
    ],
)
def test_a_due_time_already_gone_is_the_next_one(text: str, read: str) -> None:
    assert due(text) == ("essay", read)


# "essay due fri by 5pm" was due today at 5pm
@pytest.mark.parametrize("time", ["5pm", "5PM", "17:00", "5:00pm"])
@pytest.mark.parametrize(
    "line",
    ["essay due fri by {}", "essay by fri by {}", "essay fri by {}", "essay by {} due fri", "essay due {} by fri",
     "essay by {} fri", "essay due on fri by {}", "essay due friday ~2h by {}", "essay by {} ~2h fri",
     "due fri essay by {}", "essay due 12/25 by {}", "Essay Due Fri By {}"],
)  # fmt: skip
def test_a_due_in_two_parts_is_one_due(line: str, time: str) -> None:
    title, read = due(line.format(time))
    assert (title.lower(), read) == ("essay", "2026-12-25T17:00")


@pytest.mark.parametrize("said", ["due on fri", "due by fri", "due on friday", "by fri", "due fri"])
def test_a_little_word_after_due_isnt_the_title(said: str) -> None:
    assert due(f"essay {said}") == ("essay", "2026-12-25T23:59")


# "pset due every friday 5pm" was an hour's event called "pset due"
@pytest.mark.parametrize(
    ("said", "rule", "clock"),
    [
        ("due every friday 5pm", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("due every friday at 5pm", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("due every fri by 17:00", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("Due Every Friday 5PM", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("every friday due 5pm", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("due 5pm every friday", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("by 5pm every friday", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("due every friday", "FREQ=WEEKLY;BYDAY=FR", "23:59"),
        ("due fridays 5pm", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("due on fridays at 5pm", "FREQ=WEEKLY;BYDAY=FR", "17:00"),
        ("due every mon and wed 9pm", "FREQ=WEEKLY;BYDAY=MO,WE", "21:00"),
        ("due mon wed fri 9pm", "FREQ=WEEKLY;BYDAY=MO,WE,FR", "21:00"),
        ("due every day 9pm", "FREQ=DAILY", "21:00"),
        ("due daily 9pm", "FREQ=DAILY", "21:00"),
        ("due daily at 2pm", "FREQ=DAILY", "14:00"),
        ("due every other friday 5pm", "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR", "17:00"),
        ("due every month on the 1st", "FREQ=MONTHLY;BYMONTHDAY=1", "23:59"),
        ("due on the 1st of every month", "FREQ=MONTHLY;BYMONTHDAY=1", "23:59"),
    ],
)
def test_a_due_that_repeats_is_work_not_an_event(said: str, rule: str, clock: str) -> None:
    fields = quick(f"pset {said}")
    assert (fields["title"], fields.get("rrule"), fields["preset"]) == ("pset", rule, "Assignment")
    assert "start_local" not in fields and fields["due_local"][11:] == clock
    # each time's due is that long after its day's start, so on its own day
    begins, first = datetime.fromisoformat(fields["dtstart_local"]), datetime.fromisoformat(fields["due_local"])
    assert begins <= first and first.date() == begins.date() and first >= WEDNESDAY


# "solve 3-4 problems" was due March 4, its numbers gone (only in winter: past 90 days off it was left alone)
@pytest.mark.parametrize(
    "text",
    ["write 2-3 pages", "2-3 page essay", "solve 3-4 problems", "read 1-2 chapters", "do 10-12 more problems",
     "write 2–3 paragraphs", "run 3-4 miles", "invite 2-3 people", "Solve 3-4 Problems", "watch 1-2 videos",
     "read 2-3 short chapters", "stretch 2-3 times", "back in 2-3 hours", "read 1/2 chapters"],
)  # fmt: skip
def test_numbers_of_things_are_not_a_date(text: str) -> None:
    fields = quick(text)
    assert (fields["title"], fields.get("due_local")) == (text, None)
    assert quick(f"{text} due fri")["title"] == text and quick(f"{text} due fri")["due_local"] == "2026-12-25T23:59"


@pytest.mark.parametrize(
    ("text", "title", "read"),
    [
        ("groceries 1-2", "groceries", "2027-01-02T23:59"),
        ("essay due 1-2", "essay", "2027-01-02T23:59"),
        ("1-2 groceries", "groceries", "2027-01-02T23:59"),
        ("essay due 1-2 3 pages", "essay 3 pages", "2027-01-02T23:59"),
    ],
)
def test_a_date_with_a_dash_is_still_a_date(text: str, title: str, read: str) -> None:
    assert due(text) == (title, read)


@pytest.mark.parametrize(
    ("said", "low", "high"),
    [("2-3 hours", 8, 12), ("2-3 hrs", 8, 12), ("2–3 hours", 8, 12), ("30-45 min", 2, 3), ("30-45 minutes", 2, 3),
     ("1-2 Hours", 4, 8), ("2-3h", 8, 12)],
)  # fmt: skip
def test_a_length_between_two_numbers_with_its_unit_a_word_away(said: str, low: int, high: int) -> None:
    fields = quick(f"study {said}")
    assert (fields["title"], fields["min_units"], fields["max_units"]) == ("study", low, high)
    assert "due_local" not in fields


# "rent every month on the 1st" repeated on the day it was typed
@pytest.mark.parametrize(
    ("said", "rule"),
    [
        ("every month on the 1st", "BYMONTHDAY=1"),
        ("every month on 1st", "BYMONTHDAY=1"),
        ("every month the 1st", "BYMONTHDAY=1"),
        ("Every Month On The 1st", "BYMONTHDAY=1"),
        ("every month 1", "BYMONTHDAY=1"),
        ("every month on the 15", "BYMONTHDAY=15"),
        ("monthly on the 1st", "BYMONTHDAY=1"),
        ("every 1st", "BYMONTHDAY=1"),
        ("every 1st of the month", "BYMONTHDAY=1"),
        ("on the 1st of every month", "BYMONTHDAY=1"),
        ("on the 1st of each month", "BYMONTHDAY=1"),
        ("on the first of every month", "BYMONTHDAY=1"),
        ("every month on the 1st and 15th", "BYMONTHDAY=1,15"),
        ("every month on the last day", "BYMONTHDAY=-1"),
        ("monthly on the last day of the month", "BYMONTHDAY=-1"),
        ("every month on the first monday", "BYDAY=1MO"),
        ("every month on the last friday", "BYDAY=-1FR"),
        ("on the first monday of every month", "BYDAY=1MO"),
    ],
)
def test_a_repeat_on_a_day_of_the_month(said: str, rule: str) -> None:
    fields = quick(f"rent {said}")
    assert (fields["title"], fields.get("rrule")) == ("rent", f"FREQ=MONTHLY;{rule}")


@pytest.mark.parametrize(
    ("text", "title", "rule"),
    [
        ("rent every month", "rent", "FREQ=MONTHLY"),
        ("review every month on zoom", "review on zoom", "FREQ=MONTHLY"),
        ("every other tuesday trash", "trash", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU"),
        ("be on the 1st team", "be on the 1st team", None),
        ("read the 1st chapter", "read the 1st chapter", None),
    ],
)
def test_words_near_a_day_of_the_month(text: str, title: str, rule: str | None) -> None:
    fields = quick(text)
    assert (fields["title"], fields.get("rrule")) == (title, rule)


# "gym mon-fri 7am" was one event, this morning
WEEKDAYS = "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"


@pytest.mark.parametrize(
    "said",
    ["mon-fri 7am", "7am mon-fri", "every mon-fri 7am", "mon to fri 7am", "monday through friday 7am",
     "monday thru friday at 7am", "monday-friday 7:00am", "Mon-Fri 7AM", "mon–fri 07:00", "every mon to fri 7am",
     "every monday through friday at 7am", "7am every mon-fri", "7am to 8am mon-fri", "from mon to fri 7am",
     "weekly mon-fri 7am"],
)  # fmt: skip
def test_days_from_one_to_another_with_a_time_repeat(said: str) -> None:
    fields = quick(f"gym {said}")
    assert (fields["title"], fields.get("rrule")) == ("gym", WEEKDAYS)
    assert fields["start_local"][11:] == "07:00" and fields["end_local"][11:] == "08:00"
    assert not {"release_local", "due_local"} & set(fields)


@pytest.mark.parametrize(
    ("text", "rule", "start", "end"),
    [
        ("work mon-fri 9-5pm", WEEKDAYS, "09:00", "17:00"),
        ("run sat-sun 8am", "FREQ=WEEKLY;BYDAY=SA,SU", "08:00", "09:00"),
        ("shift fri-mon 9am", "FREQ=WEEKLY;BYDAY=FR,SA,SU,MO", "09:00", "10:00"),
        ("class every mon-wed,fri 9am", "FREQ=WEEKLY;BYDAY=MO,TU,WE,FR", "09:00", "10:00"),
    ],
)
def test_other_days_and_hours_from_one_to_another(text: str, rule: str, start: str, end: str) -> None:
    fields = quick(text)
    assert (fields["rrule"], fields["start_local"][11:], fields["end_local"][11:]) == (rule, start, end)
    assert fields["title"] == text.split()[0]


@pytest.mark.parametrize("said", ["sat-sun", "sat to sun", "saturday through sunday", "from sat to sun"])
def test_days_from_one_to_another_with_no_time_are_when_it_may_be_done(said: str) -> None:
    fields = quick(f"store run {said} ~2h")
    assert (fields["title"], fields["release_local"], fields["due_local"]) == (
        "store run", "2026-12-26T04:00", "2026-12-27T23:59")  # fmt: skip
    assert "rrule" not in fields


def test_every_mon_fri_with_no_time_repeats_those_days() -> None:
    fields = quick("stretch every mon-fri")
    assert (fields["title"], fields["rrule"]) == ("stretch", WEEKDAYS)
    assert "due_local" not in fields and "release_local" not in fields


def test_a_repeat_until_a_day_is_not_days_from_one_to_another() -> None:
    assert quick("stretch every mon until fri")["rrule"].startswith("FREQ=WEEKLY;BYDAY=MO;UNTIL=20261225")


# "lab #3" made a tag called "3", a new one each week
@pytest.mark.parametrize("text", ["lab #3", "Quiz #3", "homework #5", "problems #3-5", "bring +1"])
def test_a_number_sign_and_a_number_is_a_number(text: str) -> None:
    fields = quick(f"{text} due fri")
    assert fields["title"] == text and not {"area", "tags"} & set(fields)


def test_a_tag_you_named_a_number_is_still_a_tag() -> None:
    assert quick("lab #3", areas=["3"]) | {} == quick("lab #3", areas=["3"])
    assert quick("lab #3", areas=["3"])["area"] == "3" and quick("lab #cs1110")["area"] == "CS 1110"


# ordinary words were taken for settings: "background check form" ran by itself, called "check form"
@pytest.mark.parametrize(
    "text",
    ["background check form", "split bill with Sam", "Split the rent", "read the daily news", "write my weekly report",
     "plan a monthly budget", "register for SAT", "SAT prep"],
)  # fmt: skip
def test_a_setting_word_in_a_sentence_is_only_a_word(text: str) -> None:
    fields = quick(text)
    assert fields["title"] == text and not {"background", "shape", "rrule", "due_local"} & set(fields)


@pytest.mark.parametrize(
    ("text", "title", "name", "value"),
    [
        ("laundry background", "laundry", "background", True),
        ("laundry background ~2h", "laundry", "background", True),
        ("thesis notes split", "thesis notes", "shape", "split"),
        ("thesis notes split due fri", "thesis notes", "shape", "split"),
        ("split ~3h thesis notes", "thesis notes", "shape", "split"),
        ("daily standup 9am", "standup", "rrule", "FREQ=DAILY"),
        ("stretch daily", "stretch", "rrule", "FREQ=DAILY"),
        ("essay due SAT", "essay", "due_local", "2026-12-26T23:59"),
        ("call mom SAT 3pm", "call mom", "start_local", "2026-12-26T15:00"),
        ("CALL MOM SAT", "CALL MOM", "due_local", "2026-12-26T23:59"),
        ("groceries on SAT", "groceries", "due_local", "2026-12-26T23:59"),
        ("groceries Sat", "groceries", "due_local", "2026-12-26T23:59"),
    ],
)
def test_a_setting_word_beside_the_others_is_a_setting(text: str, title: str, name: str, value: object) -> None:
    fields = quick(text)
    assert (fields["title"], fields.get(name)) == (title, value)


# Two fixes of the same day became one reader (23 Dec): what one read is read where the other reads it too
@pytest.mark.parametrize(
    ("text", "title", "read"),
    [
        ("shift between 3 PM and 4 p.m. fri", "shift",
         {"start_local": "2026-12-25T15:00", "end_local": "2026-12-25T16:00"}),
        ("shift 10 PM to 1 AM fri", "shift", {"start_local": "2026-12-25T22:00", "end_local": "2026-12-26T01:00"}),
        ("essay due 5 PM fri", "essay", {"due_local": "2026-12-25T17:00"}),
        ("essay due by 11:59 fri", "essay", {"due_local": "2026-12-25T23:59"}),
        ("essay due every fri 11:59", "essay", {"rrule": "FREQ=WEEKLY;BYDAY=FR", "due_local": "2026-12-23T23:59"}),
        ("gym mon-fri 7 AM until jan 15th", "gym",
         {"rrule": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;UNTIL=20270115T235959", "start_local": "2026-12-23T07:00"}),
        ("lab tue and thu 3 PM - 4 PM until jan 15", "lab",
         {"rrule": "FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20270115T235959", "end_local": "2026-12-24T16:00"}),
        ("club every other mon-wed, fri 5pm", "club", {"rrule": "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TU,WE,FR"}),
        ("trash every 2nd and 4th tuesday 7am", "trash", {"rrule": "FREQ=MONTHLY;BYDAY=2TU,4TU"}),
        ("dinner with Sam 7:30 to 9:00 fri", "dinner with Sam",
         {"start_local": "2026-12-25T19:30", "end_local": "2026-12-25T21:00"}),
    ],
)  # fmt: skip
def test_what_two_fixes_read_is_read_together(text: str, title: str, read: dict[str, str]) -> None:
    fields = quick(text)
    assert fields["title"] == title and {name: fields.get(name) for name in read} == read


@pytest.mark.parametrize("text", ["essay due every flurbday 5pm", "essay due every flurbday at 5 PM"])
def test_a_due_whose_repeat_isnt_read_is_no_event(text: str) -> None:
    found = parse(text, WEDNESDAY, presets=DEFAULT_PRESETS)
    assert found.fields["title"] == text and not {"start_local", "due_local", "rrule"} & set(found.fields)
    assert found.warnings == ["“every flurbday” isn't a repeat Friday knows, so it won't repeat"]


@pytest.mark.parametrize("text", ["read every fifth chapter", "read every last page", "read every second chapter"])
def test_every_so_many_things_is_no_day_of_the_month(text: str) -> None:
    fields = quick(text)
    assert fields["title"] == text and "rrule" not in fields
