"""A pace can start on a later day: next week's pace starts next week (found 23 Nov while debugging 0.6.6, in 0.6.5
too: the weekly review's "Pace for next week" set Easy from today, so the rest of the week being reviewed ran at Easy,
and what was timed on those days counted as another pace's). Monday 19 Oct 2026, 9am."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def periods(app: App) -> list[tuple[str, str, str | None]]:
    return [(r["pace_name"], r["start_date"], r["end_date"]) for r in app.table("pace_periods")]


def test_next_weeks_pace_starts_next_week_and_this_week_keeps_its_own(app: App) -> None:
    app.do("pace", name="Push", until="2026-10-25")  # this week, as it is
    out = app.do("pace", name="Easy", start="2026-10-26", for_days=7)  # the review's next week
    assert out["start_date"] == "2026-10-26" and out["end_date"] == "2026-11-01"
    assert periods(app) == [("Push", "2026-10-19", "2026-10-25"), ("Easy", "2026-10-26", "2026-11-01")]
    assert out["message"] == "Easy pace, Mon, Oct 26 through Sun, Nov 1. Then back to Normal."


def test_next_week_at_the_usual_pace_ends_this_weeks_on_sunday(app: App) -> None:
    app.do("pace", name="Push")  # until changed
    app.do("pace", name="Normal", start="2026-10-26", for_days=7)
    assert periods(app) == [("Push", "2026-10-19", "2026-10-25")]


def test_a_start_before_today_is_refused(app: App) -> None:
    with pytest.raises(FieldError, match="before today"):
        app.do("pace", name="Easy", start="2026-10-18", for_days=7)


def test_without_a_start_it_is_from_today_as_before(app: App) -> None:
    out = app.do("pace", name="Easy", for_days=7)
    assert out["start_date"] == "2026-10-19" and out["end_date"] == "2026-10-25"


# A pace for some days leaves the ones you chose for later days (24 Dec, the audit: Push for today took next week's Easy
# away, with nothing said).

NEXT_WEEK = {"start": "2026-10-26", "for_days": 7}


def test_a_pace_for_today_leaves_next_weeks(app: App) -> None:
    app.do("pace", name="Easy", **NEXT_WEEK)
    out = app.do("pace", name="Push", for_days=1)
    assert sorted(periods(app)) == [("Easy", "2026-10-26", "2026-11-01"), ("Push", "2026-10-19", "2026-10-19")]
    assert out["message"] == "Push pace, today through Mon, Oct 19. Then back to Normal."


def test_so_does_your_usual_pace_for_today(app: App) -> None:
    app.do("pace", name="Easy", **NEXT_WEEK)
    app.do("pace", name="Normal", for_days=1)
    assert periods(app) == [("Easy", "2026-10-26", "2026-11-01")]


def test_a_pace_that_runs_into_a_later_one_takes_only_the_days_they_share(app: App) -> None:
    app.do("pace", name="Easy", **NEXT_WEEK)
    out = app.do("pace", name="Push", until="2026-10-28")
    assert sorted(periods(app)) == [("Easy", "2026-10-29", "2026-11-01"), ("Push", "2026-10-19", "2026-10-28")]
    assert out["message"] == "Push pace, today through Wed, Oct 28. Then Easy."  # not "back to Normal": Easy is next


def test_your_usual_pace_up_to_a_later_one_says_whats_next(app: App) -> None:
    app.do("pace", name="Easy", **NEXT_WEEK)
    out = app.do("pace", name="Normal", until="2026-10-25")
    assert periods(app) == [("Easy", "2026-10-26", "2026-11-01")]
    assert out["message"] == "Normal pace, today through Sun, Oct 25. Then Easy."


def test_a_pace_over_all_of_a_later_one_replaces_it(app: App) -> None:
    app.do("pace", name="Easy", **NEXT_WEEK)
    app.do("pace", name="Push", until="2026-11-01")
    assert periods(app) == [("Push", "2026-10-19", "2026-11-01")]


def test_next_weeks_chosen_again_is_the_new_one(app: App) -> None:
    app.do("pace", name="Easy", **NEXT_WEEK)
    app.do("pace", name="Push", **NEXT_WEEK)
    assert periods(app) == [("Push", "2026-10-26", "2026-11-01")]


def test_a_pace_until_you_change_it_replaces_the_later_ones(app: App) -> None:
    app.do("pace", name="Easy", **NEXT_WEEK)
    app.do("pace", name="Push")
    assert periods(app) == [("Push", "2026-10-19", None)]


def test_the_pace_on_now_is_replaced_from_today_as_before(app: App) -> None:
    app.do("pace", name="Easy", for_days=7)
    app.now_utc += 1440
    app.do("pace", name="Push", for_days=1)
    assert sorted(periods(app)) == [("Easy", "2026-10-19", "2026-10-19"), ("Push", "2026-10-20", "2026-10-20")]
