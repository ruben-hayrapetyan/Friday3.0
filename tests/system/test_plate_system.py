"""The first minute's box (tests/features.toml: setup), the whole pipeline: a real `fridayd serve` reads each line as
you write it, then adds them all with your hours."""

from collections.abc import Iterator

import pytest

from tests.system.test_beat_plan_system import Friday


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("plate"))
    yield server
    server.stop()


def test_a_line_is_read_and_one_in_doubt_asks(friday: Friday) -> None:
    essay = friday.q("plate_line", text="History essay 3h due Friday")
    assert (essay["kind"], essay["title"], essay["minutes"], essay["doubt"]) == ("plan", "History essay", 180, None)
    assert friday.q("plate_line", text="Study group 7-9")["doubt"] == "Which day is Study group?"
    assert friday.q("plate_line", text="Study group 7-9", day="tue")["doubt"] is None


def test_all_of_it_is_added_with_your_hours_in_one_go(friday: Friday) -> None:
    lines = [{"text": "Statistics MWF 10-10:50"}, {"text": "History essay 3h due Friday"}]
    friday.c("plate_save", lines=lines, wake="07:00", bedtime="23:00", most_hours=4)
    assert friday.q("setup")["done"] is True
    assert "History essay" in [i["title"] for i in friday.q("items")]
    settings = friday.q("settings")
    assert (settings["sleep"]["mon"]["wake"], settings["daily_cap"]["mon"]) == ("07:00", 4)


def test_a_question_left_open_adds_nothing(friday: Friday) -> None:
    before = [i["title"] for i in friday.q("items")]
    lines = [{"text": "Gym clothes 1h due Friday"}, {"text": "Haircut 3pm"}]
    hours = {"wake": "07:00", "bedtime": "23:00", "most_hours": 4}
    answer = friday.http.post("/api/c/plate_save", json={"lines": lines, **hours})
    assert answer.status_code == 422 and "Which day is Haircut?" in answer.text
    assert [i["title"] for i in friday.q("items")] == before
