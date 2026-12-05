"""Work that waits says why it waits (4 Dec, the user's screenshot of the Inbox: "Prep: Optiver Assesment … Read
https://spinningup…, Read https://www.deeplearningbook.org/ and 9 more wait for it … Let them go on without it":
"those are long term things with no due date. why do they have anything to do with a project", then "this is very
poorly worded"). The readings waited because "Short term before long term" is on (long-term work waits for the
short-term work due this week), not as a project's steps; and "Let them go on without it" was a project step's button,
refused for them. Each wait now carries its reason through the plan (why: "short_term", "step", "yours", "part"),
and the Inbox and the To-do page say it. Whole system through the commands and the planner, Monday 19 Oct 2026 9am."""

import json
from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_blocked_steps import late_decision, steps


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)


def readings_behind_prep(app: App) -> tuple[int, list[int]]:
    """The screenshot's case: two long-term readings with no due, and exam prep due tomorrow 10am with no room."""
    app.do("settings_set", key="short_term_first", value=True)
    app.do("add", title="busy", when="fixed", start="2026-10-19T09:00", end="2026-10-20T10:00")
    prep = app.do("add", title="Prep: Optiver Assessment", duration_min=300, due="2026-10-20T10:00",
                  preset="Exam prep", firmness="hard")["item"]["id"]  # fmt: skip
    app.do("edit", id=prep, expires=True)
    reads = [
        app.do("add", title=title, duration_min=60, preset="Reading", long_term=True)["item"]["id"]
        for title in ("Read https://spinningup.openai.com/en/latest/", "Read https://www.deeplearningbook.org/")
    ]
    replan(app.conn, app.now_utc)
    return prep, reads


def test_the_screenshots_readings_wait_for_short_term_work_not_as_steps(app: App) -> None:
    prep, reads = readings_behind_prep(app)
    assert {r: reasons(app).get(r) for r in reads} == dict.fromkeys(reads, "short_term")
    asked = late_decision(app)
    assert asked is not None
    (item,) = [i for i in asked["items"] if i["item_id"] == prep]
    assert {w["id"]: w["why"] for w in item["waiting"]} == dict.fromkeys(reads, "short_term")


def test_the_to_do_page_says_why_too(app: App) -> None:
    _, reads = readings_behind_prep(app)
    for r in reads:
        note = app.do("item", id=r)["note"]
        assert note.startswith("Long-term work waits for this week's short-term work"), note
        assert "Short term before long term" in note and "Prep: Optiver Assessment" in note


def test_the_steps_note_is_as_before(app: App) -> None:
    _, (s1, s2, s3, s4, s5) = steps(app)
    assert app.do("item", id=s3)["note"] == "Waits for “Step 2”, which has no room before its due"


def test_a_projects_steps_still_wait_as_steps(app: App) -> None:
    _, (s1, s2, s3, s4, s5) = steps(app)
    asked = late_decision(app)
    (item,) = [i for i in asked["items"] if i["item_id"] == s2]
    assert [(w["title"], w["why"]) for w in item["waiting"]] == [("Step 3", "step"), ("Step 4", "step")]


def test_a_wait_you_set_says_so(app: App) -> None:
    app.do("add", title="busy", when="fixed", start="2026-10-19T09:00", end="2026-10-20T10:00")
    prep = app.do("add", title="Prep", duration_min=300, due="2026-10-20T10:00", firmness="hard")["item"]["id"]
    app.do("edit", id=prep, expires=True)
    essay = app.do("add", title="Essay", duration_min=60, due="2026-10-25T17:00")["item"]["id"]
    app.do("depend", item_id=essay, depends_on_id=prep)
    replan(app.conn, app.now_utc)
    assert reasons(app).get(essay) == "yours"


def reasons(app: App) -> dict[int, str]:
    """Why each held item waits, as the plan saved it."""
    report = json.loads(app.table("plans")[-1]["report"])
    return {int(k): v for k, v in (report.get("waiting_why") or {}).items()}
