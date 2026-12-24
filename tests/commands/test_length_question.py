"""One question about a length, when it matters (24 Dec, change 7, as the user approved it drawn): asked in the Inbox
only when the long end of the range Friday gave means something can't be on time, once for each to-do. Left alone, or
"Not sure", Friday plans the most likely length. Whole system, Monday 19 Oct 2026, 9am."""

from pathlib import Path
from typing import Any

import pytest

from friday.core.items import FieldError
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_combined_edges import planned_minutes, timed


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def busy(app: App, start: str, end: str) -> int:
    return app.do("add", title="Field trip", when="fixed", start=f"2026-10-19T{start}", end=f"2026-10-19T{end}")[
        "item"
    ]["id"]


def lab(app: App, title: str = "Lab 6", **more: Any) -> dict[str, Any]:
    """Two hours, most likely, of an Assignment's usual; nothing timed yet, so up to more than five."""
    given = {"title": title, "preset": "Assignment", "due": "2026-10-19T17:00", "firmness": "hard"} | more
    return app.do("add", **given)["item"]


def asked(app: App) -> list[dict[str, Any]]:
    replan(app.conn, app.now_utc)
    return waiting(app)


def waiting(app: App) -> list[dict[str, Any]]:
    return [d for d in app.do("status")["decisions"] if d["kind"] == "length"]


def answer(app: App, question: dict[str, Any], option: str) -> str:
    return app.do("conflict_resolve", key=question["key"].removeprefix("learned:"), option=option)["message"]


def test_asked_when_the_long_end_cant_be_done_in_time(app: App) -> None:
    busy(app, "10:00", "14:00")  # four hours are left before 5pm: enough for two, not for five and more
    made = lab(app)
    least, most = made["estimate"]["range"]
    assert (made["duration_min"], least, most) == (120, 30, 330)
    (question,) = asked(app)
    assert question["title"] == "How long is Lab 6?"
    assert question["detail"] == "Anywhere from 30 min to 5h 30m. At 5h 30m it isn't done by Mon, Oct 19, 5pm."
    assert [o["label"] for o in question["options"]] == ["About 30 min", "About 2h", "About 5h 30m", "Not sure"]
    assert question["item_id"] == made["id"]


def test_not_asked_when_every_length_fits(app: App) -> None:
    lab(app)  # nothing else until 5pm: all eight hours
    assert asked(app) == []


@pytest.mark.parametrize("sure", [{"duration_min": 120}, {"firmness": "soft"}, {"due": "2026-10-23T17:00"}])
def test_not_asked_about_what_you_said_or_can_wait(app: App, sure: dict[str, Any]) -> None:
    busy(app, "10:00", "14:00")
    lab(app, **sure)
    assert asked(app) == []


def test_asked_when_its_other_work_that_would_be_late(app: App) -> None:
    lab(app)
    app.do("add", title="Essay", preset="Assignment", due="2026-10-19T17:00", firmness="hard", duration_min=240)
    (question,) = asked(app)
    assert question["detail"].endswith("At 5h 30m not everything due by then is on time.")


def test_a_length_you_say_is_yours_and_planned(app: App) -> None:
    busy(app, "10:00", "14:00")
    made = lab(app)
    (question,) = asked(app)
    assert answer(app, question, "330") == "Lab 6 is 5h 30m now, yours"
    now = app.do("item", id=made["id"])["item"]
    assert (now["duration_min"], now["length_by"]) == (330, "you")
    assert asked(app) == []


def test_not_sure_keeps_the_most_likely_and_isnt_asked_again(app: App) -> None:
    busy(app, "10:00", "14:00")
    made = lab(app)
    (question,) = asked(app)
    assert answer(app, question, "unsure") == "Planned at 2h, as early as it fits"
    assert app.do("item", id=made["id"])["item"]["duration_min"] == 120
    app.now_utc += 30
    assert asked(app) == []
    with pytest.raises(FieldError):
        answer(app, question, "120")


def test_one_question_at_a_time_the_soonest_due_first(app: App) -> None:
    busy(app, "10:00", "14:00")
    second, first = lab(app, "Lab B"), lab(app, "Lab A", due="2026-10-19T16:30")
    assert [q["item_id"] for q in asked(app)] == [first["id"]]
    answer(app, asked(app)[0], "unsure")
    assert [q["item_id"] for q in asked(app)] == [second["id"]]


def test_gone_once_its_done_or_its_length_is_yours_before_the_next_plan(app: App) -> None:
    busy(app, "10:00", "14:00")
    made = lab(app)
    assert asked(app)
    app.do("edit", id=made["id"], duration_min=60)
    assert waiting(app) == []


def test_what_the_other_answers_are_isnt_accepted(app: App) -> None:
    busy(app, "10:00", "14:00")
    lab(app)
    with pytest.raises(FieldError):
        answer(app, asked(app)[0], "900")


# 25 Dec, looked at in a browser: "About 4h 15m", the longest Friday gave, was planned as 6h: "you run about 1.4× on
# Assignment". That margin is for lengths you guess; Friday's range is already from what your work took


def planned(app: App, item_id: int) -> int:
    replan(app.conn, app.now_utc)
    return planned_minutes(app, item_id)


def runs_over(app: App) -> dict[str, Any]:
    """Assignments take you a third longer than you say, and one of them has to be asked about."""
    timed(app, 6, 60, 80, area="", preset="Assignment")
    busy(app, "10:00", "14:30")
    return lab(app, "Welding: 8 problems")


def test_a_length_picked_from_fridays_range_is_planned_as_picked(app: App) -> None:
    made = runs_over(app)
    (question,) = asked(app)
    most = question["options"][-2]["id"]
    answer(app, question, most)
    item = app.do("item", id=made["id"])["item"]
    assert (item["duration_min"], item["length_by"], item["cushion"]) == (int(most), "you", 1.0)
    app.do("edit", id=made["id"], title="Welding, 8 problems", due="2026-10-23T17:00")  # still the one you picked
    assert app.do("item", id=made["id"])["item"]["cushion"] == 1.0
    assert planned(app, made["id"]) == int(most)


def test_a_length_you_type_after_it_has_your_margin_again(app: App) -> None:
    made = runs_over(app)
    (question,) = asked(app)
    answer(app, question, question["options"][-2]["id"])
    app.do("edit", id=made["id"], duration_min=60, due="2026-10-23T17:00")
    assert app.do("item", id=made["id"])["item"]["cushion"] == pytest.approx(1.33, abs=0.01)
    assert planned(app, made["id"]) == 90  # 80, in quarter hours


def test_not_sure_leaves_it_fridays_with_no_margin(app: App) -> None:
    made = runs_over(app)
    (question,) = asked(app)
    answer(app, question, "unsure")
    item = app.do("item", id=made["id"])["item"]
    assert (item["length_by"], item["cushion"]) == ("friday", 1.0)
