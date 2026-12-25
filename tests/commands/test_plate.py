"""The first minute (change 1, drawn 25 Dec): everything on your plate typed in one box, a line each, in whatever order
the words come; each line's reading shown beside it, and a question where only you can tell. Black box: what each line
is read as, and the week it makes."""

from pathlib import Path
from types import SimpleNamespace as Read

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app

HOURS = {"wake": "08:00", "bedtime": "23:00", "most": 6}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday, 19 Oct 2026, 9:00 AM


def said(app: App, line: str, day: str | None = None) -> str:
    """What the box shows beside a line."""
    r = Read(**app.do("plate_line", text=line, day=day))
    if r.doubt:
        return r.doubt
    when = " ".join(["Mon Tue Wed Thu Fri Sat Sun".split()[d] for d in r.days])
    if r.kind == "plan":
        return f"{r.title} | {'~' if r.guessed else ''}{r.minutes}m" + (f" due {r.due}" if r.due else "")
    return f"{r.title} | {r.kind} {when} {r.start}-{r.end}"


@pytest.mark.parametrize(("line", "reads"), [
    ("Statistics MWF 10-10:50", "Statistics | every Mon Wed Fri 10:00-10:50"),
    ("Soccer practice Tue Thu 4-5:30", "Soccer practice | every Tue Thu 16:00-17:30"),
    ("Biology lab Wednesday 1-4", "Biology lab | every Wed 13:00-16:00"),
    ("History essay 3h due Friday", "History essay | 180m due 2026-10-23T23:59"),
    ("Dentist Tuesday 2", "Dentist | once Tue 14:00-15:00"),
    ("Work 9-5 weekdays", "Work | every Mon Tue Wed Thu Fri 09:00-17:00"),
    ("Work 7-3 weekdays", "Work | every Mon Tue Wed Thu Fri 07:00-15:00"),
    ("Yoga 7am mon wed", "Yoga | every Mon Wed 07:00-08:00"),
    ("Tuesdays and Thursdays 11:30-12:45 Chem lecture", "Chem lecture | every Tue Thu 11:30-12:45"),
    ("Seminar TTh 6-8", "Seminar | every Tue Thu 18:00-20:00"),
    ("piano lesson saturday at 11", "piano lesson | once Sat 11:00-12:00"),
    ("Orgo exam Thursday 7-9pm", "Orgo exam | once Thu 19:00-21:00"),
    ("chem midterm Oct 28 7pm", "chem midterm | once Wed 19:00-20:00"),
    ("gym every day 6am-7am", "gym | every Mon Tue Wed Thu Fri Sat Sun 06:00-07:00"),
])  # fmt: skip
def test_a_line_is_read_whatever_the_order_of_its_words(app: App, line: str, reads: str) -> None:
    assert said(app, line) == reads


@pytest.mark.parametrize(("line", "title"), [
    ("Problem set Tuesday 2", "Problem set 2"), ("read chapter 7-9", "read chapter 7-9"),
    ("problems 4-8 due thursday", "problems 4-8"), ("Homework 2 due friday", "Homework 2"), ("essay", "essay"),
])  # fmt: skip
def test_a_number_that_isnt_a_time_stays_in_the_name(app: App, line: str, title: str) -> None:
    read = Read(**app.do("plate_line", text=line))
    assert (read.kind, read.title, read.doubt) == ("plan", title, None)


def test_a_time_with_no_day_is_asked_about_and_the_answer_settles_it(app: App) -> None:
    assert said(app, "Study group 7-9") == "Which day is Study group?"
    assert said(app, "Study group 7-9", "tue") == "Study group | once Tue 19:00-21:00"
    assert said(app, "Haircut 3pm") == "Which day is Haircut?"
    assert app.do("plate_line", text="Study group 7-9")["title"] == "Study group", "beside the question as it's asked"
    assert said(app, "7-9") == "Which day is 7-9?"
    assert said(app, "Haircut 3pm", "sat") == "Haircut | once Sat 15:00-16:00"


def test_a_length_friday_guessed_says_so(app: App) -> None:
    assert said(app, "Stats problem set due Thursday").startswith("Stats problem set | ~")


def test_the_whole_plate_is_added_at_once_with_your_hours_and_undone_at_once(app: App) -> None:
    lines = [{"text": t} for t in ("Statistics MWF 10-10:50", "History essay 3h due Friday", "Dentist Tuesday 2")]
    lines.append({"text": "Study group 7-9", "day": "tue"})
    done = app.full("plate_save", payload={"lines": lines, "hours": HOURS})
    assert {i["title"] for i in app.table("items")} >= {"Statistics", "History essay", "Dentist", "Study group"}
    settings = app.do("settings")
    assert {(n["wake"], n["bedtime"]) for n in settings["sleep"].values()} == {("08:00", "23:00")}
    assert set(settings["daily_cap"].values()) == {6}
    assert app.do("setup")["done"]
    app.do("undo", command_id=done.command_id)
    assert app.table("items") == []
    assert app.do("settings")["sleep"]["mon"]["bedtime"] == "23:30", "and your hours as they were"


def test_what_you_read_is_what_is_added(app: App) -> None:
    app.do("plate_save", lines=[{"text": "Work 9-5 weekdays"}, {"text": "Dentist Tuesday 2"}], hours=HOURS)
    on = {(i["title"], i["start_utc"], i["end_utc"]) for i in app.table("items") if i["start_utc"] < "2026-10-24"}
    assert ("Dentist", "2026-10-20T18:00Z", "2026-10-20T19:00Z") in on
    assert {(start, end) for title, start, end in on if title == "Work"} == {
        (f"2026-10-{d}T13:00Z", f"2026-10-{d}T21:00Z") for d in (19, 20, 21, 22, 23)
    }


def test_a_question_left_open_stops_it_and_nothing_is_added(app: App) -> None:
    lines = [{"text": "History essay 3h due Friday"}, {"text": "Study group 7-9"}]
    with pytest.raises(FieldError, match="Which day is Study group"):
        app.do("plate_save", lines=lines, hours=HOURS)
    assert app.do("items") == []


def test_blank_lines_and_no_lines_are_nothing(app: App) -> None:
    app.do("plate_save", lines=[{"text": "  "}, {"text": "essay due friday"}], hours=HOURS)
    assert [i["title"] for i in app.do("items")] == ["essay"]


def test_one_line_added_later_leaves_your_hours_alone(app: App) -> None:
    before = app.do("settings")
    done = app.full("plate_save", payload={"lines": [{"text": "Haircut 3pm", "day": "sat"}]})
    assert done.result["message"] == "Added Haircut"
    assert app.do("settings") == before and app.do("setup")["done"] is False


def test_it_says_what_was_added(app: App) -> None:
    for text, said in (("Work 9-5 weekdays", "Added Work"), ("essay due friday", "Added essay")):
        assert app.do("plate_save", lines=[{"text": text}])["message"] == said
    assert app.do("plate_save", lines=[{"text": "a"}, {"text": "b"}])["message"] == "Added 2 things"
