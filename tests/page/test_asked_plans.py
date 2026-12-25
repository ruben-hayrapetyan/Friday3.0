"""Questions that need a plan made (What if, other ways, a dial tried, a preview): in a page they stop there, the other
worker makes it, and they run again with it (page/asked.py), so Friday answers everything else meanwhile. What they say
is held beside the same Friday asked with nobody else to make its plans, as a server answers."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from friday.commands import whatif
from friday.commands.backups import CHOSEN
from friday.core.problems import kept
from friday.page.planner import solved
from friday.page.serve import Page
from friday.planner.store import generation
from friday.server import worker
from tests.page.test_planner import Here


def trying(title: str) -> dict:
    change = {"command": "add", "input": {"title": title, "duration_min": 120}}
    return {"changes": [change], "start": "2026-10-19T00:00", "end": "2026-10-26T00:00"}


WHATIF = trying("poster")


class Asking(Here):
    """A page that's asked, and what it said later."""

    def __init__(self, folder: Path, clock: Any) -> None:
        super().__init__(folder, clock)
        self.said: list[tuple[int, Any]] = []

    def later(self, name: str, body: dict | None = None, kind: str = "q", how: str = "") -> bool:
        """Asked as the page's worker asks: whether the answer comes later (it's in `said` once it's there)."""
        sent = ("POST", json.dumps(body)) if body is not None else ("GET", None)
        status, said = self.page.answer(sent[0], f"/api/{kind}/{name}{how}", sent[1], {}, self.hear)
        if status:
            self.hear(status, said)
        return not status

    def hear(self, status: int, said: str) -> None:
        self.said.append((status, json.loads(said)))

    def made(self) -> int:
        """The other worker makes every plan it's sent; how many."""
        n = 0
        while self.other.jobs:
            self.planned()
            n += 1
        return n


@pytest.fixture
def here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Asking]:
    class Time:
        now = 1000.0

    monkeypatch.setattr(worker.time, "monotonic", lambda: Time.now)
    monkeypatch.setattr(worker, "POLL_S", 0)
    monkeypatch.setattr(whatif, "BEFORE", {})  # a plan kept from one test's week isn't another's
    here = Asking(tmp_path, Time)
    here.do("add", text="essay due tue 17:00 ~2h")
    here.do("add", text="reading due wed 17:00 ~1h")
    here.wait()
    here.planned()
    yield here


def as_a_server_says(here: Asking, name: str, body: dict | None = None, how: str = "", kind: str = "q") -> Any:
    alone = Page(here.page.services.db_path, lambda *_: None, lambda: here.app.now_utc)
    sent = ("POST", json.dumps(body)) if body is not None else ("GET", None)
    return json.loads(alone.answer(sent[0], f"/api/{kind}/{name}{how}", sent[1], {})[1])


def same(a: Any, b: Any) -> bool:
    """But for how long it took to say."""
    drop = lambda said: {k: v for k, v in said.items() if k != "seconds"} if isinstance(said, dict) else said  # noqa: E731
    return drop(a) == drop(b)


@pytest.mark.parametrize(
    ("name", "body", "plans"),
    [
        ("whatif", WHATIF, 1),  # beside the plan you have
        ("preview_weights", {"weights": {"even_load": 5.0}}, 1),
        ("other_ways", None, 2),
    ],
)
def test_it_says_what_a_server_says_once_the_plans_are_made(here: Asking, name: str, body: Any, plans: int) -> None:
    assert here.later(name, body), "said before any plan was made"
    assert here.said == [] and len(here.other.jobs) == 1
    assert here.made() >= plans
    ((status, said),) = here.said
    whatif.BEFORE.clear()
    assert status == 200 and same(said, as_a_server_says(here, name, body))


def test_a_preview_in_full_keeps_nothing_and_says_the_plan_it_would_make(here: Asking) -> None:
    before = generation(here.app.conn, 1)
    body = {"title": "poster", "duration_min": 120}
    assert here.later("add", body, "c", "?preview=full")
    here.made()
    ((status, said),) = here.said
    assert status == 200 and said["preview"] and generation(here.app.conn, 1) == before
    assert "poster" not in json.dumps(here.ask("plan")), "tried twice over, kept never"


def test_friday_answers_everything_else_meanwhile(here: Asking) -> None:
    assert here.later("whatif", WHATIF)
    here.do("add", text="call home")
    assert "call home" in json.dumps(here.ask("items"))
    assert here.said == []


def test_a_change_meanwhile_and_its_asked_afresh_of_the_week_as_it_is(here: Asking) -> None:
    """The plan being made is of a week that's gone."""
    assert here.later("other_ways")
    here.do("add", text="lab report due tue 12:00 ~3h")
    here.made()
    ((status, said),) = here.said
    assert status == 200 and same(said, as_a_server_says(here, "other_ways"))


def test_what_you_ask_goes_before_the_full_plan_which_is_made_after(here: Asking) -> None:
    here.do("add", text="lab report due tue 12:00 ~3h")
    here.wait()
    begun, plans = here.other.begun, here.plans()
    assert len(here.other.jobs) == 1, "the full plan"
    assert here.later("other_ways")
    assert here.other.begun == begun + 1 and len(here.other.jobs) == 1, "put off for yours"
    while not here.said:
        assert here.page.planning() is None and here.plans() == plans
        here.planned()
    here.wait()
    assert len(here.other.jobs) == 1, "and begun again"
    here.planned()
    assert here.plans() == plans + 1


def test_two_questions_are_answered_one_after_the_other(here: Asking) -> None:
    assert here.later("other_ways") and here.later("preview_weights", {"weights": {"even_load": 5.0}})
    assert len(here.other.jobs) == 1
    here.made()
    assert [status for status, _ in here.said] == [200, 200]
    assert here.said[0][1].keys() != here.said[1][1].keys(), "each its own"


def test_a_newer_what_if_takes_the_place_of_the_one_being_made(here: Asking) -> None:
    """As a server does: the page asks again by itself on these words (whatif/store.ts)."""
    assert here.later("whatif", WHATIF)
    begun = here.other.begun
    assert here.later("whatif", trying("slides"))
    ((status, said),) = here.said
    assert status == 422 and whatif.REPLACED in said["message"]
    assert here.other.begun == begun + 1, "what nobody wants any more isn't gone on with"
    here.made()
    assert here.said[1][0] == 200 and "slides" in json.dumps(here.said[1][1])


def test_a_worker_that_dies_is_tried_once_more_then_said(here: Asking) -> None:
    assert here.later("other_ways")
    here.page.planner_gone("out of memory")
    assert here.said == [] and len(here.other.jobs) == 1
    here.page.planner_gone("out of memory")
    ((status, said),) = here.said
    assert status == 500 and said["message"]
    assert "out of memory" in json.dumps(kept(here.app.conn, 1)), "for a bug report"
    here.do("add", text="call home")
    here.wait()
    here.planned()
    assert "call home" in here.blocks(), "and the next plan is made as ever"


def test_a_plan_that_fails_there_is_said_as_friday_failing(here: Asking, monkeypatch: pytest.MonkeyPatch) -> None:
    assert here.later("other_ways")
    with monkeypatch.context() as broken:

        def wall(*_: Any, **__: Any) -> None:
            raise RuntimeError("a wall was broken")

        broken.setattr("friday.planner.made.solve", wall)
        answer = solved(here.other.jobs.pop())
    here.page.planned(answer)
    ((status, _),) = here.said
    assert status == 500 and "a wall was broken" in json.dumps(kept(here.app.conn, 1))


def test_going_back_to_a_backup_answers_what_waited_of_the_week_now(here: Asking) -> None:
    saved = Path(here.page.to_save()).read_bytes()
    here.do("add", text="math homework due wed 23:59 ~3h")
    assert here.later("other_ways")
    Path(here.page.chosen()).write_bytes(saved)
    here.do("backup_restore", file=CHOSEN)
    here.made()
    ((status, said),) = here.said
    assert status == 200 and "math homework" not in json.dumps(said)
    assert same(said, as_a_server_says(here, "other_ways"))
