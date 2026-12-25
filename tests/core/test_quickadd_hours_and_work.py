"""Three readings the user chose on 24 Dec: "party fri 10pm-1" ends at 1am, "lab every Thursday 1-4" is 1 to 4pm, and
"essay 10h Mon 3pm" is ten hours of work due then. Black box: the add box's reading, on Thursday 24 Dec 2026, 2pm;
glass box on the range reader in core/dates.py. What each must leave alone is here too."""

from datetime import datetime, timedelta

import pytest

from friday.core.dates import parse_time_range
from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import CLASSLIKE, format_line, parse
from friday.core.time import clock_set

THURSDAY = datetime(2026, 12, 24, 14, 0)
SCHOOL = ["Assignment", "Reading", "Exam prep", "Class", "Exam"]


def fields(text: str) -> dict:
    return parse(text, THURSDAY, areas=["Biology"], presets=DEFAULT_PRESETS).fields


def event(text: str) -> tuple[str, str | None, str | None]:
    said = fields(text)
    return said["title"], said.get("start_local"), said.get("end_local")


def hours(text: str) -> tuple[str, str | None, str]:
    """The title, the repeat and the times of day, an event's or a window's."""
    said = fields(text)
    start, end = said.get("start_local") or said.get("release_local"), said.get("end_local") or said.get("due_local")
    return said["title"], said.get("rrule"), f"{(start or '')[11:]}-{(end or '')[11:]}"


def stays(text: str, title: str | None = None) -> dict:
    """Read with no time of its own, its numbers left in the title."""
    said = fields(text)
    assert said["title"] == (title or text) and "start_local" not in said and "release_local" not in said, said
    return said


# 1. "party fri 10pm-1": a range with a pm start and an end that says no am or pm ends at the first such time after it,
# past midnight when that's where it is.


@pytest.mark.parametrize(
    ("said", "start", "end"),
    [
        ("10pm-1", "25T22:00", "26T01:00"),
        ("10pm-1:30", "25T22:00", "26T01:30"),
        ("9:30pm-12", "25T21:30", "26T00:00"),
        ("8pm-12", "25T20:00", "26T00:00"),
        ("10pm-12:30", "25T22:00", "26T00:30"),
        ("10pm to 1", "25T22:00", "26T01:00"),
        ("from 10pm until 1", "25T22:00", "26T01:00"),
        ("between 10pm and 1", "25T22:00", "26T01:00"),
        ("10 PM - 1", "25T22:00", "26T01:00"),
        ("22:00-1", "25T22:00", "26T01:00"),
        ("7pm-7", "25T19:00", "26T07:00"),  # a night shift: twelve hours at most
        ("8pm-8", "25T20:00", "26T08:00"),
        # as they were
        ("10pm-1am", "25T22:00", "26T01:00"),
        ("9pm-11", "25T21:00", "25T23:00"),
        ("8pm-10:15", "25T20:00", "25T22:15"),
        ("1pm-3", "25T13:00", "25T15:00"),
        ("12pm-1", "25T12:00", "25T13:00"),
        ("11am-1", "25T11:00", "25T13:00"),
        ("11-1pm", "25T11:00", "25T13:00"),
        ("9am-9", "25T09:00", "25T21:00"),
        ("9am-5", "25T09:00", "25T17:00"),
        ("3pm-04:00", "25T15:00", "25T16:00"),
    ],
)
def test_a_range_from_the_evening_ends_after_midnight(said: str, start: str, end: str) -> None:
    """ "Party fri 10pm-1" was a to-do due Friday called "party 10pm-1"."""
    text = f"party fri {said}"
    assert event(text) == ("party", f"2026-12-{start}", f"2026-12-{end}")
    assert event(format_line(fields(text)))[1:] == (f"2026-12-{start}", f"2026-12-{end}")


def test_so_does_one_that_repeats_and_a_meals() -> None:
    said = fields("band every fri 10pm-1")
    assert (said["title"], said["rrule"]) == ("band", "FREQ=WEEKLY;BYDAY=FR")
    assert (said["start_local"], said["end_local"]) == ("2026-12-25T22:00", "2026-12-26T01:00")
    dinner = fields("dinner 10pm-1")
    assert (dinner["release_local"], dinner["due_local"]) == ("2026-12-24T22:00", "2026-12-25T01:00")


@pytest.mark.parametrize("said", ["1:15-1", "6:30-5", "10-1", "noon-12", "9am-13", "10pm-13", "5pm-3pm", "2pm-noon"])
def test_a_range_that_doesnt_say_it_starts_in_the_evening_is_left(said: str) -> None:
    assert parse_time_range(said) is None


def test_nor_does_an_end_on_a_24_hour_clock_change() -> None:
    assert parse_time_range("13:30-12:00") is None  # noon, before it starts
    assert parse_time_range("22:00-6:00") == (22 * 60, 30 * 60)


def test_the_range_reader_itself() -> None:
    assert parse_time_range("10pm-1") == parse_time_range("10pm-1am") == (22 * 60, 25 * 60)
    assert parse_time_range("8pm-12") == parse_time_range("8pm-midnight") == (20 * 60, 24 * 60)
    assert parse_time_range("9pm-11") == (21 * 60, 23 * 60)


@pytest.mark.parametrize("text", ["email 10pm to 5 people", "email 9pm to 1 friends"])
def test_a_count_after_a_time_is_no_end(text: str) -> None:
    start = fields(text)["start_local"]
    assert datetime.fromisoformat(fields(text)["end_local"]) - datetime.fromisoformat(start) == timedelta(hours=1)


# 2. "Lab every Thursday 1-4": once the line says its day, two bare numbers that count nothing are its hours.


@pytest.mark.parametrize(
    ("text", "title", "rule", "times"),
    [
        ("Lab every Thursday 1-4", "Lab", "TH", "13:00-16:00"),
        ("lab 1-4 every thursday", "lab", "TH", "13:00-16:00"),
        ("lab 1-4 thursdays", "lab", "TH", "13:00-16:00"),
        ("every thursday lab 1-4", "lab", "TH", "13:00-16:00"),
        ("lab every thursday from 1 to 4", "lab", "TH", "13:00-16:00"),
        ("lab every thursday between 1 and 4", "lab", "TH", "13:00-16:00"),
        ("lab every thursday 1 - 4", "lab", "TH", "13:00-16:00"),
        ("lab every thursday 1–4", "lab", "TH", "13:00-16:00"),
        ("lab every thursday, 1-4", "lab", "TH", "13:00-16:00"),
        ("lab every thursday at 1-4", "lab", "TH", "13:00-16:00"),
        ("lab every thursday from 1-4", "lab", "TH", "13:00-16:00"),  # began January 4
        ("lab from 1-4 every thursday", "lab", "TH", "13:00-16:00"),
        ("work mon-fri from 9-5", "work", "MO,TU,WE,TH,FR", "09:00-17:00"),
        ("class 1-4 tr", "class", "TU,TH", "13:00-16:00"),  # was due January 4
        ("choir rehearsal wednesdays 6-8", "choir rehearsal", "WE", "18:00-20:00"),
        ("office hours 2-4 every monday", "office hours", "MO", "14:00-16:00"),
        ("lecture 10-11 mwf", "lecture", "MO,WE,FR", "10:00-11:00"),
        ("class tr 10-11", "class", "TU,TH", "10:00-11:00"),
        ("work shift saturdays 9-5", "work shift", "SA", "09:00-17:00"),
        ("work every weekday 9-5", "work", "MO,TU,WE,TH,FR", "09:00-17:00"),
        ("work mon-fri 9-5", "work", "MO,TU,WE,TH,FR", "09:00-17:00"),
        ("seminar every tue 11-1", "seminar", "TU", "11:00-13:00"),
        ("seminar every tue 12-1", "seminar", "TU", "12:00-13:00"),
        ("hw help every monday 6-8", "hw help", "MO", "18:00-20:00"),
        ("trivia night every tue 8-10", "trivia night", "TU", "20:00-22:00"),  # the part of the day it says
        ("run every sat morning 5-6", "run morning", "SA", "05:00-06:00"),
        ("dinner with Sam every fri 7-9", "dinner with Sam", "FR", "19:00-21:00"),  # as "7:00-9:00" is
        ("breakfast with Sam every fri 6-7", "breakfast with Sam", "FR", "06:00-07:00"),
    ],
)
def test_two_numbers_beside_a_repeat_are_its_hours(text: str, title: str, rule: str, times: str) -> None:
    """ "Lab every Thursday 1-4" was a to-do every Thursday called "lab 1-4"."""
    assert hours(text) == (title, f"FREQ=WEEKLY;BYDAY={rule}", times)
    assert fields(text)["preset"] == ("Class" if CLASSLIKE.search(title) else "Event")
    assert parse(text, THURSDAY, presets=DEFAULT_PRESETS).warnings == []
    assert fields(format_line(fields(text))) == fields(text)


def test_numbers_left_in_a_repeats_title_stay_when_its_written_out() -> None:
    """A to-do called "labs 1-4", its line written by `format_line`, reads back as it was."""
    said = stays("labs 1-4 every thursday", "labs 1-4")
    assert fields(format_line(said)) == said
    assert stays("review 1-4 every rrule:FREQ=WEEKLY;BYDAY=TH", "review 1-4")["rrule"] == "FREQ=WEEKLY;BYDAY=TH"


def test_every_day_says_its_day_too() -> None:
    assert hours("yoga every day 5-6") == ("yoga", "FREQ=DAILY", "17:00-18:00")
    assert hours("yoga daily 1-2") == ("yoga", "FREQ=DAILY", "13:00-14:00")  # was due January 2
    assert hours("lunch every day 12-1") == ("lunch", "FREQ=DAILY", "12:00-13:00")  # a meal's window


def test_lab_every_thursday_until_a_day_keeps_its_end() -> None:
    said = fields("lab every thursday 1-4 until dec 31")
    assert (said["title"], said["rrule"][:36]) == ("lab", "FREQ=WEEKLY;BYDAY=TH;UNTIL=20261231T")
    assert said["start_local"][11:] == "13:00"


@pytest.mark.parametrize(
    ("text", "title", "start", "end"),
    [
        ("lab thu 1-4", "lab", "24T13:00", "24T16:00"),
        ("study fri 2-5", "study", "25T14:00", "25T17:00"),
        ("meeting tomorrow 2-4", "meeting", "25T14:00", "25T16:00"),
        ("meeting tomorrow from 2 to 4", "meeting", "25T14:00", "25T16:00"),
        ("work fri 9-5", "work", "25T09:00", "25T17:00"),
        ("dentist dec 29 10-11", "dentist", "29T10:00", "29T11:00"),
        ("movie tonight 8-10", "movie", "24T20:00", "24T22:00"),
        ("party tonight 10-1", "party", "24T22:00", "25T01:00"),
        ("trivia tue night 8-10", "trivia night", "29T20:00", "29T22:00"),
        ("study fri from 2-5", "study", "25T14:00", "25T17:00"),
        # before the day only when "from", "at" or "between" says they're times
        ("meeting from 2 to 4 tomorrow", "meeting", "25T14:00", "25T16:00"),
        ("meeting from 2-4 tomorrow", "meeting", "25T14:00", "25T16:00"),
        ("dentist between 3 and 4 on friday", "dentist", "25T15:00", "25T16:00"),
        ("dentist at 3-4 fri", "dentist", "25T15:00", "25T16:00"),
    ],
)
def test_two_numbers_right_after_a_day_are_its_hours(text: str, title: str, start: str, end: str) -> None:
    """The same of one day: "fri 2-4" was already known to be two to four, not a date (23 Dec), and left at that."""
    assert event(text) == (title, f"2026-12-{start}", f"2026-12-{end}")


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("read ch 1-4", None),
        ("read ch 1-4 every monday", "read ch 1-4"),
        ("problems 1-4 thu", "problems 1-4"),
        ("problems 1-4 every thu", "problems 1-4"),
        ("problems 1 to 4 every thu", "problems 1 to 4"),
        ("problems from 1 to 4 every thu", "problems from 1 to 4"),
        ("pages 10-12 every monday", "pages 10-12"),
        ("sets 3-5", None),
        ("sets 3-5 every monday", "sets 3-5"),
        ("sets 3-10 every monday", "sets 3-10"),
        ("bench reps 8-10 every monday", "bench reps 8-10"),
        ("hw 1-3 every friday", "hw 1-3"),
        ("unit 1-3 review every friday", "unit 1-3 review"),
        ("lab 1-2 fri", "lab 1-2"),  # one Friday's: labs 1 and 2
        ("problems from 1 to 4 fri", "problems from 1 to 4"),
        ("take 1-2 pills every day", "take 1-2 pills"),
        ("invite 4-6 people every friday", "invite 4-6 people"),
        ("write every monday 2-3 pages", "write 2-3 pages"),
        ("essay fri 2-5 pages", "essay 2-5 pages"),
        ("coffee every monday 1-1 with Sam", "coffee 1-1 with Sam"),  # one to one
        ("stretch every monday 2-1", "stretch 2-1"),
        ("review every monday 10-20", "review 10-20"),
        ("work 9-5", None),  # no day said
    ],
)
def test_numbers_that_count_or_say_which_stay_in_the_title(text: str, title: str | None) -> None:
    stays(text, title)


def test_a_due_beside_them_is_still_a_due() -> None:
    assert fields("report every thursday due 1-4")["due_local"] == "2027-01-04T23:59"
    assert stays("essay due fri 2-5", "essay 2-5")["due_local"] == "2026-12-25T23:59"
    assert stays("essay by fri 2-5", "essay 2-5")["due_local"] == "2026-12-25T23:59"
    assert event("lab every thursday 1-4 3pm") == ("lab", "2027-01-07T15:00", "2027-01-07T16:00")  # January 4, still


def test_how_often_alone_says_no_day() -> None:
    assert stays("standup every week 1-4", "standup 1-4")["rrule"] == "FREQ=WEEKLY"
    assert fields("groceries 1-2")["due_local"] == "2027-01-02T23:59"  # nor does a line with no day: they're the day
    assert fields("study from 1-4")["release_local"] == "2027-01-04T04:00"


def test_on_a_24_hour_clock_the_hours_go_on_past_12() -> None:
    assert stays("lab every thursday 14-16", "lab 14-16")
    with clock_set("24h"):
        assert hours("lab every thursday 14-16") == ("lab", "FREQ=WEEKLY;BYDAY=TH", "14:00-16:00")
        assert hours("work every weekday 9-17")[2] == "09:00-17:00"
        assert hours("lab every thursday 1-4")[2] == "13:00-16:00"


# 3. "essay 10h Mon 3pm": work (what the title says it is) longer than the 3 hours Friday plans in a row is no sitting
# at that time: the time is when it's due. Anything else with a length is an event that long.


@pytest.mark.parametrize(
    ("text", "title", "kind"),
    [
        ("essay 10h Mon 3pm", "essay", "Assignment"),
        ("essay Mon 3pm 10h", "essay", "Assignment"),
        ("10h essay mon 3pm", "essay", "Assignment"),
        ("essay 10 hours mon 3pm", "essay", "Assignment"),
        ("essay ~10h 3pm mon", "essay", "Assignment"),
        ("essay 10h monday at 3pm", "essay", "Assignment"),
        ("essay mon 10h 3pm", "essay", "Assignment"),
        ("essay 10h 3pm for class mon", "essay for class", "Assignment"),
        ("history paper 10h mon 3pm", "history paper", "Assignment"),
        ("lab report 10h mon 3pm", "lab report", "Assignment"),
        ("pset 5 10h mon 3pm", "pset 5", "Assignment"),
        ("CS 2110 assignment 5 10h mon 3pm", "CS 2110 assignment 5", "Assignment"),
        ("group project 10h mon 3pm", "group project", "Project"),
        ("read ch 4 10h mon 3pm", "read ch 4", "Reading"),
        ("robotics project 10h mon 3pm", "robotics project", "Project"),
        ("study for chem exam 10h mon 3pm", "study for chem exam", "Exam prep"),
        ("exam prep 10h mon 3pm", "exam prep", "Exam prep"),
        ("chem 10h mon 3pm /assignment", "chem", "Assignment"),
    ],
)
def test_long_work_beside_a_time_is_due_then(text: str, title: str, kind: str) -> None:
    """ "Essay 10h Mon 3pm" was an event from 3pm Monday to 1am."""
    result = parse(text, THURSDAY, presets=DEFAULT_PRESETS)
    said = result.fields
    assert (said["title"], said["due_local"], said["duration_units"]) == (title, "2026-12-28T15:00", 40)
    assert said["preset"] == kind and not {"start_local", "end_local", "release_local"} & set(said)
    assert result.warnings == []
    assert fields(format_line(said)) == said


@pytest.mark.parametrize(
    "text",
    ["thesis 10h mon 3pm", "thesis 6h mon 3pm", "mon 3pm thesis 10h", "dissertation 20h mon 3pm",
     "portfolio 8h mon 3pm", "grant application 12h mon 3pm", "figure out taxes 7h mon 3pm"],
)  # fmt: skip
def test_six_hours_or_more_of_what_friday_knows_no_kind_of_is_work_due_then(text: str) -> None:
    """25 Dec, the user's yes: anything of 6 hours or more without a known kind is a to-do."""
    said = fields(text)
    assert said["due_local"] == "2026-12-28T15:00" and said["duration_units"] >= 24
    assert not {"start_local", "end_local", "release_local"} & set(said)
    assert fields(format_line(said)) == said


def test_it_is_the_same_as_saying_due() -> None:
    for text in ("essay 10h mon 3pm", "essay 10h every mon 3pm", "essay 10h 3pm", "essay 10h tonight 11:59",
                 "essay ~8h-10h mon 3pm", "essay 10h every other friday 5pm"):  # fmt: skip
        words = text.split()
        at = next(i for i, w in enumerate(words) if w in ("mon", "every", "3pm", "tonight"))
        assert fields(text) == fields(" ".join([*words[:at], "due", *words[at:]])), text


def test_when_it_may_start_stays_and_never_after_its_due() -> None:
    said = fields("essay from sat 10h mon 3pm")
    assert (said["release_local"], said["due_local"]) == ("2026-12-26T04:00", "2026-12-28T15:00")
    late = fields("essay from tue 10h mon 3pm")
    assert late.get("due_local", late["release_local"]) >= late["release_local"]


def test_and_for_someone_out_of_school() -> None:
    presets = {k: v for k, v in DEFAULT_PRESETS.items() if k not in SCHOOL}
    said = parse("essay 10h mon 3pm", THURSDAY, presets=presets).fields
    assert (said["due_local"], said["duration_units"], said["preset"]) == ("2026-12-28T15:00", 40, "Task")


@pytest.mark.parametrize(
    ("text", "end"),
    [
        ("exam 3h mon 9am", "28T12:00"),
        ("exam 10h mon 9am", "28T19:00"),  # sat, not worked on
        ("chem prelim 4h mon 9am", "28T13:00"),
        ("practice exam 4h mon 9am", "28T13:00"),
        ("chem lab 4h mon 9am", "28T13:00"),
        ("project meeting 4h mon 9am", "28T13:00"),
        ("essay workshop 4h mon 9am", "28T13:00"),
        ("thesis 4h mon 9am", "28T13:00"),  # no kind Friday knows by its name
        ("thesis 5.5h mon 9am", "28T14:30"),
        ("thesis mon 9am for 10h", "28T19:00"),
        ("thesis 10h mon 9am /event", "28T19:00"),
        # six hours or more, and somewhere you are for that long
        ("hackathon 10h mon 9am", "28T19:00"),
        ("spring hackathon finals 10h mon 9am", "28T19:00"),
        ("music festival 10h mon 9am", "28T19:00"),
        ("Sarah's wedding 8h mon 9am", "28T17:00"),
        ("conference 8h mon 9am", "28T17:00"),
        ("drive to Boston 6h mon 9am", "28T15:00"),
        ("road trip 9h mon 9am", "28T18:00"),
        ("ski day 8h mon 9am", "28T17:00"),
        ("camping 10h mon 9am", "28T19:00"),
        ("volunteering 6h mon 9am", "28T15:00"),
        ("babysitting 7h mon 9am", "28T16:00"),
        ("on call 12h mon 9am", "28T21:00"),
        ("brainstorming with Sam 6h mon 9am", "28T15:00"),
        ("internship 8h mon 9am", "28T17:00"),
        ("flight 10h mon 9am", "28T19:00"),
        ("shift 10h mon 9am", "28T19:00"),
        ("work 8h mon 9am", "28T17:00"),
        ("essay 2h mon 9am", "28T11:00"),  # a sitting of it, then
        ("essay 3h mon 9am", "28T12:00"),
        ("essay mon 9am 90m", "28T10:30"),
        ("essay mon 9am for 10h", "28T19:00"),  # "for" says it lasts that long
        ("essay for 10h mon 9am", "28T19:00"),
        ("essay mon 9am-7pm", "28T19:00"),  # and so does an end
        ("essay 10h mon 9am /event", "28T19:00"),
    ],
)
def test_what_you_sit_through_and_a_shorter_length_are_an_event_that_long(text: str, end: str) -> None:
    said = fields(text)
    assert (said["start_local"], said["end_local"]) == ("2026-12-28T09:00", f"2026-12-{end}")
    assert "duration_units" not in said and "due_local" not in said


def test_dinner_two_hours_long_is_at_that_time() -> None:
    dinner = fields("dinner 2h fri 7pm")
    assert (dinner["release_local"], dinner["due_local"]) == ("2026-12-25T19:00", "2026-12-25T21:00")
    assert event("dinner with Sam 2h fri 7pm") == ("dinner with Sam", "2026-12-25T19:00", "2026-12-25T21:00")


def test_a_range_you_typed_is_when_the_work_may_go() -> None:
    said = fields("essay 10h mon 9am-9pm")
    assert (said["release_local"], said["due_local"]) == ("2026-12-28T09:00", "2026-12-28T21:00")
