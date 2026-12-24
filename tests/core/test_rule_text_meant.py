"""Rules read as they were meant (23 Dec, the audit: each sentence here was read as another rule, often the opposite,
and shown as if it were what you said). A rule reads as said, or not at all, so the AI or you can say it: never as a
rule about something else. With the tables: the words Friday writes for a rule, and the planner rule it becomes."""

import pytest

from friday.core.rule_text import Reading, read, scope_of, sentence, spec, with_overrides, with_singulars

WEEKENDS = ("sat", "sun")
KINDS = ["Assignment", "Reading", "Chore", "Errand", "Exam prep", "Routine", "Gaming"]


def said(text: str) -> str | None:
    found = read(text)[0]
    return sentence(found) if found else None


@pytest.mark.parametrize(
    ("text", "want"),
    [
        # "until 10" was 10pm whoever said it: right for "work until 10", the whole day gone for "no work until 10"
        ("no work until 10", "No work before 10am"),
        ("No Work Until 10", "No work before 10am"),
        ("no work till 10", "No work before 10am"),
        ("nothing until 10", "No work before 10am"),
        ("no work until 9:30", "No work before 9:30am"),
        ("no work until 12", "No work before 12pm"),
        ("don't schedule anything until 10 on weekends", "No work before 10am on weekends"),
        ("no homework until 8", "Homework after 8am"),
        ("no work until 10am", "No work before 10am"),
        ("no work until 10pm", "No work before 10pm"),
        ("work until 10", "No work after 10pm"),
        ("no work after 10", "No work after 10pm"),
        ("no work before 10", "No work before 10am"),
    ],
)
def test_until_an_hour_is_the_morning_when_nothing_happens_until_then(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no work over the weekend", "No work on weekends"),
        ("no homework over the weekends", "No homework on weekends"),
        ("I can work until midnight on fridays", "No work after midnight on Fri"),  # was "Midnight only on Fri"
        ("skip gym on fridays", "No gym on Fri"),
        ("nothing hard after 9pm", "Deep work before 9pm"),
        ("nothing too hard after 9pm", "Deep work before 9pm"),
        ("I hate working in the evening", "No work between 5pm and 10pm"),
        ("no math, physics or chem after 9pm", "Math or physics or chem before 9pm"),
        ("no math, physics, or chem on fridays", "No math or physics or chem on Fri"),
        ("math, physics and chem only on weekends", "Math or physics or chem only on weekends"),
        ("reading, chores and errands after 6pm", "Reading or chores or errands after 6pm"),
    ],
)
def test_words_around_a_rule_are_read_or_left_never_made_its_name(text: str, want: str) -> None:
    """These were rules about tasks called "Over", "Skip gym", "Work hard", "Hate" and "Physics chem"."""
    assert said(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "at most 1 hour of work on sunday mornings",  # a limit on part of a day: no such rule ("Work in morning")
        "cancel gym on fridays",  # a change to make, not a rule ("Cancel gym")
    ],
)
def test_what_no_rule_says_is_left_unread(text: str) -> None:
    assert read(text)[0] is None


@pytest.mark.parametrize(
    "text",
    [
        "no work after 10pm or on weekends",
        "never work after 9pm or on weekends",
        "no work after 10pm and on sundays",
        "no work before 9am or on sundays",
        "no work on sundays and after 10pm",
        "no work on sundays or after 22:00",
        "No homework on weekends or before 9am",
    ],
)
def test_a_time_and_other_days_are_two_rules(text: str) -> None:
    """Read as "No work after 9pm on weekends": weekday nights and weekend days stayed open."""
    assert read(text)[0] is None


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("lab reports on weekends, after noon", "Lab reports after 12pm on weekends"),
        ("no work after 10pm on fridays and saturdays", "No work after 10pm on Fri, Sat"),
        ("no work after 10pm on weekends", "No work after 10pm on weekends"),
        ("on weekends no work after 10pm", "No work after 10pm on weekends"),
    ],
)
def test_a_time_on_some_days_is_still_one_rule(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "at"),
    [
        ("no work after 12 the night before my exam", "00:00"),
        ("stop working at 12 the night before climbing club", "00:00"),
        ("no work after 12:30 the night before my exam", "00:30"),
        ("no work after 1 the night before climbing club", "01:00"),
        ("no work after 12pm the night before my exam", "12:00"),
        ("no work after noon the day before my exam", "12:00"),
        ("no work after 10 the night before my exam", "22:00"),
        ("no work after 5 the night before my exam", "17:00"),
        ("no work after 22:00 the night before my exam", "22:00"),
    ],
)
def test_twelve_and_one_the_night_before_are_after_midnight(text: str, at: str) -> None:
    """ "No work after 12 the night before my exam" cleared the afternoon before it, the best time to study."""
    found = read(text)[0]
    assert found is not None and (found.kind, found.at) == ("night_before", at)


@pytest.mark.parametrize(
    "text",
    [
        "no less than 4 hours of work a day",
        "don't work less than 4 hours a day",
        "never less than 3 hours of studying a day",
        "not under 4 hours of work a day",
        "at least 4 hours of work a day",
        # an amount of time, never the hours of a clock
        "work 4-6 hours a day",
        "Work 4-6 Hours a day",
        "work 4 to 6 hours a day",
        "I want to work between 4 and 6 hours a day",
        "study between 2 and 4 hours a day",
        "work between 9 and 12 hours a week",
        "work 30-45 minutes a day",
        "keep 2-3 hours free every day",
    ],
)
def test_a_least_amount_or_a_range_of_hours_is_no_limit_and_no_time_of_day(text: str) -> None:
    assert read(text)[0] is None


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no more than 4 hours of work a day", "At most 4 h a day"),
        ("don't work more than 4 hours a day", "At most 4 h a day"),
        ("less than 5 hours a day", "At most 5 h a day"),
        ("under 6h of work daily", "At most 6 h a day"),
        ("work 4-6pm", "Work between 4pm and 6pm"),
        ("work between 9 and 12", "Work between 9am and 12pm"),
    ],
)
def test_limits_and_hours_of_the_day_still_read(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("keep mornings for deep work", "Deep work between 8am and 12pm"),
        ("Keep my mornings for deep work", "Deep work between 8am and 12pm"),
        ("keep weekday mornings for deep work", "Deep work between 8am and 12pm on weekdays"),
        ("keep evenings for reading", "Reading between 5pm and 10pm"),
        ("keep mornings free for deep work", "Deep work between 8am and 12pm"),
        ("keep friday evenings open for reading", "Reading between 5pm and 10pm on Fri"),
        # for people and time off, that time is free of work
        ("keep evenings for family", "Keep every day 5pm–10pm free"),
        ("keep sunday mornings for church", "Keep Sun 8am–12pm free"),
        ("keep evenings for myself", "Keep every day 5pm–10pm free"),
        ("keep friday evenings for my friends", "Keep Fri 5pm–10pm free"),
        ("keep evenings for the kids", "Keep every day 5pm–10pm free"),
        ("keep evenings for relaxing", "Keep every day 5pm–10pm free"),
        ("keep friday evenings free for date night", "Keep Fri 5pm–10pm free"),
    ],
)
def test_time_kept_for_some_work_is_that_works_time(text: str, want: str) -> None:
    """ "Keep mornings for deep work" kept the mornings free of all work, deep work too."""
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("finish exam prep the day before the exam", "Finish exam prep 1 day before they're due"),
        ("finish studying the night before the exam", "Finish things 1 day before they're due"),
        ("cram the night before the exam", "Exam prep as close to the exam as possible"),
        ("exam prep the day before the exam", "Exam prep as close to the exam as possible"),
        # before something that isn't its due: not a head start on the due
        ("finish homework 2 hours before bed", None),
        ("finish work 2 hours before bed", None),
        ("finish homework 1 hour before dinner", None),
        ("finish homework 2 hours before class", None),
        ("finish essays 2 days before they're due", "Finish essays 2 days before they're due"),
        ("finish essays 2 days before the deadline", "Finish essays 2 days before they're due"),
        ("finish exam prep a day before the exam", "Finish exam prep 1 day before they're due"),
        ("finish essays 2 days early", "Finish essays 2 days before they're due"),
    ],
)
def test_finished_before_is_before_its_due_or_its_exam(text: str, want: str | None) -> None:
    assert said(text) == want


@pytest.mark.parametrize("hours", [1, 2, 4, 5, 7, 8, 10, 12, 20, 36])
def test_hours_are_said_as_they_were_typed(hours: int) -> None:
    """ "Finish essays 1.992 h before they're due", from 2 hours."""
    text = f"finish essays {hours} hours before they're due"
    assert said(text) == f"Finish essays {hours} h before they're due"
    assert said(said(text) or "") == said(text)  # and it reads back as the same rule


def test_hours_saved_before_are_said_right_too() -> None:
    assert sentence(Reading("early", "essays", amount=0.083)) == "Finish essays 2 h before they're due"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("workouts at least 20 hours apart", "Workouts at least 20 h apart"),
        ("workouts at least 36 hours apart", "Workouts at least 36 h apart"),
        ("workouts at least 2 days apart", "Workouts at least 2 days apart"),
        ("workouts at least 48 hours apart", "Workouts at least 2 days apart"),
        ("workouts at least a day apart", "Workouts at least 1 day apart"),
    ],
)
def test_time_apart_is_said_in_hours_when_it_isnt_whole_days(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "keep friday evening and saturday free",
        "keep friday evenings and saturdays free",
        "no work on saturdays and sunday mornings",
        "keep an hour free every evening",
        "keep 1 hour free every evening",
        "keep an hour free in the evening",
    ],
)
def test_a_part_of_one_day_and_all_of_another_or_an_hour_of_an_evening_is_left_unread(text: str) -> None:
    """The first kept only Saturday's evening free; the last kept five hours for one."""
    assert read(text)[0] is None


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("keep friday and saturday evenings free", "Keep Fri, Sat 5pm–10pm free"),
        ("no work on tues and thurs evenings", "Keep Tue, Thu 5pm–10pm free"),
        ("keep fridays and saturdays free", "Keep Fri, Sat free"),
    ],
)
def test_one_part_for_all_the_days_named_is_still_one_rule(text: str, want: str) -> None:
    assert said(text) == want


# The planner rule a reading becomes


@pytest.mark.parametrize(
    ("subject", "either"),
    [
        ("homework or math", [{"preset": "Assignment"}, {"subject": ["Math"]}]),
        ("math and reading", [{"subject": ["Math"]}, {"preset": "Reading"}]),
        ("homework or gaming videos", [{"preset": "Assignment"}, {"title": ["gaming videos", "gaming video"]}]),
        ("deep work or math", [{"energy": "deep"}, {"subject": ["Math"]}]),
    ],
)
def test_two_named_in_different_ways_are_either_never_all_work(subject: str, either: list[dict]) -> None:
    """ "No homework or math after 9pm" was saved for all work, while the sentence named the two."""
    assert scope_of(subject, ["Math"], KINDS) == {"any_of": either}


@pytest.mark.parametrize(
    "text",
    [
        "no homework or math after 9pm",
        "no essays or problem sets after 9pm",
        "math and reading only on weekends",
        "homework and math in the morning",
        "no homework or gaming after 10pm",
        "no math, physics or chem after 9pm",
        "at most 2 hours of homework or math a day",
    ],
)
def test_no_rule_about_named_work_covers_all_of_it(text: str) -> None:
    reading, strength = read(text)
    assert reading is not None
    scope = spec(reading, strength, "you:x", ["Math"], KINDS)["scope"]
    assert scope and set(scope) & {"any_of", "preset", "subject", "title"}


@pytest.mark.parametrize("strength", ["Prefer", "Strongly", "Always"])
@pytest.mark.parametrize(
    "text",
    [
        "no work on saturdays",
        "no work after 6pm",
        "keep saturday mornings free",
        "keep saturdays free",
        "keep friday evenings lighter",
        "at most 4 hours of work a day",
        "finish things 2 days early",
        "work right after class",
        "no work after 10pm the night before climbing club",
    ],
)
def test_a_rule_about_work_is_not_about_meals_and_routines(text: str, strength: str) -> None:
    """ "No work on Saturdays" at Always left Saturday without lunch and dinner: they aren't work, as the built-in
    rules have it."""
    reading, _ = read(text)
    assert reading is not None
    assert spec(reading, strength, "you:x", [], KINDS)["scope"] == {"except_preset": ["Routine"]}  # type: ignore[arg-type]


def test_always_free_and_mostly_free_leave_the_same_things_alone() -> None:
    free = Reading("free", "work", days=("sat",))
    assert spec(free, "Always", "x", [], [])["scope"] == spec(free, "Prefer", "x", [], [])["scope"]


@pytest.mark.parametrize(
    ("text", "hours"),
    [
        ("never work after 4:30am", ("04:30", "09:00")),
        ("asleep by 5am", ("05:00", "09:00")),
        ("no work after 4am", ("04:00", "09:00")),
        ("no work before 3am", ("23:30", "03:00")),
        ("no work after 3am", ("03:00", "04:00")),
        ("no work after 10pm", ("22:00", "04:00")),
        ("no work before 9am", ("04:00", "09:00")),
        ("reading before 7am", ("07:00", "04:00")),  # a morning's work: only then
        ("no work after 9:30am", ("09:30", "04:00")),
    ],
)
def test_a_night_that_ends_past_the_day_start_leaves_the_day_open(text: str, hours: tuple[str, str]) -> None:
    """ "Never work after 4:30am" wrapped round the clock: work was allowed from 4am to 4:30am and at no other time."""
    reading, strength = read(text)
    assert reading is not None
    params = spec(reading, strength, "x", [], [], "04:00", ("23:30", "09:00"))["params"]
    assert (params["start"], params["end"]) == hours


@pytest.mark.parametrize(
    ("text", "other_days"),
    [
        ("groceries on sunday afternoons", True),
        ("math on monday mornings", True),
        ("reading 9-11am on saturdays", True),
        ("work 9-5 on weekdays", False),  # all work: the weekend isn't said
        ("no reading after 9pm on weekdays", False),
        ("no reading between 5pm and 7pm on weekdays", False),
        ("reading between 9am and 11am", False),
    ],
)
def test_one_thing_given_a_day_and_hours_keeps_to_that_day(text: str, other_days: bool) -> None:
    """ "Groceries on sunday afternoons" avoided Sunday's other hours only, so Monday at 9am was as good."""
    reading, strength = read(text)
    assert reading is not None
    assert spec(reading, strength, "x", ["Math"], KINDS)["params"].get("other_days", False) is other_days


@pytest.mark.parametrize("event", ["class", "classes", "lecture", "lectures"])
def test_right_after_class_follows_your_classes(event: str) -> None:
    """ "class" lost its last letters ("cla") and was looked for as a title."""
    made = spec(Reading("after", "gym", event=event), "Prefer", "x", [], [])
    assert made["params"]["events"] == {"event_kind": "class"}


def test_right_after_an_event_finds_it_by_its_words_one_or_many() -> None:
    made = spec(Reading("after", "gym", event="labs"), "Prefer", "x", [], [])
    assert made["params"]["events"] == {"title": ["labs", "lab"]}


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("CS 3110 on weekends", "CS 3110 only on weekends"),
        ("no cs 3110 on mondays", "No CS 3110 on Mon"),
        ("no math on mondays", "No Math on Mon"),
        ("no cs 3110 or math after 9pm", "CS 3110 or Math before 9pm"),
        ("no gaming on mondays", "No gaming on Mon"),
    ],
)
def test_your_tags_are_spelled_as_you_spell_them(text: str, want: str) -> None:
    reading, strength = read(text)
    assert reading is not None
    assert spec(reading, strength, "x", ["CS 3110", "Math", "Work"], KINDS)["reason"] == want


def test_work_keeps_its_own_spelling_beside_a_tag_called_work() -> None:
    reading, strength = read("no work after 10pm")
    assert reading is not None
    assert spec(reading, strength, "x", ["Work"], KINDS)["reason"] == "No work after 10pm"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        (
            "when chem problem sets get overdue they need to be submitted no later than thursday",
            "Overdue chem problem sets are done by the end of Thursday, never later",
        ),
        (
            "if math homework becomes overdue, it must be done before sunday",
            "Overdue math homework is done before Sunday, never later",
        ),
        (
            "if readings are late they must be done by friday",
            "Overdue readings are done by the end of Friday, never later",
        ),
    ],
)
def test_no_later_than_a_day_includes_it(text: str, want: str) -> None:
    assert said(text) == want


def test_weekend_words_name_both_days() -> None:
    for text in ("no work over the weekend", "no work at the weekend", "no work during the weekend"):
        found = read(text)[0]
        assert found == Reading("days", "work", rel="not_on", days=WEEKENDS), text


# 24 Dec, the second audit: each of these was read as another rule, often the opposite of what it says.


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("i want fridays off after 3pm", "No work after 3pm on Fri"),
        ("i want to be off after 6pm", "No work after 6pm"),
        ("off work after 6pm", "No work after 6pm"),
        ("evenings off after 7pm", "No work after 7pm"),
        ("i want me time after 9pm", "No work after 9pm"),
        ("my time after 9pm", "No work after 9pm"),
        ("time for myself after 9pm", "No work after 9pm"),
        ("9 to 10pm is me time", "Keep every day 9pm–10pm free"),
        ("i want 7 to 9pm free to call mom", "Keep every day 7pm–9pm free"),
        # said right before, and still
        ("i'm off after 6pm", "No work after 6pm"),
        ("take fridays off after 3pm", "No work after 3pm on Fri"),
        # "cut off", "clock off" name the end of the work, not time off from it
        ("work cut off is 10pm", "No work after 10pm"),
    ],
)
def test_time_off_after_an_hour_is_never_the_only_time_for_work(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "keep next friday free",
        "keep next weekend free",
        "keep last friday free",
        "keep every other friday free",
        "keep alternate fridays free",
        "keep the first friday of the month free",
        "keep half of saturday free",
        "keep part of sunday free",
        "keep most of saturday free",
        "keep some of sunday free",
        "keep either saturday or sunday free",
        "keep friday lunch free",
        "keep a weekend day free",
    ],
)
def test_some_of_the_fridays_or_part_of_one_is_not_every_friday(text: str) -> None:
    """Each cleared the whole day, every week, for good; "the month" was read as Monday."""
    assert read(text)[0] is None


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("keep fridays free", "Keep Fri free"),
        ("keep weekends free", "Keep weekends free"),
        ("keep friday afternoons free", "Keep Fri 12pm–5pm free"),
        ("keep every friday free", "Keep Fri free"),
    ],
)
def test_a_day_kept_free_every_week_still_reads(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("only work after 12", "No work before 12pm"),
        ("work after 12 on weekends", "No work before 12pm on weekends"),
        ("lunch after 12", "Lunch after 12pm"),
        ("gym after 12", "Gym after 12pm"),
        ("homework after 12:30", "Homework after 12:30pm"),
        ("lunch by 12:30", "Lunch before 12:30pm"),
        # midnight, as before
        ("no work after 12", "No work after midnight"),
        ("no gym after 12", "Gym before midnight"),
        ("homework by 12", "Homework before midnight"),
        ("work until 12", "No work after midnight"),
    ],
)
def test_after_twelve_is_noon_unless_nothing_goes_after_it(text: str, want: str) -> None:
    """ "Only work after 12" kept work out from 4am to midnight: nearly every hour of the day."""
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("at most 3 hours of reading, writing and math a day", "At most 3 h of reading or writing or math a day"),
        ("no math, physics and chem 9pm-11pm", "No math or physics or chem between 9pm and 11pm"),
        (
            "essays, projects and papers as late as possible",
            "Essays or projects or papers as late as possible before it's due",
        ),
        ("no more than 6 hours of class and work a day", None),  # Friday plans your work, not your classes
        ("at most 3 hours of reading a day before exams", None),  # not every day
    ],
)
def test_a_list_keeps_every_name_or_isnt_read(text: str, want: str | None) -> None:
    """Names were dropped ("At most 3 h of reading a day") or glued into one no task has ("physics chem")."""
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("i work out in the mornings so no work before 9", "No work before 9am"),
        ("i work out in the morning so nothing before 9am", "No work before 9am"),
        ("i have practice in the morning so no work after 10", "No work after 10pm"),
        ("i play soccer on weekends so no work on weekends", "No work on weekends"),
        ("no work after 10 because i have practice in the morning", "No work after 10pm"),
        ("i'm tired after practice so keep it light on mondays", "Easy on Mondays"),
        # what follows "so" points back at the reason, which holds the rule
        ("i get nothing done after midnight so don't plan anything then", "No work after midnight"),
    ],
)
def test_a_reason_said_first_is_not_the_rule(text: str, want: str) -> None:
    """The first kept workouts out of the very mornings they happen in, and work before 9 stayed."""
    assert said(text) == want


def test_a_reasons_days_are_not_lost_from_the_rule() -> None:
    """ "So no work after 5" is about those Tuesdays: never every day."""
    assert said("i have soccer on tuesdays so no work after 5pm") in ("No work after 5pm on Tue", None)


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no work from 9 until 11", "No work between 9am and 11am"),
        ("no work from 8 till 10", "No work between 8am and 10am"),
        ("nothing from 7 until 9", "No work between 7am and 9am"),
        ("don't schedule work from 9 until 10 on mondays", "No work between 9am and 10am on Mon"),
        ("no work 9 until 11", "No work between 9am and 11am"),
        ("no work from 9 to 11", "No work between 9am and 11am"),
        ("no work from 9pm until 11pm", "No work between 9pm and 11pm"),
        ("no work until 10", "No work before 10am"),
    ],
)
def test_from_one_hour_until_another_is_the_time_between(text: str, want: str) -> None:
    """ "From 9 until 11" kept out 9am to 11pm: 14 hours for two."""
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no work or chores on sundays", "No work on Sun"),
        ("no work and chores on sundays", "No work on Sun"),
        ("no chores or work on sundays", "No work on Sun"),
        ("no work or reading after 9", "No work after 9pm"),
        ("no work or email after 9pm", "No work after 9pm"),
        ("no deep work or chores after 9pm", "Deep work or chores before 9pm"),
        ("no work or gym on sundays", None),  # the gym isn't work: a rule about all work would leave it out
        ("no work, gym, or reading after 9pm", None),
    ],
)
def test_work_named_with_something_else_is_never_dropped(text: str, want: str | None) -> None:
    """The first was a rule about chores alone: work was still planned on Sunday."""
    assert said(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "keep my evenings and weekends free",
        "keep evenings and weekends free",
        "keep weekends and evenings free",
        "keep evenings and sundays free",
        "no work in the evenings or on weekends",
        "no work on weekday evenings or weekends",
        "no work on weekends and evenings",
        "no work on sundays and in the evening",
        "no work after 9 or on the weekend",
    ],
)
def test_evenings_and_whole_days_are_two_rules(text: str) -> None:
    """ "Keep evenings and weekends free" kept only the weekend's evenings: weekday evenings and Sunday's daytime stayed
    open to work."""
    assert read(text)[0] is None


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("keep friday and saturday evenings free", "Keep Fri, Sat 5pm–10pm free"),
        ("no work in the evening on weekends", "No work between 5pm and 10pm on weekends"),
        ("no work on sunday mornings", "Keep Sun 8am–12pm free"),
    ],
)
def test_the_evenings_of_some_days_are_one_rule(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    "text", ["no homework after 9pm the night before an exam", "no hw after 9pm the night before my exam"]
)
def test_homework_the_night_before_is_not_all_work(text: str) -> None:
    """It kept the studying for that exam out too."""
    assert read(text)[0] is None


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no more than 2 hours a day on math", "At most 2 h of math a day"),
        ("no more than 2 hours a day of math", "At most 2 h of math a day"),
        ("at most 2 hours a day of reading", "At most 2 h of reading a day"),
        ("max 2h/day reading", "At most 2 h of reading a day"),
        ("no more than 2 hours a day doing homework", "At most 2 h of homework a day"),
        ("3 hours max of deep work a day", "At most 3 h of deep work a day"),
        ("limit me to 2 hours a day of reading", "At most 2 h of reading a day"),
        ("don't spend more than 2 hours a day on math", "At most 2 h of math a day"),
        ("no more than 2 hours a day on math on weekends", "At most 2 h of math a day on weekends"),
        ("no more than 4 hours of work per weekday", "At most 4 h a day on weekdays"),
        # as before
        ("at most 2 hours of math a day", "At most 2 h of math a day"),
        ("at most 2 hours a day for math", "At most 2 h of math a day"),
        ("at most 6 hours a day", "At most 6 h a day"),
        ("at most 6 hours a day on weekends", "At most 6 h a day on weekends"),
    ],
)
def test_a_limit_on_one_subject_is_never_a_limit_on_all_work(text: str, want: str) -> None:
    """ "No more than 2 hours a day on math" left two hours a day for everything."""
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no work from 10pm to 6", "No work between 10pm and 6am"),
        ("no work 10pm-6", "No work between 10pm and 6am"),
        ("no work between midnight and 6", "No work between 12am and 6am"),
        ("no work from 11pm to 8", "No work between 11pm and 8am"),
        ("work from 8pm to 12", "Work between 8pm and 12am"),
        ("homework from 7pm to 12", "Homework between 7pm and 12am"),
        ("work from 9pm to 1", "Work between 9pm and 1am"),
        ("keep 10pm to 6 free", "Keep every day 10pm–6am free"),
        # as before
        ("no work from 6pm to 10", "No work between 6pm and 10pm"),
        ("no work from noon to 1", "No work between 12pm and 1pm"),
        ("work from 9am to 5", "Work between 9am and 5pm"),
        ("work from 9am to 12", "Work between 9am and 12pm"),
    ],
)
def test_a_range_ends_the_first_time_its_hour_comes_round(text: str, want: str) -> None:
    """ "From 10pm to 6" ran on to 6pm: 20 of the day's 24 hours."""
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("i want my evenings free to see friends", "Keep every day 5pm–10pm free"),
        ("free time in the evenings with friends", "Keep every day 5pm–10pm free"),
        ("i want free time from 6 to 8pm for friends", "Keep every day 6pm–8pm free"),
        ("i want my mornings free for sunrise walks", "Keep every day 8am–12pm free"),
        ("keep friday evenings free for friends", "Keep Fri 5pm–10pm free"),
    ],
)
def test_friends_are_not_friday(text: str, want: str) -> None:
    assert said(text) == want


def test_the_night_before_quizzes_finds_a_quiz() -> None:
    """The one of "quizzes" was worked out as "quizze", which no event is called."""
    assert with_singulars(["quizzes"]) == ["quizzes", "quiz"]
    assert with_singulars(["math quizzes"]) == ["math quizzes", "math quiz"]
    reading, strength = read("no work after 10pm the night before quizzes")
    assert reading is not None
    assert "quiz" in spec(reading, strength, "x", [], KINDS)["params"]["titles"]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("keep weekends for family", "No work on weekends"),
        ("keep sundays for church", "No work on Sun"),
        ("save sundays for family", "No work on Sun"),
        ("reserve saturdays for friends", "No work on Sat"),
        ("keep sundays for rest", "No work on Sun"),
        ("evenings are for family", "Keep every day 5pm–10pm free"),
        ("my evenings are for my family", "Keep every day 5pm–10pm free"),
        # a kind of work, or what may be a task of yours, keeps to its days as before
        ("keep weekends for essays", "Essays only on weekends"),
        ("keep saturdays for gym", "Gym only on Sat"),
    ],
)
def test_a_day_for_your_family_is_a_day_without_work(text: str, want: str) -> None:
    """Read as a rule about tasks called "Family"."""
    assert said(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no dinner until 7", "Dinner after 7pm"),
        ("dinner between 7 and 9", "Dinner between 7pm and 9pm"),
        ("dinner 7-9", "Dinner between 7pm and 9pm"),
        ("dinner after 7", "Dinner after 7pm"),
        ("breakfast between 7 and 9", "Breakfast between 7am and 9am"),
        ("no breakfast until 9", "Breakfast after 9am"),
    ],
)
def test_dinner_is_in_the_evening(text: str, want: str) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "don't let me stay up working until 1",
        "don't keep me up until 1",
        "i don't want to be up working until 1",
        "i don't want to work until 2am",
        "i hate working until midnight",
        "don't make me work until midnight",
        "never work until 1am",
    ],
)
def test_not_working_that_late_is_not_starting_then(text: str) -> None:
    """ "Don't let me stay up working until 1" was no work before 1pm."""
    assert read(text)[0] is None


def test_not_working_until_a_morning_hour_is_starting_then() -> None:
    assert said("i don't want to work until 10") == "No work before 10am"


@pytest.mark.parametrize(
    "text",
    [
        "less reading on weekends",
        "less homework on sundays",
        "more math on fridays",
        "fewer chores on weekdays",
        "work less in the evenings",
        "no more than usual on fridays",
    ],
)
def test_less_of_something_is_no_rule_about_a_task_called_less(text: str) -> None:
    assert read(text)[0] is None


def test_less_work_is_still_a_days_pace() -> None:
    assert said("study less on fridays") == "Easy on Fridays"
    assert said("less work on fridays") == "Easy on Fridays"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("no work after 3 the day before my exam", "No work after 3pm the night before Exam"),
        ("no work after 2 the day before my exam", "No work after 2pm the night before Exam"),
        ("no work after 12 the day before my exam", "No work after 12pm the night before Exam"),
        ("the day before my exam, nothing after 3", "No work after 3pm the night before Exam"),
        ("no work after 1 the night before my exam", "No work after 1am the night before Exam"),
        ("no work after 3 the afternoon before my exam", None),  # was every day, with the exam gone
        ("no work after 10 the morning before my exam", None),
    ],
)
def test_the_day_before_has_an_afternoon(text: str, want: str | None) -> None:
    assert said(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "no meetings before 10am",
        "no meetings or calls before 10am",
        "no meetings, calls or classes before 10am",
        "skip class on fridays",
        "no classes on fridays",
    ],
)
def test_events_named_together_are_events_too(text: str) -> None:
    """Friday never moves your calendar's events: the rule was saved and did nothing."""
    assert read(text)[0] is None


@pytest.mark.parametrize("text", ["keep saturday mornings free", "keep sundays free", "make friday evenings lighter"])
def test_time_kept_free_is_free_of_all_work(text: str) -> None:
    """Typing "reading" as what the rule is about kept only readings out, and its words stayed "Keep Sat 8am–12pm
    free". A rule about readings alone is said so: "no reading on saturday mornings"."""
    found = read(text)[0]
    assert found is not None
    assert found.kind == "free"
    changed = with_overrides(found, {"subject": "reading", "days": ["sun"]})
    assert changed.subject == "work"
    assert changed.days == ("sun",)  # the other boxes still count
    assert spec(changed, "Prefer", "x", [], KINDS)["scope"] == spec(found, "Prefer", "x", [], KINDS)["scope"]


def test_right_before_a_class_is_not_close_to_a_due() -> None:
    """ "Gym right before class" was a rule about tasks called both, which none is."""
    assert read("gym right before class")[0] is None
    assert said("seminar readings right before the seminar") == "Seminar readings as close to Seminar as possible"
    assert said("study right before exams") is not None
