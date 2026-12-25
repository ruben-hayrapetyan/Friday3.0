"""Full plans in a page (page/planner.py, change 1): the server's own supervisor, with another of the page's workers in
its process's place. That worker is stood in for here and solves when it's told to; the real one is in
web/src/page/planner.ts, asked in a real Chrome (web/e2e/in-page.mjs)."""

import json
import pickle
from pathlib import Path
from typing import Any

import pytest

from friday.commands.backups import CHOSEN
from friday.core.problems import kept
from friday.page.planner import solved
from friday.page.serve import Page
from friday.planner.store import kv_get
from friday.server import worker
from tests.commands.helpers import new_app


class Other:
    """The page's other worker, by hand: begun (and begun again, which ends what it was doing), and given jobs."""

    def __init__(self) -> None:
        self.begun, self.jobs = 0, []

    def begin(self) -> None:
        self.begun += 1
        self.jobs.clear()

    def solve(self, job: bytes) -> None:
        self.jobs.append(job)


class Here:
    def __init__(self, folder: Path, clock: Any, days: int = 3) -> None:
        self.app = new_app(folder, horizon_days=days)
        self.told: list[tuple[str, Any]] = []
        self.other, self.time = Other(), clock
        self.page = Page(folder / "friday.db", lambda *event: self.told.append(event), lambda: self.app.now_utc,
                         self.other)  # fmt: skip

    def do(self, name: str, /, **body: Any) -> dict:
        status, said = self.page.answer("POST", f"/api/c/{name}", json.dumps(body), {})
        assert status == 200, said
        return json.loads(said)

    def ask(self, name: str) -> Any:
        return json.loads(self.page.answer("GET", f"/api/q/{name}", None, {})[1])

    def wait(self) -> None:
        """Until it's time to plan, as the page's timer does."""
        while (after := self.page.planning()) is not None:
            self.time.now += after

    def planned(self) -> None:
        self.page.planned(solved(self.other.jobs.pop()))

    def blocks(self) -> set[str]:
        return {b["title"] for b in self.ask("plan")["blocks"]}

    def plans(self) -> int:
        return sum(event == "plan.changed" for event, _ in self.told)

    def trouble(self) -> dict:
        return kv_get(self.app.conn, "server_problems", {}, 1)


@pytest.fixture
def here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Here:
    class Time:
        now = 1000.0

    monkeypatch.setattr(worker.time, "monotonic", lambda: Time.now)
    here = Here(tmp_path, Time)
    here.wait()
    here.planned()
    here.told.clear()
    return here


def test_it_plans_as_it_opens_and_after_each_change(here: Here) -> None:
    assert here.other.begun == 1
    here.do("add", text="essay due tue 17:00 ~2h")
    assert here.other.jobs == [], "a moment later, once you've stopped changing things"
    here.wait()
    assert len(here.other.jobs) == 1 and here.page.planning() is None, "nothing more to wait for: it's solving"
    here.planned()
    plan = here.ask("plan")
    assert here.blocks() == {"essay"} and here.plans() == 1
    assert not any(b.get("provisional") for b in plan["blocks"]) and here.other.begun == 1


def test_changes_close_together_make_one_plan(here: Here) -> None:
    here.do("add", text="essay due tue 17:00 ~2h")
    first = here.page.planning()
    assert first and first > 0
    here.time.now += first / 2
    here.do("add", text="math homework due wed 23:59 ~3h")
    assert here.page.planning() == pytest.approx(first), "waits afresh"
    here.wait()
    assert len(here.other.jobs) == 1
    here.planned()
    assert here.blocks() == {"essay", "math homework"} and here.plans() == 1


def test_a_change_while_it_plans_ends_that_one_and_plans_again(here: Here) -> None:
    """Nothing reaches a browser's worker while it works, so it's begun again: the plan it was making is of a week as it
    no longer is."""
    here.do("add", text="essay due tue 17:00 ~2h")
    here.wait()
    stale = here.other.jobs[0]
    here.do("add", text="math homework due wed 23:59 ~3h")
    here.wait()
    assert here.other.begun == 2 and len(here.other.jobs) == 1 and here.other.jobs[0] != stale
    here.planned()
    assert here.blocks() == {"essay", "math homework"} and here.plans() == 1 and not here.trouble()


def test_an_answer_that_crossed_with_the_change_is_dropped(here: Here) -> None:
    here.do("add", text="essay due tue 17:00 ~2h")
    here.wait()
    late = solved(here.other.jobs[0])
    here.do("add", text="math homework due wed 23:59 ~3h")
    here.page.planned(late)  # in the page's queue before the change was
    assert here.plans() == 1, "of the essay alone, which was still being waited for"
    here.wait()
    here.page.planning()
    here.page.planned(late)
    here.wait()
    assert here.blocks() >= {"essay"}
    here.planned()
    assert here.blocks() == {"essay", "math homework"}


def test_a_plan_that_cant_be_made_says_so_and_the_last_one_stays(here: Here) -> None:
    here.do("add", text="essay due tue 17:00 ~2h")
    here.wait()
    here.planned()
    here.do("add", text="math homework due wed 23:59 ~3h")
    here.wait()
    number = pickle.loads(here.other.jobs.pop())[0]
    here.page.planned(pickle.dumps((number, ("error", "Traceback: a wall was broken"))))
    assert "couldn't make a new plan" in here.trouble()["worker"] and "essay" in here.blocks()
    here.do("add", text="laundry ~1h")
    here.wait()
    here.planned()
    assert "worker" not in here.trouble()


def test_a_worker_that_dies_is_begun_again_and_its_plan_tried_once_more(here: Here) -> None:
    """A phone short of memory ends one."""
    here.do("add", text="essay due tue 17:00 ~2h")
    here.wait()
    here.page.planner_gone("out of memory")
    here.wait()
    assert here.other.begun == 2 and len(here.other.jobs) == 1
    here.page.planner_gone("out of memory")
    here.wait()
    assert here.other.begun == 3 and here.other.jobs == [] and "worker" in here.trouble()
    assert "out of memory" in kept(here.app.conn, 1)[-1]["detail"], "what the browser said, for a bug report"


def test_asked_to_replan_it_says_its_begun_rather_than_keep_the_page_waiting(here: Here) -> None:
    said = here.do("replan")["result"]
    assert (said["status"], said["plan_id"]) == ("replanning", None)
    assert here.page.planning() is None and len(here.other.jobs) == 1


def test_going_back_to_a_backup_drops_the_plan_being_made(here: Here) -> None:
    here.do("add", text="essay due tue 17:00 ~2h")
    saved = Path(here.page.to_save()).read_bytes()
    here.do("add", text="math homework due wed 23:59 ~3h")
    here.wait()
    Path(here.page.chosen()).write_bytes(saved)
    here.do("backup_restore", file=CHOSEN)
    here.wait()
    assert here.other.begun == 2
    here.planned()
    assert here.blocks() == {"essay"}
