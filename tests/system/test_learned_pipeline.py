"""The switches for lengths from what you timed and for learned hours (tests/features.toml: learned: learn_module), the
whole pipeline (24 Nov, the user: "go through every single functionality of the app and build an extensive test suite"):
a real `fridayd serve`, the switches flipped over HTTP as Insights does; things timed and finished, and a new one's
length read from them at once (22 Dec; it waited for the nightly job and a yes before). The tests run in order on one
server."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.system.test_beat_plan_system import TZ, Friday, local

NOW = datetime.now(ZoneInfo(TZ)).replace(second=0, microsecond=0)


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("learned"))
    yield server
    server.stop()


def refused(friday: Friday, command: str, /, **body: Any) -> dict[str, Any]:
    answer = friday.http.post(f"/api/c/{command}", json=body)
    assert answer.status_code == 422, answer.text
    return answer.json()


def reading(friday: Friday, n: int, **more: Any) -> dict[str, Any]:
    return friday.c("add", title=f"Chapter {n} reading", preset="Reading", **more)["item"]


def test_1_on_from_the_start_with_nothing_timed_yet(friday: Friday) -> None:
    out = friday.q("learning")
    assert (out["durations"], out["durations_wanted"], out["energy"]) == (None, True, None)
    made = reading(friday, 1)
    assert (made["duration_min"], made["length_by"], made["estimate"]["method"]) == (60, "friday", "size")  # a chapter
    friday.c("drop", id=made["id"])


def test_2_the_good_and_bad_hours_switch_says_its_own_words(friday: Friday) -> None:
    said = friday.c("learn_module", module="energy", use=True)
    assert said["message"] == "On: Friday uses your good and bad hours once it has learned them"
    assert friday.q("learning")["energy"] is None
    assert friday.q("learning")["durations_wanted"] is True  # the other switch stays as it was
    assert friday.c("learn_module", module="energy", use=False)["message"] == "Off"


def test_3_only_the_two_modules_and_a_yes_or_no(friday: Friday) -> None:
    assert refused(friday, "learn_module", module="moods", use=True)["detail"][0]["loc"] == ["body", "module"]
    assert refused(friday, "learn_module", module="durations")["detail"][0]["loc"] == ["body", "use"]
    assert friday.q("learning")["durations_wanted"] is True


def test_4_what_you_time_is_the_next_ones_length_at_once(friday: Friday) -> None:
    for n in range(5):
        task = reading(friday, n + 1, duration_min=60)["id"]
        start = (NOW - timedelta(days=n + 1)).replace(hour=14, minute=0)
        friday.c("log", id=task, start=local(start), end=local(start + timedelta(minutes=100 + 5 * n)))
        friday.c("done", id=task)
    out = friday.q("learning")
    assert out["durations"] == {"in_use": True, "n": 5}
    assert out["progress"]["lengths"] == {"have": 5, "need": 1, "aside": 0}
    made = reading(friday, 6)
    assert made["duration_min"] == 120  # 100 to 120 minutes each, their middle 110, up to a quarter hour
    assert made["estimate"]["like"] == 5 and made["estimate"]["range_min"] == [100, 120]


def test_5_friday_decides_over_a_length_of_yours_and_undo_gives_it_back(friday: Friday) -> None:
    mine = reading(friday, 7, duration_min=30)["id"]
    before = friday.q("item", id=mine)
    assert (before["item"]["length_by"], before["guess"]["minutes"]) == ("you", 120)
    pressed = friday.http.post("/api/c/edit", json={"id": mine, "duration_min": None}).json()
    after = friday.q("item", id=mine)["item"]
    assert (after["duration_min"], after["remaining_min"], after["length_by"]) == (120, 120, "friday")
    friday.c("undo", command_id=pressed["command_id"])
    back = friday.q("item", id=mine)["item"]
    assert (back["duration_min"], back["length_by"]) == (30, "you")


def test_6_switched_off_and_on_again(friday: Friday) -> None:
    assert friday.c("learn_module", module="durations", use=False)["message"] == "New lengths are each kind's usual one"
    out = friday.q("learning")
    assert (out["durations"], out["durations_wanted"]) == ({"in_use": False, "n": 5}, False)
    assert reading(friday, 8)["duration_min"] == 60
    assert friday.c("learn_module", module="durations", use=True)["message"] == "New lengths come from what you timed"
    assert reading(friday, 9)["duration_min"] == 120


def test_7_starting_lengths_over_forgets_them(friday: Friday) -> None:
    assert friday.c("learn_reset", module="durations")["message"] == "Reset durations"
    assert friday.q("learning")["durations"] is None
    assert reading(friday, 10)["duration_min"] == 60
