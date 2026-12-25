"""Lines the add box read as something else, and saved so (24 Dec, the audit): counts taken for dates, "tonight" at 8
this morning, days as a timetable writes them, a length in words, a weekday of next week, a repeat's end typed before
the repeat. Each is read as meant, or stays in the title. Now: Thursday 24 Dec 2026, 2pm, unless said."""

import re
from datetime import datetime

import pytest

from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import ParseResult, parse

THURSDAY = datetime(2026, 12, 24, 14, 0)
MAY = datetime(2027, 5, 11, 14, 0)


def read(text: str, now: datetime = THURSDAY) -> ParseResult:
    return parse(text, now, areas=["Biology"], presets=DEFAULT_PRESETS)


def quick(text: str, now: datetime = THURSDAY) -> dict:
    return read(text, now).fields


def due(text: str, now: datetime = THURSDAY) -> tuple[str, str | None]:
    fields = quick(text, now)
    assert "start_local" not in fields and "rrule" not in fields, fields
    return fields["title"], fields.get("due_local")


def event(text: str, now: datetime = THURSDAY) -> tuple[str, str | None, str | None]:
    fields = quick(text, now)
    return fields["title"], fields.get("start_local"), fields.get("end_local")


# Numbers of things, not a day of January.


@pytest.mark.parametrize("now", [THURSDAY, MAY])
@pytest.mark.parametrize(
    "text",
    [
        "finish 1/2 of essay",
        "read 2/3 of the book",
        "buy 2-3 lemons",
        "wash 1-2 loads",
        "bake 1/2 loaves",
        "call 10-12 parents",
        "unit 1-3 review",
        "unit 1/2 review",
        "watch season 1-2",
        "part 1/3",
        "module 1/2",
        "read act 1-2",
        "review weeks 1-3",
        "week 1-3 notes",
        "hw 1-3",
        "lab 1-2",
        "problem set 1-2",
        "homework 3-4",
        "read page 1/2",
    ],
)
def test_two_numbers_of_things_stay_in_the_title(text: str, now: datetime) -> None:
    """ "Finish 1/2 of essay" was "finish of essay", due January 2."""
    assert due(text, now) == (text, None)


@pytest.mark.parametrize(
    ("text", "title", "day"),
    [
        ("groceries 1-2", "groceries", "2027-01-02"),
        ("1-2 groceries", "groceries", "2027-01-02"),
        ("return books 1-5", "return books", "2027-01-05"),
        ("dentist 1/4", "dentist", "2027-01-04"),
        ("dentist 1/4 call first", "dentist call first", "2027-01-04"),
        ("essay due 1/2", "essay", "2027-01-02"),
        ("hw due 1-3", "hw", "2027-01-03"),
        ("lab 1/5", "lab", "2027-01-05"),
        ("hw 1-30", "hw", "2027-01-30"),
        ("lab 01-03", "lab", "2027-01-03"),
        ("send 1/15 invoices", "send invoices", "2027-01-15"),
        ("buy 1-2 groceries", "buy groceries", "2027-01-02"),
    ],
)
def test_a_day_is_still_a_day(text: str, title: str, day: str) -> None:
    assert due(text) == (title, f"{day}T23:59")


def test_half_an_essay_in_may_is_not_due_next_january() -> None:
    assert due("finish 1/2 essay", MAY) == ("finish 1/2 essay", None)
    assert due("dentist on 1/4", MAY) == ("dentist", "2028-01-04T23:59")
    assert due("dentist 1/4", MAY) == ("dentist", "2028-01-04T23:59")
    assert event("dentist 1/4 3pm", MAY)[1] == "2028-01-04T15:00"


def test_a_lab_at_a_time_is_on_its_day() -> None:
    assert event("lab 1-2 3pm")[:2] == ("lab", "2027-01-02T15:00")


@pytest.mark.parametrize(
    ("text", "now", "title", "rule", "start"),
    [
        ("lab every thursday 1-4", THURSDAY, "lab", "TH", "2026-12-24T13:00"),
        ("lab 1-4 every thursday", THURSDAY, "lab", "TH", "2026-12-24T13:00"),
        ("choir rehearsal wednesdays 6-8", MAY, "choir rehearsal", "WE", "2027-05-12T18:00"),
    ],
)
def test_two_numbers_beside_a_days_repeat_are_its_hours(
    text: str, now: datetime, title: str, rule: str, start: str
) -> None:
    """ "Lab every thursday 1-4" was due January 4, and "wednesdays 6-8", typed in May, first came in June. The audit
    left them in the title, as which half of the day isn't said; that evening (24 Dec) the user chose to read them as
    "1:00-4:00" is (test_quickadd_hours_and_work.py)."""
    fields = quick(text, now)
    assert (fields["title"], fields["rrule"]) == (title, f"FREQ=WEEKLY;BYDAY={rule}") and "due_local" not in fields
    assert fields["dtstart_local"] == fields["start_local"] == start


@pytest.mark.parametrize("text", ["lab every thursday 1-13", "lab 1-13 every thursday", "review wednesdays 2-1"])
def test_two_that_are_no_hours_are_still_no_day_of_the_month(text: str) -> None:
    fields = quick(text)
    assert re.search(r" \d+-\d+", fields["title"]) and "due_local" not in fields
    assert fields["dtstart_local"] == "2026-12-24T04:00"


@pytest.mark.parametrize("said", ["1-24 every mon,wed", "every mon,wed 02-11", "every thursday 12-25", "2-28 daily",
                                  "every tue and thu 01-04", "mondays 1-31"])  # fmt: skip
def test_two_numbers_that_cant_be_hours_are_still_a_day(said: str) -> None:
    """25 Dec, found by the random lines: since "lab every thursday 1-4", any two numbers beside a repeat stayed in the
    title, dates too."""
    fields = quick(f"essay {said}")
    assert fields["title"] == "essay" and "rrule" in fields
    month, day = re.search(r"(\d+)-(\d+)", said).groups()
    assert fields["due_local"][5:] == f"{int(month):02}-{int(day):02}T23:59"


def test_a_due_said_beside_a_repeat_is_its_due() -> None:
    fields = quick("report every thursday due 1-4")
    assert (fields["title"], fields["due_local"]) == ("report", "2027-01-04T23:59")


@pytest.mark.parametrize("text", ["run on weekdays", "run on weekdays 7am", "run weekdays"])
def test_on_weekdays_leaves_no_on_in_the_title(text: str) -> None:
    fields = quick(text)
    assert (fields["title"], fields["rrule"]) == ("run", "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR")


# Words read as a day, then a due that says another: they're the title's.


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("hw 1-3 due fri", "hw 1-3"),
        ("lab 1-2 due fri", "lab 1-2"),
        ("problem set 1-2 due fri", "problem set 1-2"),
        ("read act 1-2 due fri", "read act 1-2"),
        ("module 1/2 due fri", "module 1/2"),
        ("finish 2/3 of pset due fri", "finish 2/3 of pset"),
        ("form 1/9 due fri", "form 1/9"),
        ("worksheet 1/9 by fri", "worksheet 1/9"),
        ("sat groceries due fri", "sat groceries"),
        ("essay fri by 5pm", "essay"),  # the due's own day
        ("essay fri due friday", "essay"),  # the same day twice
    ],
)
def test_a_due_said_later_gives_the_first_day_back_to_the_title(text: str, title: str) -> None:
    """ "Hw 1-3 due fri" was saved as "hw": which one it was, gone."""
    got, day = due(text)
    assert (got, (day or "")[:10]) == (title, "2026-12-25")


def test_so_does_a_due_that_repeats() -> None:
    fields = quick("form 1/9 due every friday")
    assert (fields["title"], fields["rrule"]) == ("form 1/9", "FREQ=WEEKLY;BYDAY=FR")


# Tonight is the evening.


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("movie tonight 8:00", "2026-12-24T20:00", "2026-12-24T21:00"),
        ("movie tonight at 7:30", "2026-12-24T19:30", "2026-12-24T20:30"),
        ("movie at 7:30 tonight", "2026-12-24T19:30", "2026-12-24T20:30"),
        ("movie tonight@8:00", "2026-12-24T20:00", "2026-12-24T21:00"),
        ("movie tonight 7:30-9:00", "2026-12-24T19:30", "2026-12-24T21:00"),
        ("movie tonight from 7:30 to 9:00", "2026-12-24T19:30", "2026-12-24T21:00"),
        ("movie 8-9:30 tonight", "2026-12-24T20:00", "2026-12-24T21:30"),
        ("movie tonight 11:15", "2026-12-24T23:15", "2026-12-25T00:15"),
        ("party tonight 12:30", "2026-12-25T00:30", "2026-12-25T01:30"),
        ("party tonight 1:30", "2026-12-25T01:30", "2026-12-25T02:30"),
        ("movie tonight with Sam 8:00", "2026-12-24T20:00", "2026-12-24T21:00"),
        # said, or evening already
        ("movie tonight 6:30", "2026-12-24T18:30", "2026-12-24T19:30"),
        ("movie tonight 8:00pm", "2026-12-24T20:00", "2026-12-24T21:00"),
        ("party tonight 01:00", "2026-12-25T01:00", "2026-12-25T02:00"),
        ("movie tonight 20:00", "2026-12-24T20:00", "2026-12-24T21:00"),
        ("movie today 8:00", "2026-12-24T08:00", "2026-12-24T09:00"),
        ("movie tomorrow 8:00", "2026-12-25T08:00", "2026-12-25T09:00"),
    ],
)
def test_tonight_with_no_am_or_pm_is_the_evening(text: str, start: str, end: str) -> None:
    """ "Movie tonight 8:00" was at 8 that morning, over before it was added."""
    got = event(text)
    assert (got[0] in ("movie", "party", "movie with Sam"), *got[1:]) == (True, start, end)


@pytest.mark.parametrize(
    ("text", "at"),
    [
        ("essay due tonight at 8:30", "2026-12-24T20:30"),
        ("essay due 8:30 tonight", "2026-12-24T20:30"),
        ("essay due tonight by 8:30", "2026-12-24T20:30"),
        ("essay due tonight 12:30", "2026-12-25T00:30"),
        ("essay due tonight 11:59", "2026-12-24T23:59"),
        ("essay due tonight", "2026-12-24T23:59"),
        ("essay due tonight 6:30", "2026-12-24T18:30"),
        ("essay due tomorrow 8:30", "2026-12-25T08:30"),
    ],
)
def test_a_due_tonight_too(text: str, at: str) -> None:
    assert due(text) == ("essay", at)


# Days from one to another, after "on" or "due".


@pytest.mark.parametrize("text", ["store run on sat-sun", "store run on sat to sun", "store run sat-sun"])
def test_on_sat_sun_is_this_weekend_not_every_one(text: str) -> None:
    """It repeated every weekend for good."""
    fields = quick(text)
    assert "rrule" not in fields and fields["title"] == "store run"
    assert (fields["release_local"], fields["due_local"]) == ("2026-12-26T04:00", "2026-12-27T23:59")


@pytest.mark.parametrize(
    ("text", "title", "at"),
    [
        ("essay due sat-sun", "essay", "2026-12-27T23:59"),
        ("essay due sat to sun", "essay", "2026-12-27T23:59"),
        ("clean room by sat-sun", "clean room", "2026-12-27T23:59"),
        ("essay due sat-sun 5pm", "essay", "2026-12-27T17:00"),
        ("essay due sat-sun by 5pm", "essay", "2026-12-27T17:00"),
    ],
)
def test_a_due_over_two_days_is_due_at_their_end(text: str, title: str, at: str) -> None:
    assert due(text) == (title, at)
    assert "release_local" not in quick(text)


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("run on sat-sun 8am", "FREQ=WEEKLY;BYDAY=SA,SU"),
        ("club weekly on mon-wed", "FREQ=WEEKLY;BYDAY=MO,TU,WE"),
        ("club on mon-wed weekly", "FREQ=WEEKLY;BYDAY=MO,TU,WE"),
        ("chores every sat-sun", "FREQ=WEEKLY;BYDAY=SA,SU"),
        ("essay due every sat-sun", "FREQ=WEEKLY;BYDAY=SA,SU"),
        ("pset due mon and wed", "FREQ=WEEKLY;BYDAY=MO,WE"),
        ("gym on mon wed", "FREQ=WEEKLY;BYDAY=MO,WE"),
    ],
)
def test_days_that_repeat_still_do(text: str, rule: str) -> None:
    assert quick(text)["rrule"] == rule


# A weekday of next week.


@pytest.mark.parametrize("day", ["next week fri", "next week friday", "next week on fri", "fri next week",
                                 "friday of next week", "next fri"])  # fmt: skip
def test_a_weekday_of_next_week_is_that_day(day: str) -> None:
    """ "Next week fri" was next Monday, called "call bank fri"; "fri next week" was this Friday."""
    assert due(f"call bank {day}") == ("call bank", "2027-01-01T23:59")
    assert due(f"essay due {day}") == ("essay", "2027-01-01T23:59")
    assert due(f"essay due {day} 5pm") == ("essay", "2027-01-01T17:00")
    assert event(f"call bank {day} 3pm")[:2] == ("call bank", "2027-01-01T15:00")


def test_next_week_alone_is_its_monday() -> None:
    assert due("call bank next week") == ("call bank", "2026-12-28T23:59")
    assert due("call bank next week mon") == ("call bank", "2026-12-28T23:59")
    assert due("call bank next week about rent") == ("call bank about rent", "2026-12-28T23:59")


# Days as a timetable writes them.


@pytest.mark.parametrize(
    ("said", "days"),
    [
        ("mwf", "MO,WE,FR"), ("MWF", "MO,WE,FR"), ("m/w/f", "MO,WE,FR"), ("m-w-f", "MO,WE,FR"), ("M W F", "MO,WE,FR"),
        ("mon/wed/fri", "MO,WE,FR"), ("tth", "TU,TH"), ("TTh", "TU,TH"), ("t/th", "TU,TH"), ("tu/th", "TU,TH"),
        ("tuth", "TU,TH"), ("tu th", "TU,TH"), ("T Th", "TU,TH"), ("tue/thu", "TU,TH"), ("tues/thurs", "TU,TH"),
        ("TR", "TU,TH"), ("t/r", "TU,TH"), ("mw", "MO,WE"), ("M/W", "MO,WE"), ("m w", "MO,WE"),
        ("mtwthf", "MO,TU,WE,TH,FR"), ("mtwrf", "MO,TU,WE,TH,FR"), ("m-f", "MO,TU,WE,TH,FR"), ("m-th", "MO,TU,WE,TH"),
    ],
)  # fmt: skip
def test_a_class_on_its_timetable_days_repeats(said: str, days: str) -> None:
    """ "Class mwf 10:10-11:25" was one event, that morning, called "class mwf"."""
    fields = quick(f"class {said} 10:10-11:25")
    assert (fields["title"], fields.get("rrule")) == ("class", f"FREQ=WEEKLY;BYDAY={days}")
    assert fields["start_local"][11:] == "10:10" and fields["start_local"] >= "2026-12-24"
    assert quick(f"class 10:10-11:25 {said}").get("rrule") == f"FREQ=WEEKLY;BYDAY={days}"
    assert quick(f"yoga every {said}").get("rrule") == f"FREQ=WEEKLY;BYDAY={days}"


@pytest.mark.parametrize(
    "text",
    ["store run sat/sun", "watch TR trailer", "mw presentation", "email T R Smith", "MTH 2210 worksheet",
     "lunch w/ Sam", "dinner w friends", "read m/z notes", "plan a/b test", "sort t shirts"],
)  # fmt: skip
def test_letters_that_may_be_other_things_stay_in_the_title(text: str) -> None:
    fields = quick(text)
    assert (fields["title"], fields.get("rrule")) == (text, None)


@pytest.mark.parametrize(
    "text", ["lunch w/ Sam 1pm", "dinner w friends 6pm", "gym mon w/ sam 5pm", "gym mon w sam 5pm", "MTH 2210 lab 3pm"]
)
def test_with_and_a_course_code_are_no_days_beside_a_time_either(text: str) -> None:
    assert "rrule" not in quick(text)


# A length in words.


@pytest.mark.parametrize(
    ("text", "title", "end"),
    [
        ("meeting tomorrow 3pm for 2 hours", "meeting", "17:00"),
        ("meeting tomorrow at 3pm for 1 hour", "meeting", "16:00"),
        ("meeting tomorrow at 3pm for an hour", "meeting", "16:00"),
        ("meeting tomorrow 3pm 2 hours", "meeting", "17:00"),
        ("meeting tomorrow 3pm 90 minutes", "meeting", "16:30"),
        ("meeting tomorrow 3pm for half an hour", "meeting", "15:30"),
        ("meeting tomorrow 3pm for two hours", "meeting", "17:00"),
        ("meeting tomorrow 3pm for 1.5 hours", "meeting", "16:30"),
        ("meeting tomorrow 3pm for 1 hour 30 min", "meeting", "16:30"),
        ("meeting tomorrow 3pm for 1 hour and 30 minutes", "meeting", "16:30"),
        ("meeting tomorrow 3pm for an hour and a half", "meeting", "16:30"),
        ("meeting for 2 hours tomorrow 3pm", "meeting", "17:00"),
        ("meeting for 30 minutes tomorrow 3pm", "meeting", "15:30"),
        ("meeting tomorrow 3pm with Sam for 45 minutes", "meeting with Sam", "15:45"),
        ("meeting tomorrow 3pm for 45m", "meeting", "15:45"),
    ],
)
def test_an_events_length_in_words_is_its_length(text: str, title: str, end: str) -> None:
    """ "Meeting 3pm for 2 hours" was 3 to 4, called "meeting for 2 hours"."""
    result = read(text)
    fields = result.fields
    assert (fields["title"], fields["start_local"][11:], fields["end_local"][11:]) == (title, "15:00", end)
    assert result.warnings == []


@pytest.mark.parametrize(
    ("text", "title", "units"),
    [
        ("study 2 hours", "study", 8),
        ("study for 90 min", "study", 6),
        ("study 90 minutes tomorrow", "study", 6),
        ("read for an hour", "read", 4),
        ("study for one hour due fri", "study", 4),
        ("study 1 hour 15 min", "study", 5),
        ("piano for half an hour every day", "piano", 2),
        ("study math 2 hrs due fri", "study math", 8),
        ("study 2-3 hours", "study", None),
    ],
)
def test_a_to_dos_length_in_words_is_its_length(text: str, title: str, units: int | None) -> None:
    fields = quick(text)
    assert (fields["title"], fields.get("duration_units")) == (title, units)


@pytest.mark.parametrize(
    "text",
    [
        "call back in 2 hours",
        "arrive 30 minutes early",
        "eat 2 hours before the race",
        "take meds 30 min after dinner",
        "study 2 hours a day",
        "sleep at least 8 hours",
        "plan the 2 hour exam",
        "prep for 2 hour exam",
        "write 5 minute speech",
        "log 10 hours of volunteering",
        "read about the last 2 hours",
        "wait an hour",
        "one hour photo",
        "find a man of the hour",
        "run a 5 min mile",
        "run 5 m sprints",
    ],
)
def test_hours_that_say_something_else_stay_in_the_title(text: str) -> None:
    fields = quick(text)
    assert (fields["title"], "duration_units" in fields, "start_local" in fields) == (text, False, False)


# A length typed before its time.


@pytest.mark.parametrize(
    ("text", "end"),
    [
        ("2h meeting tomorrow 3pm", "17:00"),
        ("meeting tomorrow 3pm ~2h", "17:00"),
        ("90m meeting tomorrow 3pm", "16:30"),
        ("meeting ~2h tomorrow 3pm-5pm", None),  # a range you typed is where it fits
    ],
)
def test_a_length_longer_than_the_hour_assumed_is_the_events(text: str, end: str | None) -> None:
    """ "2h meeting tomorrow 3pm" was a two-hour errand to fit between 3 and 4, so it was always late."""
    result = read(text)
    fields = result.fields
    if end is None:
        assert (fields["release_local"][11:], fields["due_local"][11:]) == ("15:00", "17:00")
        return
    assert (fields["start_local"], fields["end_local"]) == ("2026-12-25T15:00", f"2026-12-25T{end}")
    assert fields["preset"] == "Event" and "duration_units" not in fields and result.warnings == []


@pytest.mark.parametrize(
    ("text", "last", "kind"),
    [
        ("groceries tomorrow 3pm ~2h /errand", "17:00", "Errand"),
        ("dinner tomorrow 6pm ~90m", "19:30", "Routine"),
        ("run tomorrow 7am ~30m", "08:00", "Errand"),  # fits in the hour: as before
        ("run tomorrow 7am ~1h", "08:00", "Errand"),
        ("clean tomorrow 3pm ~1h-2h", "17:00", "Errand"),
    ],
)
def test_a_window_is_never_shorter_than_what_goes_in_it(text: str, last: str, kind: str) -> None:
    fields = quick(text)
    assert (fields["due_local"][11:], fields["preset"]) == (last, kind)
    assert "duration_units" in fields or "min_units" in fields


# Small words.


def test_due_back_is_a_due() -> None:
    """It said "back" isn't a day Friday knows, and saved no due."""
    assert due("library books due back 5pm") == ("library books", "2026-12-24T17:00")
    assert due("library books due back fri 5pm") == ("library books", "2026-12-25T17:00")
    assert due("library books due back on fri") == ("library books", "2026-12-25T23:59")


@pytest.mark.parametrize("word", ["dates", "date", "items", "work", "diligence"])
def test_a_plain_word_after_due_is_no_misspelt_day(word: str) -> None:
    result = read(f"review due {word} 3pm")
    assert result.fields["title"] == f"review due {word}" and result.fields["start_local"] == "2026-12-24T15:00"
    assert not any("isn't a day" in w for w in result.warnings)


def test_a_misspelt_day_after_due_is_still_said() -> None:
    result = read("essay due firday 5pm")
    assert "start_local" not in result.fields and any("isn't a day" in w for w in result.warnings)


@pytest.mark.parametrize(
    ("text", "title", "rule", "start"),
    [
        ("yoga until jan 29 every tue 6pm", "yoga", "TU", "2026-12-29T18:00"),
        ("yoga until jan 29 tuesdays 6pm", "yoga", "TU", "2026-12-29T18:00"),
        ("until jan 29 yoga every tue 6pm", "yoga", "TU", "2026-12-29T18:00"),
        ("yoga until jan 29 mon-tue 6pm", "yoga", "MO,TU", "2026-12-28T18:00"),
        ("yoga 6pm until jan 29 every tue", "yoga", "TU", "2026-12-29T18:00"),
    ],
)
def test_a_repeats_end_typed_first_is_its_end(text: str, title: str, rule: str, start: str) -> None:
    """ "Yoga until jan 29 every tue 6pm" began February 2 and never ended."""
    fields = quick(text)
    assert fields["title"] == title and fields["start_local"] == start
    assert fields["rrule"] == f"FREQ=WEEKLY;BYDAY={rule};UNTIL=20270129T235959"


def test_until_with_no_repeat_reads_as_before() -> None:
    assert due("extend library loan until jan 29") == ("extend library loan until", "2027-01-29T23:59")


@pytest.mark.parametrize("end", [",", ".", ";", "!"])
def test_a_comma_after_a_tag_is_not_in_its_name(end: str) -> None:
    """ "Read #chem, due fri" made a tag called "chem,"."""
    result = read(f"read #chem{end} due fri")
    assert result.fields["area"] == "chem" and result.warnings == ["new area chem"]
    assert quick(f"read #biology{end} due fri")["area"] == "Biology"


def test_nor_after_what_it_waits_for() -> None:
    assert quick("essay after:T5, due fri")["after"] == [5]
    assert quick('essay after:"the lab, part 1", due fri')["after"] == ["the lab, part 1"]
    assert quick("essay after:outline. due fri")["after"] == ["outline"]
