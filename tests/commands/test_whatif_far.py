"""What's tried further off than the days a try plans (24 Dec, the audit): "dentist nov 20 2pm", tried on Oct 19, was
listed among the changes and on no day of the calendar, and a weekly event tried stopped after three weeks. The
answer has every time the changes made or moved, wherever it is."""

from pathlib import Path

import pytest

from friday.commands import whatif
from friday.planner.service import replan
from tests.commands.helpers import App, new_app

RANGE = {"start": "2026-10-18T00:00", "end": "2026-11-09T00:00"}  # as the page asks: yesterday to three weeks on


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    whatif.BEFORE.clear()
    return new_app(tmp_path)


def tried(app: App, *changes: tuple[str, dict]) -> dict:
    out = app.do("whatif", changes=[{"command": c, "input": i} for c, i in changes], **RANGE)
    assert [c["error"] for c in out["changes"]] == [None] * len(changes)
    ids = [f["id"] for f in out["plan"]["fixed"]]
    assert len(ids) == len(set(ids))  # each drawn once
    return out


def times(out: dict, title: str) -> list[str]:
    return sorted(f["start"] for f in out["plan"]["fixed"] if f["title"].lower() == title)


def gym(app: App) -> tuple[int, dict[str, int]]:
    app.do("series_add", title="Gym", every="tue,thu", when="fixed", start="2026-10-20T17:00",
           end="2026-10-20T18:00")  # fmt: skip
    app.do("materialize")
    replan(app.conn, app.now_utc)
    found = [i for i in app.table("items") if i["title"] == "Gym"]
    return found[0]["series_id"], {i["occurrence_date"]: i["id"] for i in found}


def test_an_event_said_in_words_is_on_its_day(app: App) -> None:
    out = tried(app, ("add", {"text": "dentist nov 20 2pm"}))
    assert times(out, "dentist") == ["2026-11-20T14:00"]
    assert [f["id"] for f in out["plan"]["fixed"]] == out["changes"][0]["created"]


def test_a_repeat_goes_on_past_the_days_planned(app: App) -> None:
    out = tried(app, ("add", {"text": "yoga every wed 6pm"}))
    shown = times(out, "yoga")
    assert shown[:5] == [f"2026-{day}T18:00" for day in ("10-21", "10-28", "11-04", "11-11", "11-18")]
    assert len(shown) == len(out["changes"][0]["created"])


def test_a_repeat_changed_from_a_day_on_is_as_it_would_be_all_the_way(app: App) -> None:
    series, _ = gym(app)
    out = tried(app, ("series_edit", {"id": series, "every": "mon,wed", "from_date": "2026-11-02"}))
    far = [t[:10] for t in times(out, "gym") if "2026-11-09" <= t < "2026-11-20"]
    assert far == ["2026-11-09", "2026-11-11", "2026-11-16", "2026-11-18"]  # and none of its old Tuesdays


def test_times_moved_from_one_on_are_where_they_would_be(app: App) -> None:
    _, by_day = gym(app)
    moved = {"id": by_day["2026-10-22"], "start": "2026-10-22T18:00", "end": "2026-10-22T19:00"}
    out = tried(app, ("edit", moved | {"from_date": "2026-10-22"}))
    assert {t[11:] for t in times(out, "gym") if t >= "2026-10-22"} == {"18:00"}
    assert "2026-11-19T18:00" in times(out, "gym")


def test_only_what_the_changes_made_or_moved_comes_from_so_far(app: App) -> None:
    """The page has the rest of those days as they are; and one deleted isn't there."""
    real = app.do("add", title="Ski trip", when="fixed", start="2026-12-05T09:00", end="2026-12-05T17:00")["item"]["id"]
    _, by_day = gym(app)
    out = tried(app, ("drop", {"id": by_day["2026-11-19"]}), ("add", {"text": "dentist nov 20 2pm"}))
    assert times(out, "ski trip") == []
    assert "2026-11-19T17:00" not in times(out, "gym")
    assert real not in {f["id"] for f in out["plan"]["fixed"]}


def seen(fixed: list[dict]) -> list[tuple]:
    return [(f["title"], f["start"], f["end"], f.get("optional")) for f in fixed if f["start"] > "2026-11-09"]


def test_it_is_the_event_the_calendar_shows_once_kept(app: App) -> None:
    """The same answer the calendar gives: whether it's optional too, which its look goes by."""
    app.do("rule_add", text="yoga is optional")
    replan(app.conn, app.now_utc)
    change = {"command": "add", "input": {"text": "yoga every wed 6pm"}}
    trial = seen(tried(app, ("add", change["input"]))["plan"]["fixed"])
    app.do("whatif_keep", changes=[change])
    kept = seen(app.do("plan", start="2026-11-09T00:00", end="2027-12-01T00:00")["fixed"])
    assert trial == kept and trial[0][3] is True
