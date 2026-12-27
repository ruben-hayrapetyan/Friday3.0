"""Two whens joined in one sentence are a rule for each (24 Dec, the user's answer: "Keep evenings and weekends free"
makes the two rules; Friday had asked what was meant, as read as one it kept only the weekend's evenings). Glass box on
`read_all`; how they're previewed, added and taken back is in tests/commands/test_chained_rules.py."""

import pytest

from friday.core.rule_text import read, read_all, sentence

FREE_BOTH = ["Keep every day 5pm–10pm free", "Keep weekends free"]
NO_WORK_BOTH = ["No work between 5pm and 10pm", "No work on weekends"]


def rules(text: str) -> list[str]:
    return [sentence(r) for r in read_all(text)[0]]


@pytest.mark.parametrize(
    "text",
    [
        "Keep evenings and weekends free",
        "keep my evenings and weekends free",
        "keep evenings & weekends free",
        "keep evenings and my weekends free",
        "please keep the evenings and the weekends free",
        "keep evenings and weekends clear",
        "keep evenings and weekends free of work",
        "I want my evenings and weekends free",
        "evenings and weekends free",
        "free evenings and weekends",
        "leave evenings and weekends free",
        "evenings and weekends off",
        "I want evenings and weekends off",
        "take evenings and weekends off",
        "keep evenings and weekends off",
        "Evenings and weekends off, please",
        "evenings and wknds off",
    ],
)
def test_evenings_and_weekends_free_are_two_rules(text: str) -> None:
    assert rules(text) == FREE_BOTH
    assert read(text)[0] is None  # as one rule, it says neither


@pytest.mark.parametrize(
    "text",
    [
        "no work on evenings or weekends",
        "No work evenings or weekends",
        "no work evenings and weekends",
        "no work in the evenings or on weekends",
        "no work in the evening and on the weekend",
        "don't work evenings or weekends",
        "I don't want to work evenings or weekends",
        "never work on evenings or weekends",
        "don't schedule anything on evenings or weekends",
        "no studying in the evenings or on weekends",
        "nothing in the evenings or on weekends",
        "evenings and weekends are off limits",
    ],
)
def test_no_work_on_evenings_or_weekends_are_two_rules(text: str) -> None:
    assert rules(text) == NO_WORK_BOTH


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("keep weekends and evenings free", FREE_BOTH[::-1]),  # in the order said
        ("no work on weekends and evenings", NO_WORK_BOTH[::-1]),
        ("keep evenings and sundays free", [FREE_BOTH[0], "Keep Sun free"]),
        ("keep mornings and weekends free", ["Keep every day 8am–12pm free", FREE_BOTH[1]]),
        ("no work on weekday evenings or weekends", ["Keep weekdays 5pm–10pm free", NO_WORK_BOTH[1]]),
        ("keep weekday evenings and weekends free", ["Keep weekdays 5pm–10pm free", FREE_BOTH[1]]),
        ("keep friday evening and saturday free", ["Keep Fri 5pm–10pm free", "Keep Sat free"]),
        ("keep evenings, saturdays and sundays free", None),  # a list: still one rule, or the AI's
        ("no homework on evenings or weekends", ["No homework between 5pm and 10pm", "No homework on weekends"]),
        ("no work on sundays and in the evening", ["No work on Sun", NO_WORK_BOTH[0]]),
        # a time and days, the same way
        ("no work after 10pm or on weekends", ["No work after 10pm", NO_WORK_BOTH[1]]),
        ("no work after 9 or on the weekend", ["No work after 9pm", NO_WORK_BOTH[1]]),
        ("no work before 9am or on sundays", ["No work before 9am", "No work on Sun"]),
        ("no work on sundays or after 22:00", ["No work on Sun", "No work after 10pm"]),
        ("No homework on weekends or before 9am", ["No homework on weekends", "Homework after 9am"]),
    ],
)
def test_each_half_reads_as_it_would_alone(text: str, want: list[str] | None) -> None:
    if want is None:
        assert len(rules(text)) < 2
    else:
        assert rules(text) == want


def test_said_strongly_both_are() -> None:
    assert read_all("never work on evenings or weekends")[1] == "Always"
    assert read_all("keep evenings and weekends free")[1] == "Prefer"


@pytest.mark.parametrize(
    "text",
    [
        # what must hold together isn't two rules: each half alone would shut the other out
        "only work in the evenings and on weekends",
        "work in the evenings and on weekends",
        "only work after 5pm or on weekends",
        "keep evenings and weekends for homework",
        "study on evenings and weekends",
        # an exception, or another rule beside it: whose it is isn't said
        "keep evenings and weekends free except fridays",
        "keep evenings and weekends free and no work before 9",
        "keep evenings and weekends free but go hard on mondays",
        "keep some evenings and weekends free",
        "an hour free every evening and weekend",
        "keep evenings and weekends free of homework",  # not free of all work, which is what each half would read as
    ],
)
def test_other_joined_whens_are_still_asked_about(text: str) -> None:
    assert len(rules(text)) < 2


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("keep friday and saturday evenings free", ["Keep Fri, Sat 5pm–10pm free"]),
        ("no work in the evening on weekends", ["No work between 5pm and 10pm on weekends"]),
        ("no work after 10pm on fridays and saturdays", ["No work after 10pm on Fri, Sat"]),
        ("keep saturdays and sundays free", ["Keep weekends free"]),
        ("keep evenings free", ["Keep every day 5pm–10pm free"]),
        ("weekends off", ["No work on weekends"]),
    ],
)
def test_one_rule_is_still_one(text: str, want: list[str]) -> None:
    assert rules(text) == want


# 25 Dec, the user's yes: "evenings off" said alone is understood, as it is beside "and weekends" (above).
EVENINGS = "Keep every day 5pm–10pm free"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("evenings off", EVENINGS),
        ("Evenings off, please", EVENINGS),
        ("my evenings off", EVENINGS),
        ("take evenings off", EVENINGS),
        ("take my evenings off", EVENINGS),
        ("I want evenings off", EVENINGS),
        ("I'd like to have my evenings off", EVENINGS),
        ("keep evenings off", EVENINGS),
        ("evenings are off", EVENINGS),
        ("evenings off from work", EVENINGS),
        ("evenings off work", EVENINGS),
        ("evenings off, I have rehearsal", EVENINGS),
        ("mornings off", "Keep every day 8am–12pm free"),
        ("nights off", "Keep every day 10pm–2am free"),
        ("friday evenings off", "Keep Fri 5pm–10pm free"),
        ("take friday evening off", "Keep Fri 5pm–10pm free"),
        ("every evening off", EVENINGS),
        ("take every friday evening off", "Keep Fri 5pm–10pm free"),
        ("weekday evenings off", "Keep weekdays 5pm–10pm free"),
        ("evenings off on weekdays", "Keep weekdays 5pm–10pm free"),
        ("evenings off on fridays", "Keep Fri 5pm–10pm free"),
        ("friday and saturday evenings off", "Keep Fri, Sat 5pm–10pm free"),  # it kept all of Friday free
        ("evenings off after 7pm", "No work after 7pm"),  # as it was: the time said is the evening's
    ],
)
def test_a_part_of_the_day_off_is_kept_free(text: str, want: str) -> None:
    assert rules(text) == [want]


@pytest.mark.parametrize("text", ["always take evenings off", "evenings off, no exceptions"])
def test_and_as_firmly_as_it_is_said(text: str) -> None:
    assert (rules(text), read_all(text)[1]) == ([EVENINGS], "Always")


@pytest.mark.parametrize(
    "text",
    [
        "no evenings off",  # it read as no work in the evenings, the other way round
        "no friday evenings off",
        "no weekends off",
        "no sundays off",
        "never take sundays off",
        "never take evenings off",
        "I don't want evenings off",
        "the evening off",  # one evening, and which isn't said
        "take the evening off",
        "an evening off",
        "one evening off a week",
        "two evenings off a week",
        "tomorrow evening off",
        "half my evenings off",
        "some evenings off",
        "evenings off from homework",  # not of all work
        "evenings off homework",
        "evenings off when I have rehearsal",
        "evenings off except when an exam is near",
        "switch evenings off",
    ],
)
def test_what_only_some_evenings_or_some_work_is_said_of_is_asked_about(text: str) -> None:
    assert rules(text) == []
