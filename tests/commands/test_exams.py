"""Exams ahead with their prep, for the Projects & exams page."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def prelim(app: App, title: str = "MATH 2940 Prelim 2", day: str = "2026-10-23") -> int:
    exam = app.do("add", title=title, preset="Exam", start=f"{day}T19:30", end=f"{day}T21:00")
    return exam["item"]["id"]


def test_an_exam_lists_the_prep_made_before_it_and_its_courses_exam_prep_due_at_it(app: App) -> None:
    exam = prelim(app)
    guide = app.do("add", title="Study guide", preset="Exam prep", due="2026-10-22T23:59", duration_min=120,
                   before=[exam])["item"]  # fmt: skip
    practice = app.do("add", title="MATH 2940 practice prelim", preset="Exam prep", due="2026-10-23T19:30",
                      duration_min=90)["item"]  # fmt: skip
    app.do("add", title="CS 2800 practice prelim", preset="Exam prep", due="2026-10-23T19:30", duration_min=60)
    app.do("add", title="Laundry", duration_min=60)
    [found] = app.do("exams")
    assert found["item"]["id"] == exam and found["item"]["event_kind"] == "exam"
    assert [p["item"]["id"] for p in found["prep"]] == [guide["id"], practice["id"]]
    assert (found["remaining_min"], found["status"]) == (210, "unplanned")
    app.do("replan")
    planned = app.do("exams")[0]
    assert planned["status"] == "on_track" and planned["planned_finish"] <= "2026-10-23T19:30"


def test_ticked_off_prep_counts_its_length_and_the_exam_is_ready(app: App) -> None:
    exam = prelim(app)
    guide = app.do("add", title="Study guide", preset="Exam prep", due="2026-10-23T19:30", duration_min=120,
                   before=[exam])["item"]  # fmt: skip
    app.do("done", id=guide["id"])
    found = app.do("exams")[0]
    assert (found["status"], found["done_min"], found["remaining_min"]) == ("ready", 120, 0)


def test_an_exam_without_prep_shows_and_other_events_dont(app: App) -> None:
    prelim(app, "CS 2800 Prelim 2", "2026-10-28")
    app.do("add", title="CS 2800 Lecture", preset="Class", start="2026-10-20T10:00", end="2026-10-20T11:00")
    app.do("add", title="Gone exam", preset="Exam", start="2026-10-18T10:00", end="2026-10-18T11:00")
    assert [(e["item"]["title"], e["status"], e["prep"]) for e in app.do("exams")] == [
        ("CS 2800 Prelim 2", "no_prep", [])
    ]


def test_exam_focus_says_when_other_courses_start_waiting(app: App) -> None:
    prelim(app)
    assert app.do("exams")[0]["focus_from"] is None
    app.do("rule_add", text="focus on exams 2 days before")  # a rule since 14 Nov
    assert app.do("exams")[0]["focus_from"] == "2026-10-21T19:30"


# 23 Dec, the audit: MATH 2940's prep, due nearer MATH 1920's exam, was listed under that one (both are "math"), and
# deleting or moving the 1920 exam dropped or moved the 2940 prep. The course numbers decide, as in the plan.


def listed(app: App) -> dict[str, list[str]]:
    return {e["item"]["title"]: [p["item"]["title"] for p in e["prep"]] for e in app.do("exams")}


@pytest.mark.parametrize("tag", [None, "School"])
def test_prep_goes_to_its_own_courses_exam_though_another_is_nearer(app: App, tag: str | None) -> None:
    other = prelim(app, "MATH 1920 Prelim", "2026-10-26")
    prelim(app, "MATH 2940 Prelim", "2026-10-29")
    prep = app.do("add", title="MATH 2940 prelim prep", preset="Exam prep", due="2026-10-27T12:00", duration_min=60)
    if tag:  # both under one tag for school: the tag doesn't say which course
        for row in app.table("items"):
            app.do("edit", id=row["id"], area=tag)
    assert listed(app) == {"MATH 1920 Prelim": [], "MATH 2940 Prelim": ["MATH 2940 prelim prep"]}
    due = lambda: next(r for r in app.table("items") if r["id"] == prep["item"]["id"])  # noqa: E731
    app.do("edit", id=other, start="2026-10-21T19:30", end="2026-10-21T21:00")
    assert due()["due_utc"] == "2026-10-27T16:00Z"
    app.do("drop", id=other)
    assert due()["status"] == "todo"


def test_prep_whose_own_exam_isnt_there_is_no_other_courses(app: App) -> None:
    prelim(app, "MATH 1920 Prelim", "2026-10-26")
    app.do("add", title="MATH 2940 prelim prep", preset="Exam prep", due="2026-10-26T12:00", duration_min=60)
    assert listed(app) == {"MATH 1920 Prelim": []}


def test_prep_that_gives_no_number_still_goes_by_its_department_or_tag(app: App) -> None:
    prelim(app, "MATH 2940 Prelim", "2026-10-29")
    app.do("add", title="Math prelim prep", preset="Exam prep", due="2026-10-29T12:00", duration_min=60)
    exam = prelim(app, "Linear algebra final", "2026-11-05")
    app.do("edit", id=exam, area="Algebra")
    app.do(
        "add", title="Practice problems", preset="Exam prep", due="2026-11-05T12:00", duration_min=60, area="Algebra"
    )
    assert listed(app) == {"MATH 2940 Prelim": ["Math prelim prep"], "Linear algebra final": ["Practice problems"]}


# 24 Dec, the audit: a licensing exam five months off was added ("Exam and its prep added"), then on no page, as
# only a term ahead was listed; and one moved past that left the page, its popup closing over it.


def test_an_exam_you_made_is_listed_however_far_off(app: App) -> None:
    far = prelim(app, "Licensing exam", "2027-05-14")
    app.do("add", title="Study guide", preset="Exam prep", due="2027-05-13T23:59", duration_min=120, before=[far])
    near = prelim(app, "CS 2800 Prelim 2", "2026-10-28")
    assert listed(app) == {"CS 2800 Prelim 2": [], "Licensing exam": ["Study guide"]}
    app.do("edit", id=near, start="2027-11-02T19:30", end="2027-11-02T21:00")  # moved, it stays too
    assert list(listed(app)) == ["Licensing exam", "CS 2800 Prelim 2"]


def test_a_repeating_one_you_made_is_listed_for_the_term_only(app: App) -> None:
    app.do("add", title="Quiz", preset="Exam", start="2026-10-23T10:00", end="2026-10-23T10:20", every="week")
    days = [e["item"]["start"][:10] for e in app.do("exams")]
    assert days[0] == "2026-10-23" and days[-1] < "2027-02-20"
