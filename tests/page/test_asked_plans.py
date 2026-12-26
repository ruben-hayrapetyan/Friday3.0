"""Questions that need a plan made (What if, other ways, a dial tried, a preview): in a page they stop there, the other
worker makes it, and they run again with it (page/asked.py), so Friday answers everything else meanwhile. What they say
is held beside the same Friday asked with nobody else to make its plans, as a server answers."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands import whatif
from friday.commands.backups import CHOSEN
from friday.commands.rules import find_clashes
from friday.core.db import connect
from friday.core.problems import kept
from friday.core.time import format_utc
from friday.page.planner import solved
from friday.page.serve import Page
from friday.planner.store import generation
from friday.server import worker
from tests.page.conftest import with_scipy
from tests.page.test_planner import Here


def trying(title: str) -> dict:
    change = {"command": "add", "input": {"title": title, "duration_min": 120}}
    return {"changes": [change], "start": "2026-10-19T00:00", "end": "2026-10-26T00:00"}


WHATIF = trying("poster")


class Asking(Here):
    """A page that's asked, and what it said later."""

    def __init__(self, folder: Path, clock: Any, days: int = 3) -> None:
        super().__init__(folder, clock, days)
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
def time(monkeypatch: pytest.MonkeyPatch) -> Any:
    class Time:
        now = 1000.0

    monkeypatch.setattr(worker.time, "monotonic", lambda: Time.now)
    monkeypatch.setattr(worker, "POLL_S", 0)
    monkeypatch.setattr(whatif, "BEFORE", {})  # a plan kept from one test's week isn't another's
    return Time


@pytest.fixture
def here(tmp_path: Path, time: Any) -> Asking:
    here = Asking(tmp_path, time)
    here.do("add", text="essay due tue 17:00 ~2h")
    here.do("add", text="reading due wed 17:00 ~1h")
    here.wait()
    here.planned()
    return here


def as_a_server_says(here: Asking, name: str, body: dict | None = None, how: str = "", kind: str = "q") -> Any:
    alone = Page(here.page.services.db_path, lambda *_: None, lambda: here.app.now_utc)
    sent = ("POST", json.dumps(body)) if body is not None else ("GET", None)
    with with_scipy():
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


def test_ways_to_plan_less_are_what_a_server_offers(here: Asking) -> None:
    for title in ("poster", "slides", "report"):
        here.do("add", title=title, duration_min=600)
    days = "?start=2026-10-19&days=1"
    here.app.at("2026-10-19T09:01")
    assert here.later("lighten", how=days)
    here.made()
    ((status, said),) = here.said
    assert status == 200 and said == as_a_server_says(here, "lighten", how=days)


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


# What Friday looks into by itself, which ends up in your Inbox: each needs plans too, and waits for both of yours


@pytest.fixture
def night(tmp_path: Path, time: Any) -> Asking:
    """The night's jobs due, and a week where two rules clash (tests/commands/test_rule_clash.py `lab`): two days full
    but for hours between events, and finishing Lab 9 a day early means doing it in those."""
    here = Asking(tmp_path, time, days=7)
    for day in ("2026-10-19", "2026-10-20"):
        for start, end in ((9, 10), (11, 12), (13, 14), (15, 16), (17, 22)):
            here.do("add", title=f"Event {start}", when="fixed", start=f"{day}T{start:02}:00", end=f"{day}T{end:02}:00")
    here.do("add", text="Lab 9 3h due wed 23:59")
    here.page.minute()
    settle(here)
    here.app.conn.execute(
        "UPDATE job_runs SET last_run_utc = '2026-10-17T09:00Z' WHERE name IN ('clashes', 'questions')"
    )
    here.app.conn.commit()
    return here


def settle(here: Asking) -> None:
    """Until nothing waits: every plan asked for is made."""
    for _ in range(60):
        here.wait()
        if not here.other.jobs:
            return
        here.planned()
    raise AssertionError("plans without end")


def looks_into_it(here: Asking) -> None:
    """The kept plan made, until a plan is being made for what Friday looks into."""
    here.page.minute()
    here.wait()
    while here.page.supervising().reached.answering is not here.page.looking:
        here.planned()
        here.wait()
    assert len(here.other.jobs) == 1


def ran(here: Asking) -> dict[str, str]:
    found = here.app.conn.execute("SELECT name, last_run_utc FROM job_runs WHERE name IN ('questions', 'clashes')")
    return {r["name"]: r["last_run_utc"] for r in found}


def test_what_friday_looks_into_at_night_it_looks_into_in_a_page(night: Asking) -> None:
    before = ran(night)
    night.page.minute()
    assert ran(night)["clashes"] == before["clashes"], "it waits for plans"
    settle(night)
    assert set(ran(night)) == {"questions", "clashes"} and all(at > before.get(n, "") for n, at in ran(night).items())
    found = night.ask("rule_clashes")
    with connect(night.page.services.db_path) as conn, with_scipy():
        find_clashes(conn, night.app.now_utc, 1)
    assert found and found == night.ask("rule_clashes"), "as a server finds"


def test_the_jobs_that_need_no_plan_never_wait_for_those_that_do(night: Asking) -> None:
    night.page.minute()
    night.app.now_utc += 5
    night.page.minute()
    done = night.app.conn.execute("SELECT last_run_utc FROM job_runs WHERE name = 'meals'").fetchone()[0]
    assert done == format_utc(night.app.now_utc)


def test_your_question_and_the_plan_kept_go_before_what_friday_looks_into(night: Asking) -> None:
    night.page.minute()
    settle_plan = night.plans()
    night.do("add", text="lab report due tue 12:00 ~3h")
    assert night.later("other_ways")
    while not night.said:
        night.planned()
    night.wait()
    assert night.plans() == settle_plan
    night.planned()
    assert night.plans() == settle_plan + 1, "the kept plan next"
    settle(night)
    assert set(ran(night)) == {"questions", "clashes"}


def test_your_answers_are_learned_from_in_a_page(night: Asking) -> None:
    """Two ways your tomorrow could go, for your Inbox: asked, answered, and weighed with the evening's review."""
    night.do("settings_set", key="learn", value={"state_inference": "on"})
    for text in ("essay due wed 17:00 ~3h", "reading due wed ~2h", "laundry ~1h", "gym ~1h"):
        night.do("add", text=text)
    night.app.now_utc += 60
    night.page.minute()
    settle(night)
    asked = night.ask("questions")["comparisons"]
    assert asked and all(q["a"] != q["b"] for q in asked)
    for q in asked:
        night.do("compare_answer", id=q["id"], answer="a")
    night.app.at("2026-10-19T21:00")
    if night.later("review_submit", {}, "c"):
        night.made()
    assert night.said.pop()[0] == 200
    learned = night.ask("learning")
    assert learned["suggested"] and learned["state"]["mood"] == "normal"
    assert kept(night.app.conn, 1) == [], "nothing went wrong"


def test_a_change_while_friday_looks_into_something_is_planned_at_once(night: Asking) -> None:
    """Not once the plan nobody waits for is made."""
    looks_into_it(night)
    begun = night.other.begun
    night.do("add", text="lab report due tue 12:00 ~3h")
    night.wait()
    assert night.other.begun == begun + 1 and len(night.other.jobs) == 1
    plans = night.plans()
    night.planned()
    assert night.plans() == plans + 1


def test_one_that_fails_there_is_noted_and_the_next_goes_on(night: Asking) -> None:
    looks_into_it(night)
    for _ in range(2):
        night.page.planner_gone("out of memory")
        night.wait()
    settle(night)
    errors = night.app.conn.execute("SELECT last_error FROM job_runs WHERE last_error IS NOT NULL").fetchall()
    assert len(errors) == 1 and "out of memory" in errors[0]["last_error"]
