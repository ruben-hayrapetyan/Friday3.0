"""An exam changed after it's made (6 Dec, the user: "when i click on an exam, after making it i can't change the date,
and i can't delte it"): moved, its prep due at it moves with it, prep due earlier stays unless the exam now comes
before it; deleted, its open prep goes with it. Each in one command, so one Undo puts all of it back. The same for any
event with work made before it (a reading before a class moves with the class); deleting an event that isn't an exam
leaves the work before it alone."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app

PRELIM = "2026-10-23T19:30"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def item(app: App, item_id: int) -> dict:
    return app.do("item", id=item_id)["item"]


def exam_with_prep(app: App) -> dict[str, int]:
    exam = app.do("add", title="MATH 2940 Prelim 2", preset="Exam", start=PRELIM, end="2026-10-23T21:00")["item"]["id"]
    at = app.do("add", title="Practice prelim", preset="Exam prep", due=PRELIM, duration_min=90, before=[exam])
    early = app.do("add", title="Study guide", preset="Exam prep", due="2026-10-21T23:59", duration_min=60,
                   before=[exam])  # fmt: skip
    done = app.do("add", title="Old quiz review", preset="Exam prep", due=PRELIM, duration_min=30, before=[exam])
    app.do("done", id=done["item"]["id"])
    other = app.do("add", title="Laundry", duration_min=30, due="2026-10-24T12:00")
    return {"exam": exam, "at": at["item"]["id"], "early": early["item"]["id"], "done": done["item"]["id"],
            "other": other["item"]["id"]}  # fmt: skip


def dues(app: App, ids: dict[str, int]) -> dict[str, str | None]:
    return {k: item(app, v)["due"] for k, v in ids.items() if k != "exam"}


def test_an_exam_moved_later_takes_its_prep_due_at_it_and_leaves_the_earlier_one(app: App) -> None:
    ids = exam_with_prep(app)
    before = dues(app, ids)
    moved = app.full("edit", payload={"id": ids["exam"], "start": "2026-10-26T09:00", "end": "2026-10-26T10:30"},
                     provisional=False)  # fmt: skip
    assert (item(app, ids["exam"])["start"], item(app, ids["exam"])["end"]) == ("2026-10-26T09:00", "2026-10-26T10:30")
    after = dues(app, ids)
    assert after["at"] == "2026-10-26T09:00"  # by the exam: still by the exam
    assert after["early"] == before["early"] and after["done"] == before["done"] and after["other"] == before["other"]
    [found] = app.do("exams")
    assert {p["item"]["title"] for p in found["prep"]} >= {"Practice prelim", "Study guide"}
    app.do("undo", command_id=moved.command_id)
    assert item(app, ids["exam"])["start"] == PRELIM and dues(app, ids) == before


def test_an_exam_moved_before_a_preps_own_due_has_that_prep_due_at_it(app: App) -> None:
    ids = exam_with_prep(app)
    app.do("edit", id=ids["exam"], start="2026-10-21T08:00", end="2026-10-21T09:30")
    after = dues(app, ids)
    assert after["at"] == "2026-10-21T08:00" and after["early"] == "2026-10-21T08:00"


def test_renaming_an_exam_moves_nothing(app: App) -> None:
    ids = exam_with_prep(app)
    before = dues(app, ids)
    app.do("edit", id=ids["exam"], title="MATH 2940 Prelim 2 (room change)")
    assert item(app, ids["exam"])["title"] == "MATH 2940 Prelim 2 (room change)" and dues(app, ids) == before


def test_a_reading_before_a_class_moves_with_the_class(app: App) -> None:
    lecture = app.do("add", title="CS 2800 Lecture", preset="Class", start="2026-10-22T10:00", end="2026-10-22T11:00")
    reading = app.do("add", title="Read ch 4", due="2026-10-22T10:00", duration_min=60, before=[lecture["item"]["id"]])
    app.do("edit", id=lecture["item"]["id"], start="2026-10-23T10:00", end="2026-10-23T11:00")
    assert item(app, reading["item"]["id"])["due"] == "2026-10-23T10:00"


def test_an_exam_deleted_takes_its_open_prep_and_undo_brings_all_back(app: App) -> None:
    ids = exam_with_prep(app)
    gone = app.full("drop", payload={"id": ids["exam"]}, provisional=False)
    status = {k: item(app, v)["status"] for k, v in ids.items()}
    assert status == {"exam": "dropped", "at": "dropped", "early": "dropped", "done": "done", "other": "todo"}
    assert app.do("exams") == []
    app.do("undo", command_id=gone.command_id)
    assert {k: item(app, v)["status"] for k, v in ids.items()} == {"exam": "todo", "at": "todo", "early": "todo",
                                                                    "done": "done", "other": "todo"}  # fmt: skip
    assert [p["item"]["title"] for p in app.do("exams")[0]["prep"]] != []


def test_deleting_an_event_that_isnt_an_exam_leaves_the_work_before_it(app: App) -> None:
    lecture = app.do("add", title="CS 2800 Lecture", preset="Class", start="2026-10-22T10:00", end="2026-10-22T11:00")
    reading = app.do("add", title="Read ch 4", due="2026-10-22T10:00", duration_min=60, before=[lecture["item"]["id"]])
    app.do("drop", id=lecture["item"]["id"])
    assert item(app, reading["item"]["id"])["status"] == "todo"


def test_deleting_a_prep_or_a_task_drops_only_it(app: App) -> None:
    ids = exam_with_prep(app)
    app.do("drop", id=ids["at"])
    assert item(app, ids["exam"])["status"] == "todo" and item(app, ids["early"])["status"] == "todo"


def test_an_exam_deleted_while_you_time_its_prep_stops_the_timer(app: App) -> None:
    """24 Dec, the audit: the prep was deleted with its exam, and went on being what you're doing now until you stopped
    it by hand. Its time is kept, as when the prep itself is deleted; a timer on anything else goes on."""
    ids = exam_with_prep(app)
    app.do("start", id=ids["at"])
    app.do("start", id=ids["other"], alongside=True)
    app.at("2026-10-19T09:40").do("drop", id=ids["exam"])
    assert [t["item_id"] for t in app.table("timer")] == [ids["other"]]
    assert [(p["item_id"], p["minutes"]) for p in app.table("progress")] == [(ids["at"], 40)]
