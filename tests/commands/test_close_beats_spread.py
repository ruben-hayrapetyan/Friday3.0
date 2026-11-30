"""Your "close to the exam" rule wins over Friday's built-in spread (30 Nov, the user's answer "My rule wins": the two
pulled the same exam prep opposite ways at equal strength, and Math 1920's prep began weeks before its final). The
built-in spread leaves alone the prep your rule covers, and says it covers nothing when that's all of it; prep your
rule doesn't cover is spread as before; a spread rule of your own isn't overruled."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app

SPREAD = "exam_prep_spread"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 October, 09:00


def exam(app: App, title: str, day: str) -> int:
    app.do("add", title=title, preset="Exam", start=f"{day}T19:30", end=f"{day}T21:00")
    return app.do("add", title=f"Prep: {title}", preset="Exam prep", due=f"{day}T19:30", duration_min=240)["item"]["id"]


def days_of(app: App, item: int) -> list[str]:
    return sorted({b["start"][:10] for b in app.do("item", id=item)["blocks"]})


def rule(app: App, name: str) -> dict:
    return next(r for r in app.do("rules") if r["name"] == name)


def test_with_your_rule_the_prep_sits_next_to_the_exam(app: App) -> None:
    prep = exam(app, "CHEM Prelim", "2026-10-23")
    replan(app.conn, app.now_utc)
    spread = days_of(app, prep)
    app.do("rule_add", text="put prep for exams close to the actual exam date")
    replan(app.conn, app.now_utc)
    close = days_of(app, prep)
    assert len(close) < len(spread) and close[0] > spread[0] and close[-1] <= "2026-10-23"
    assert rule(app, SPREAD)["effect"] == "Covers nothing in this plan"  # it says what it does now


def test_prep_your_rule_doesnt_cover_is_still_spread(app: App) -> None:
    quiz = exam(app, "Math Quiz", "2026-10-23")
    chem = exam(app, "CHEM Prelim", "2026-10-24")
    app.do("rule_add", text="prep for the math quiz as close to the quiz as possible")
    replan(app.conn, app.now_utc)
    assert len(days_of(app, chem)) >= 3  # spread over the days before
    assert rule(app, SPREAD)["effect"] != "Covers nothing in this plan"
    assert days_of(app, quiz)[-1] <= "2026-10-23"


def test_switching_your_rule_off_spreads_it_again(app: App) -> None:
    prep = exam(app, "CHEM Prelim", "2026-10-23")
    app.do("rule_add", text="exam prep as close to the exam as possible")
    replan(app.conn, app.now_utc)
    close = days_of(app, prep)
    mine = next(r["name"] for r in app.do("rules") if r["name"].startswith("you:"))
    app.do("rule_set", name=mine, enabled=False)
    replan(app.conn, app.now_utc)
    assert len(days_of(app, prep)) > len(close)
