"""Lines as people write them (23 Dec, the audit): "3 PM", "10pm-1am", "jan 5th", "due 11:59", an end said after the
time. Each was left in the title, the to-do or event landing at another time with nothing said. Now: Monday 19 Oct
2026, 9am."""

from datetime import datetime

import pytest

from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import ParseResult, format_line, parse
from friday.core.time import clock_set

NOW = datetime(2026, 10, 19, 9, 0)


def read(text: str, now: datetime = NOW) -> ParseResult:
    return parse(text, now, presets=DEFAULT_PRESETS)


def event(text: str) -> tuple[str, str | None, str | None]:
    f = read(text).fields
    return f["title"], f.get("start_local"), f.get("end_local")


# A time with a space before am or pm, or dots in it.


@pytest.mark.parametrize("time", ["3 PM", "3 pm", "3 p.m.", "3p.m.", "3:00 PM", "3 PM,"])
def test_a_time_with_a_space_is_a_time(time: str) -> None:
    assert event(f"call mom fri {time} 30m") == ("call mom", "2026-10-23T15:00", "2026-10-23T15:30")
    assert read(f"essay due fri at {time}").fields["due_local"] == "2026-10-23T15:00"


@pytest.mark.parametrize("time", ["3-4 PM", "3 pm - 4 pm", "3 to 4 PM", "3 pm to 4 pm", "3–4pm"])
def test_and_a_range_of_them(time: str) -> None:
    said = f"from {time}" if " to " in time else time
    assert event(f"study group fri {said}") == ("study group", "2026-10-23T15:00", "2026-10-23T16:00")


@pytest.mark.parametrize("text", ["read 13 pm reports", "buy 2 amps", "watch 12 Angry Men", "tell Sam I am late"])
def test_other_numbers_stay_in_the_title(text: str) -> None:
    fields = read(text).fields
    assert fields["title"] == text and "start_local" not in fields and "due_local" not in fields


# Over midnight, and noon and midnight in a range.


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("party from 9pm to 12am", "2026-10-19T21:00", "2026-10-20T00:00"),
        ("party 10pm-1am", "2026-10-19T22:00", "2026-10-20T01:00"),
        ("party 10-2am", "2026-10-19T22:00", "2026-10-20T02:00"),
        ("party 11-12am", "2026-10-19T23:00", "2026-10-20T00:00"),
        ("party 22:00-06:00", "2026-10-19T22:00", "2026-10-20T06:00"),
        ("party 22:00-6:00", "2026-10-19T22:00", "2026-10-20T06:00"),
        ("party 23:30-1:15", "2026-10-19T23:30", "2026-10-20T01:15"),
        ("party 9pm-midnight", "2026-10-19T21:00", "2026-10-20T00:00"),
        ("party from midnight to 2am", "2026-10-20T00:00", "2026-10-20T02:00"),
        ("party from noon to 1pm", "2026-10-19T12:00", "2026-10-19T13:00"),
        ("party 11-noon", "2026-10-19T11:00", "2026-10-19T12:00"),
        ("party noon-1:30", "2026-10-19T12:00", "2026-10-19T13:30"),
    ],
)
def test_a_range_over_midnight_or_with_noon(text: str, start: str, end: str) -> None:
    assert event(text) == ("party", start, end)
    day = event(f"{text} sat")
    assert day[0] == "party" and day[1] == f"2026-10-24{start[10:]}"  # its day after it, as with any range
    assert datetime.fromisoformat(day[2] or "") - datetime.fromisoformat(day[1] or "") == datetime.fromisoformat(
        end
    ) - datetime.fromisoformat(start)


@pytest.mark.parametrize("text", ["call 5pm-3pm", "call 10am-2am", "call 5pm-noon", "problems 10-20", "call 2:00-1:00"])
def test_a_range_that_makes_no_sense_isnt_most_of_a_day(text: str) -> None:
    assert "start_local" not in read(text).fields


# Due at 11:59, as assignment pages write it.


@pytest.mark.parametrize("text", ["HW 3 due tomorrow 11:59", "HW 3 due 11:59 tomorrow", "HW 3 due tue at 11:59"])
def test_due_at_1159_is_the_end_of_the_day(text: str) -> None:
    fields = read(text).fields
    assert (fields["title"], fields["due_local"]) == ("HW 3", "2026-10-20T23:59")
    assert read(format_line(fields)).fields["due_local"] == "2026-10-20T23:59"
    with clock_set("24h"):  # where 11:59 is before noon, as written
        assert read(text).fields["due_local"] == "2026-10-20T11:59"


def test_1159am_and_an_event_then_are_as_typed() -> None:
    assert read("HW 3 due tue 11:59am").fields["due_local"] == "2026-10-20T11:59"
    assert event("call tue 11:59 5m")[1] == "2026-10-20T11:59"
    morning = read("HW 3 due tue 11:59am").fields
    assert read(format_line(morning)).fields["due_local"] == "2026-10-20T11:59"


# Dates after "due", as they're said.


@pytest.mark.parametrize(
    ("said", "due"),
    [
        ("jan 5th 5pm", "2027-01-05T17:00"),
        ("nov 3rd", "2026-11-03T23:59"),
        ("november 1st,", "2026-11-01T23:59"),
        ("sept 5", "2027-09-05T23:59"),
        ("this friday", "2026-10-23T23:59"),
        ("friday,", "2026-10-23T23:59"),
        ("friday 5pm.", "2026-10-23T17:00"),
        ("eod", "2026-10-19T23:59"),
    ],
)
def test_a_due_as_its_said(said: str, due: str) -> None:
    fields = read(f"essay due {said} ~2h").fields
    assert (fields["title"], fields["due_local"], fields["duration_units"]) == ("essay", due, 8)
    assert "start_local" not in fields


def test_a_length_after_a_comma() -> None:
    fields = read("essay due friday, 2h").fields
    assert (fields["title"], fields["due_local"], fields["duration_units"]) == ("essay", "2026-10-23T23:59", 8)


def test_a_due_friday_cant_read_never_makes_an_event() -> None:
    found = read("essay due flurbday 5pm")
    assert "start_local" not in found.fields and found.fields["title"] == "essay due flurbday 5pm"
    assert found.warnings == ["“flurbday” isn't a day Friday knows, so it has no due"]
    assert "start_local" not in read("essay due flurbday at 5pm").fields
    # words that have "due" in them for another reason stay as they were
    assert event("due diligence call fri 3pm") == ("due diligence call", "2026-10-23T15:00", "2026-10-23T16:00")
    assert event("review due items fri 3pm") == ("review due items", "2026-10-23T15:00", "2026-10-23T16:00")


@pytest.mark.parametrize("text", ["essay due in 9999999 days", "essay +9999999d", "essay due in 9999999999 hours"])
def test_a_huge_count_of_days_is_no_date(text: str) -> None:
    assert "due_local" not in read(text).fields


def test_feb_29_in_the_year_before_a_leap_year() -> None:
    before = datetime(2027, 10, 1, 9, 0)
    assert read("leap party feb 29 3pm", before).fields["start_local"] == "2028-02-29T15:00"
    assert read("leap party 2/29 3pm", before).fields["start_local"] == "2028-02-29T15:00"
    assert "due_local" not in read("oct 32", before).fields
    # 23 Dec, asked for after the audit: the next one there is, not none ("party feb 29 7pm" was today at 7pm)
    assert read("party feb 29").fields["due_local"] == "2028-02-29T23:59"


# Dinner is in the evening.


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("dinner with Sam fri 7:30", "start_local 2026-10-23T19:30", "end_local 2026-10-23T20:30"),
        ("dinner 7:00-9:00 fri", "release_local 2026-10-23T19:00", "due_local 2026-10-23T21:00"),
        ("supper from 8:00 to 9:30 fri", "release_local 2026-10-23T20:00", "due_local 2026-10-23T21:30"),
        ("dinner with Sam fri 07:30", "start_local 2026-10-23T07:30", "end_local 2026-10-23T08:30"),
        ("dinner with Sam fri 7:30am", "start_local 2026-10-23T07:30", "end_local 2026-10-23T08:30"),
        ("dinner with Sam fri 6:15", "start_local 2026-10-23T18:15", "end_local 2026-10-23T19:15"),
        ("breakfast with Sam fri 7:30", "start_local 2026-10-23T07:30", "end_local 2026-10-23T08:30"),
    ],
)
def test_dinner_at_half_past_seven(text: str, start: str, end: str) -> None:
    fields = read(text).fields
    for said in (start, end):
        name, value = said.split()
        assert fields[name] == value
    assert parse(format_line(fields), NOW, presets=DEFAULT_PRESETS).fields == fields


# Repeats: an end after the time, a day of the month, several days every other week.


@pytest.mark.parametrize(
    ("text", "title", "rule", "first"),
    [
        ("chess every wed 7pm-9pm until dec 10", "chess", "FREQ=WEEKLY;BYDAY=WE;UNTIL=20261210T235959", "2026-10-21"),
        ("chess every other wed 7pm-9pm until dec 10", "chess",
         "FREQ=WEEKLY;INTERVAL=2;BYDAY=WE;UNTIL=20261210T235959", "2026-10-21"),
        ("chess every wed until dec 10 7pm-9pm", "chess", "FREQ=WEEKLY;BYDAY=WE;UNTIL=20261210T235959", "2026-10-21"),
        ("laundry every week ~1h until dec 10", "laundry", "FREQ=WEEKLY;UNTIL=20261210T235959", "2026-10-19"),
        ("gym mondays 7am until dec 10th", "gym", "FREQ=WEEKLY;BYDAY=MO;UNTIL=20261210T235959", "2026-10-19"),
        ("rent every month on the 1st 10m", "rent", "FREQ=MONTHLY;BYMONTHDAY=1", "2026-10-19"),
        ("rent every month on 15th", "rent", "FREQ=MONTHLY;BYMONTHDAY=15", "2026-10-19"),
        ("rent every month 1", "rent", "FREQ=MONTHLY;BYMONTHDAY=1", "2026-10-19"),
        ("pay rent every 1st", "pay rent", "FREQ=MONTHLY;BYMONTHDAY=1", "2026-10-19"),
        ("gym every other tue and thu ~1h", "gym", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH", "2026-10-20"),
        ("gym every 2w tue thu ~1h", "gym", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH", "2026-10-20"),
        ("gym every other tue, thu ~1h", "gym", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH", "2026-10-20"),
        ("gym every 2 weeks on tue and thu ~1h", "gym", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH", "2026-10-20"),
        ("gym every monday, wednesday and friday", "gym", "FREQ=WEEKLY;BYDAY=MO,WE,FR", "2026-10-19"),
        ("standup every tue, thu 9am-9:15am", "standup", "FREQ=WEEKLY;BYDAY=TU,TH", "2026-10-20"),
        ("gym every weekend ~1h", "gym", "FREQ=WEEKLY;BYDAY=SA,SU", "2026-10-19"),
        ("piano lesson every 2nd tuesday 5pm-6pm", "piano lesson", "FREQ=MONTHLY;BYDAY=2TU", "2026-11-10"),
        ("piano lesson every second tuesday 5pm-6pm", "piano lesson", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU", "2026-10-20"),
        ("pay rent every 1st of the month", "pay rent", "FREQ=MONTHLY;BYMONTHDAY=1", "2026-10-19"),
        ("payday every 1st and 15th", "payday", "FREQ=MONTHLY;BYMONTHDAY=1,15", "2026-10-19"),
        ("seminar every 2nd and 4th tuesday 5pm", "seminar", "FREQ=MONTHLY;BYDAY=2TU,4TU", "2026-10-27"),
        ("water plants every 3rd day", "water plants", "FREQ=DAILY;INTERVAL=3", "2026-10-19"),
        ("bins every 2nd week", "bins", "FREQ=WEEKLY;INTERVAL=2", "2026-10-19"),
        ("club every month on the 1st monday 5pm", "club", "FREQ=MONTHLY;BYDAY=1MO", "2026-11-02"),
    ],
)  # fmt: skip
def test_a_repeat_as_its_said(text: str, title: str, rule: str, first: str) -> None:
    found = read(text)
    assert (found.fields["title"], found.fields["rrule"]) == (title, rule)
    assert found.fields["dtstart_local"][:10] == first and "due_local" not in found.fields


def test_a_time_after_until_ends_the_time_not_the_repeat() -> None:
    fields = read("chess every wed from 7pm until 9pm").fields
    assert (fields["rrule"], fields["start_local"][11:], fields["end_local"][11:]) == (
        "FREQ=WEEKLY;BYDAY=WE", "19:00", "21:00")  # fmt: skip


@pytest.mark.parametrize("text", ["gym every blue moon ~1h", "piano every so often"])
def test_a_repeat_friday_doesnt_know_says_it_wont_repeat(text: str) -> None:
    found = read(text)
    word = text.split("every ")[1].split()[0]
    assert "rrule" not in found.fields
    assert found.warnings == [f"“every {word}” isn't a repeat Friday knows, so it won't repeat"]
