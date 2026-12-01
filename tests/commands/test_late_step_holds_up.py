"""Soft work past its due that a project's next steps wait for is asked about in the Inbox with them, and the Plan
page says what they wait for (1 Dec, the user: "scheduling issues when stuff is late ... subparts of a project
depending on certain other ones but those subparts themselves were late"; your choice, "Ask in the Inbox"). A soft
step past its due, pointless late, had no room; the hard step after it waited and was late; the Inbox asked nothing,
since a waiting step is asked about with what it waits for, and soft work isn't late work. Whole system, a scratch
Friday, Monday 30 Nov 2026 9am."""

import json
import random
from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-11-30T09:00", horizon_days=7)


def project(app: App, firmness: str = "soft", next_due: str = "2026-12-04T17:00") -> dict[str, int]:
    pid = app.do("add", title="Project", preset="Project", due="2026-12-20T17:00", duration_min=60)["item"]["id"]
    response = app.do("add", title="Reading response", parent_id=pid, due="2026-11-26T17:00", duration_min=60,
                      firmness=firmness)["item"]["id"]  # fmt: skip
    app.do("edit", id=response, expires=True)
    draft = app.do("add", title="Essay draft", parent_id=pid, due=next_due, duration_min=120, firmness="hard")
    replan(app.conn, app.now_utc)
    return {"project": pid, "response": response, "draft": draft["item"]["id"]}


def late_question(app: App) -> dict | None:
    return next((d for d in app.do("status")["decisions"] if d["kind"] == "late"), None)


def test_a_soft_step_past_its_due_is_asked_about_with_the_step_it_holds_up(app: App) -> None:
    ids = project(app)
    asked = late_question(app)
    assert asked is not None
    assert asked["title"] == "Reading response isn't planned"
    [item] = asked["items"]
    assert item["item_id"] == ids["response"] and item["planned"] is False
    assert [w["title"] for w in item["waiting"]] == ["Essay draft"]
    draft_late = next(i["hours"] for i in app.do("status")["late_items"] if i["item_id"] == ids["draft"])
    assert item["hours"] == pytest.approx(draft_late)


def test_the_plan_page_says_what_the_late_step_waits_for(app: App) -> None:
    ids = project(app)
    status = app.do("status")
    [draft] = [i for i in status["late_items"] if i["item_id"] == ids["draft"]]
    assert draft["waits_for"] == "Reading response"
    [response] = [i for i in status["slipping"] if i["item_id"] == ids["response"]]
    assert response["planned"] is False and response["waits_for"] is None


def test_a_hard_step_is_asked_about_as_before(app: App) -> None:
    project(app, firmness="hard")
    asked = late_question(app)
    assert asked is not None and asked["title"] == "Reading response will be late"


def test_asked_even_when_what_waits_isn_t_late_yet(app: App) -> None:
    """The next step due in three weeks: not late, but never planned while it waits; asked about, 0 hours late."""
    ids = project(app, next_due="2026-12-20T17:00")
    asked = late_question(app)
    assert asked is not None and asked["items"][0]["item_id"] == ids["response"]


def test_leave_it_late_stands(app: App) -> None:
    ids = project(app)
    app.do("late_accept", item_ids=[ids["response"]])
    assert late_question(app) is None


def test_letting_them_go_on_plans_the_step(app: App) -> None:
    ids = project(app)
    app.do("step_any_time", id=ids["draft"], any_time=True)
    replan(app.conn, app.now_utc)
    assert late_question(app) is None
    plan = app.table("plans")[-1]["id"]
    assert any(b["item_id"] == ids["draft"] for b in app.table("blocks") if b["plan_id"] == plan)


def test_dropping_it_plans_the_step(app: App) -> None:
    ids = project(app)
    app.do("drop", id=ids["response"])
    replan(app.conn, app.now_utc)
    assert late_question(app) is None
    plan = app.table("plans")[-1]["id"]
    assert any(b["item_id"] == ids["draft"] for b in app.table("blocks") if b["plan_id"] == plan)


@pytest.mark.parametrize("seed", range(10))
def test_random_every_waiting_step_s_reason_is_asked_and_said(tmp_path: Path, seed: int) -> None:
    """Random chains of steps, some soft, some hard, some pointless late, dues past and ahead: every step the plan
    holds up is asked about in the Inbox under what it waits for, and a late one says what it waits for."""
    rng = random.Random(seed)
    app = new_app(tmp_path, now="2026-11-30T09:00", horizon_days=7)
    pid = app.do("add", title="P", preset="Project", due="2026-12-20T17:00", duration_min=60)["item"]["id"]
    for n in range(rng.randint(2, 5)):
        due = f"2026-{rng.choice(['11-24', '11-27', '11-30', '12-03', '12-06'])}T17:00"
        made = app.do("add", title=f"Step {n}", parent_id=pid, due=due, duration_min=rng.choice([30, 60, 180]),
                      firmness=rng.choice(["soft", "hard"]))["item"]["id"]  # fmt: skip
        if rng.random() < 0.4:
            app.do("edit", id=made, expires=True)
    replan(app.conn, app.now_utc)
    status = app.do("status")
    report = json.loads(app.table("plans")[-1]["report"])
    waiting = {int(k): int(v) for k, v in report["waiting"].items()}
    asked = {
        w["id"]: i["item_id"]
        for d in status["decisions"]
        if d["kind"] == "late"
        for i in d["items"]
        for w in i["waiting"]
    }
    for step, root in waiting.items():
        assert asked.get(step) == root, (seed, step, root, asked)
    for item in status["late_items"]:
        if item["item_id"] in waiting:
            assert item["waits_for"] is not None


def test_as_in_the_app_a_soft_step_with_no_room_before_tonight(app: App) -> None:
    """Work past its due that's pointless late is put away within a minute (server/jobs.py), so in the app what holds
    steps up is due ahead with no room before it: a lab until 6pm, a soft 5-hour step due at 9pm."""
    app.do("add", title="Lab", when="fixed", start="2026-11-30T09:00", end="2026-11-30T18:00")
    pid = app.do("add", title="LING Final Essay", preset="Project", due="2026-12-20T17:00", duration_min=60)["item"][
        "id"
    ]
    thesis = app.do("add", title="Preliminary Thesis", parent_id=pid, due="2026-11-30T21:00", duration_min=300,
                    firmness="soft")["item"]["id"]  # fmt: skip
    app.do("edit", id=thesis, expires=True)
    draft = app.do("add", title="Partial first draft", parent_id=pid, due="2026-12-02T17:00", duration_min=240,
                   firmness="hard")["item"]["id"]  # fmt: skip
    replan(app.conn, app.now_utc)
    asked = late_question(app)
    assert asked is not None and asked["title"] == "Preliminary Thesis isn't planned"
    assert [w["id"] for w in asked["items"][0]["waiting"]] == [draft]
