"""What you'll do about an event, tried in What if (23 Dec, the audit: Skip, Going, Work through it and Let Friday
decide were saved for real, and sent to the event's calendar, under "Nothing is saved")."""

from pathlib import Path

import pytest

from friday.commands import whatif
from friday.commands.whatif import REPLACED
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_whatif import busy, tried

EVERYTHING = ("items", "command_log", "plans", "kv", "settings")


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    whatif.BEFORE.clear()
    return new_app(tmp_path)


def club_day(app: App) -> tuple[int, int]:
    """Today is full but for a club from 2 to 5pm, and an essay is due tonight."""
    busy(app, ("2026-10-19T09:00", "2026-10-19T14:00"), ("2026-10-19T17:00", "2026-10-19T23:30"))
    club = app.do("add", title="Club", when="fixed", start="2026-10-19T14:00", end="2026-10-19T17:00")["item"]["id"]
    essay = app.do("add", title="Essay", duration_min=120, due="2026-10-19T23:00")["item"]["id"]
    replan(app.conn, app.now_utc)
    return club, essay


def in_its_time(out: dict, essay: int) -> bool:
    return any(
        b["item_id"] == essay and "2026-10-19T14:00" <= b["start"] < "2026-10-19T17:00" for b in out["plan"]["blocks"]
    )


@pytest.mark.parametrize(
    ("change", "said", "worked"),
    [
        (("event_choice", "skip"), "Skip Club, Mon 2pm", True),
        (("event_choice", "through"), "Work through Club, Mon 2pm", True),
        (("event_choice", "going"), "Go to Club, Mon 2pm", False),
        (("event_keep", True), "Go to Club, Mon 2pm", False),
        (("event_keep", False), "Let Friday decide on Club, Mon 2pm", False),
    ],
)
def test_what_you_do_about_an_event_is_tried_and_nothing_kept(app: App, change: tuple, said: str, worked: bool) -> None:
    club, essay = club_day(app)
    kept = [app.table(t) for t in EVERYTHING]
    name, answer = change
    out = tried(app, (name, {"id": club, "choice" if name == "event_choice" else "going": answer}))
    assert [(c["said"], c["error"]) for c in out["changes"]] == [(said, None)]
    assert in_its_time(out, essay) == worked
    assert [app.table(t) for t in EVERYTHING] == kept
    assert not in_its_time({"plan": app.do("plan")}, essay)


def test_kept_it_is_your_choice_and_one_undo_takes_it_back(app: App) -> None:
    club, _ = club_day(app)
    changes = [{"command": "event_choice", "input": {"id": club, "choice": "through"}}]
    app.do("whatif_keep", changes=changes)
    shown = {f["id"]: f["left_out"] for f in app.do("plan")["fixed"]}
    assert shown[club] == "through"
    app.do("undo", command_id=app.table("command_log")[-1]["id"])
    assert {f["id"]: f["left_out"] for f in app.do("plan")["fixed"]}[club] is None


def test_the_last_answer_for_an_event_is_what_is_tried(app: App) -> None:
    club, essay = club_day(app)
    out = tried(
        app, ("event_choice", {"id": club, "choice": "skip"}), ("event_choice", {"id": club, "choice": "going"})
    )
    assert not in_its_time(out, essay)


def test_an_event_you_tried_adding_can_be_worked_through(app: App) -> None:
    club, essay = club_day(app)
    app.do("drop", id=club)
    replan(app.conn, app.now_utc)
    talk = ("add", {"title": "Talk", "when": "fixed", "start": "2026-10-19T14:00", "end": "2026-10-19T17:00"})
    through = ("event_choice", {"id": whatif.placeholder(0, 0), "choice": "through"})
    out = tried(app, talk, through)
    assert [c["said"] for c in out["changes"]] == ["Add Talk, Mon 2pm", "Work through Talk, Mon 2pm"]
    assert in_its_time(out, essay)


def test_the_page_knows_a_try_another_window_stopped() -> None:
    """It asks again by itself on those words (web/src/whatif/store.ts), so they can't change here alone."""
    page = Path(__file__).parents[2] / "web" / "src" / "whatif" / "store.ts"
    assert f"/{REPLACED}/i" in page.read_text()


def test_an_all_day_event_skipped_or_gone_to_is_tried_and_shown_so(app: App) -> None:
    """24 Dec, the user's answer: its card has the two answers, and What if tries them as a timed event's."""
    fair = app.do("add", title="Career fair", when="fixed", start="2026-10-20T00:00", end="2026-10-21T00:00",
                  blocks_time=True)["item"]["id"]  # fmt: skip
    replan(app.conn, app.now_utc)

    def shown(out: dict) -> tuple:
        event = next(f for f in out["plan"]["fixed"] if f["id"] == fair)
        return event["left_out"], event["blocks_time"]

    assert shown(tried(app, ("event_choice", {"id": fair, "choice": "skip"}))) == ("skipped", False)
    assert shown({"plan": app.do("plan")}) == (None, True), "only tried"
    app.do("event_choice", id=fair, choice="skip")
    assert shown(tried(app, ("event_choice", {"id": fair, "choice": "going"}))) == (None, True)
    assert shown({"plan": app.do("plan")}) == ("skipped", False)
