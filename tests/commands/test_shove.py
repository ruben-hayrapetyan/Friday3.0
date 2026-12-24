"""Shove (DESIGN §15.4): ranges that can't be read are refused in words, keeping the must-dos locks their planned
time and clears only the gaps around it, and unshove with nothing shoved says so."""

from pathlib import Path
from typing import Any

import pytest

from friday.api.commands import MustDo
from friday.commands import shove as shoving
from friday.commands.registry import run
from friday.core.db import connect
from friday.core.items import FieldError
from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.mark.parametrize(
    ("said", "answer"),
    [
        ("", "say how long, or which times or days"),
        ("12:00-13:00 blah", "'blah' isn't a day"),
        ("lots", "'lots' isn't a length, a time range, `rest` or `day …`"),
        ("day blursday", "'blursday' isn't a day"),
    ],
)
def test_a_range_that_cannot_be_read_is_refused_in_words(app: App, said: str, answer: str) -> None:
    with pytest.raises(FieldError, match=answer) as refused:
        app.do("shove", range=said)
    assert refused.value.field == "range"


def blocks_of(app: App, item_id: int) -> list[dict[str, Any]]:
    """An item's times in the current plan, the earliest first."""
    rows = app.conn.execute(
        "SELECT b.start_utc, b.end_utc FROM blocks b JOIN plans p ON p.id = b.plan_id "
        "WHERE p.status = 'current' AND b.item_id = ? ORDER BY b.start_utc",
        [item_id],
    )
    return [dict(r) for r in rows]


def test_keeping_the_must_dos_locks_their_time_and_clears_the_gaps(app: App) -> None:
    essay = app.do("add", text="essay due mon 17:00 ~4h")["item"]["id"]
    app.do("add", text="laundry ~1h")  # planned on another day: not kept
    app.do("replan")
    planned = [(b["start_utc"], b["end_utc"]) for b in blocks_of(app, essay)]
    asked = app.do("shove", range="09:00-17:00")
    assert asked["created"] == [] and [m["item_id"] for m in asked["must_do"]] == [essay]
    assert asked["message"] == "Clearing that would make these later: essay (+4 h)"
    out = app.do("shove", range="09:00-17:00", decision="keep_must_dos")
    # what's left of 9 to 5 around the essay's own times, whichever the plan gave it: its breaks, and after it
    edges = ["2026-10-19T13:00Z", *(edge for block in planned for edge in block), "2026-10-19T21:00Z"]
    gaps = [(a, b) for a, b in zip(edges[::2], edges[1::2], strict=True) if a < b]
    assert len(planned) > 1 and out["day"] == "2026-10-19"
    assert out["message"].startswith("Cleared today ") and out["message"].count("; ") == len(gaps) - 1
    assert out["message"].endswith("–5pm")
    cleared = [i for i in app.table("items") if i["id"] in out["created"]]
    assert sorted((i["start_utc"], i["end_utc"]) for i in cleared) == gaps
    locks = [(p["item_id"], p["start_utc"], p["end_utc"], p["kind"]) for p in app.table("pins")]
    assert locks == [(essay, start, end, "locked") for start, end in planned]


def test_unshove_with_nothing_shoved_says_so(app: App) -> None:
    with pytest.raises(FieldError, match="no shove to remove") as refused:
        app.do("unshove")
    assert refused.value.field == "id"


# 23 Dec, the audit: "Keep must-dos" did nothing you could see when the must-dos filled the time (an empty "Cleared ",
# the same question again, a lock nobody asked about), and pressed again it cleared the time over them and made the
# work late. And when what goes late isn't what sits in the range, it cleared the range all the same.
FULL = "All of that time is must-dos, so nothing was cleared"


def busy(app: App, *spans: tuple[str, str]) -> None:
    for start, end in spans:
        app.do("add", title="Class", when="fixed", start=f"2026-10-19T{start}", end=f"2026-10-19T{end}")


def late(app: App) -> dict[str, float]:
    replan(app.conn, app.now_utc)
    return {x["title"]: x["hours"] for x in app.do("status")["late_items"]}


def full_morning(app: App) -> int:
    """A 3-hour essay due 12:30pm, planned from now to noon, and class for the rest of the day."""
    busy(app, ("12:30", "23:30"))
    essay = app.do("add", title="Essay", duration_min=180, due="2026-10-19T12:30")["item"]["id"]
    assert late(app) == {}
    return essay


def test_must_dos_that_fill_the_range_are_kept_however_often_you_press_it(app: App) -> None:
    full_morning(app)
    assert [m["title"] for m in app.do("shove", range="1h")["must_do"]] == ["Essay"]
    for _ in range(3):
        out = app.do("shove", range="1h", decision="keep_must_dos")
        assert (out["created"], out["must_do"], out["message"], out["day"]) == ([], [], FULL, None)
        assert app.table("pins") == []  # nothing changed, so nothing is locked either
    assert late(app) == {}


def test_time_you_locked_yourself_is_asked_about_and_kept_as_any_other(app: App) -> None:
    essay = full_morning(app)
    app.do("pin", id=essay, start="2026-10-19T09:00", end="2026-10-19T12:00")
    assert late(app) == {}
    asked = app.do("shove", range="1h")
    assert asked["created"] == [] and [m["title"] for m in asked["must_do"]] == ["Essay"]
    out = app.do("shove", range="1h", decision="keep_must_dos")
    assert out["created"] == [] and out["message"] == FULL and len(app.table("pins")) == 1
    assert late(app) == {}


def two_due_at_five(app: App) -> None:
    """Free from 11:30am to 5pm: 5 h 30 min for 5 hours of work, all due at 5."""
    busy(app, ("09:00", "11:30"), ("17:00", "23:30"))
    for title in ("Problem set", "Essay"):
        app.do("add", title=title, duration_min=150, due="2026-10-19T17:00")
    assert late(app) == {}


def test_keeping_the_must_dos_never_makes_one_late_though_it_has_no_time_in_the_range(app: App) -> None:
    two_due_at_five(app)
    first = min(app.do("plan")["blocks"], key=lambda b: b["start"])  # what sits in the range, not all of what's late
    asked = app.do("shove", range="12:00-13:00")
    assert asked["must_do"] and first["start"] < "2026-10-19T12:00"
    out = app.do("shove", range="12:00-13:00", decision="keep_must_dos")
    assert out["created"] == [] and out["message"] == FULL and app.table("pins") == []
    assert late(app) == {}


def test_the_gaps_between_all_the_due_work_are_what_it_clears(app: App) -> None:
    two_due_at_five(app)
    assert app.do("shove", range="11:30-17:00")["must_do"]
    out = app.do("shove", range="11:30-17:00", decision="keep_must_dos")
    assert out["created"] and out["message"].startswith("Cleared today ")
    assert late(app) == {}
    again = app.do("shove", range="11:30-17:00", decision="keep_must_dos")
    assert late(app) == {}, again


def test_when_keeping_all_of_it_still_isnt_enough_nothing_is_cleared_and_it_says_so(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.do("add", title="Essay", duration_min=60, due="2026-10-19T20:00")
    replan(app.conn, app.now_utc)
    found = [MustDo(item_id=1, title="Essay", extra_late_hours=1.0, planned_hours_in_range=0.0)]
    monkeypatch.setattr(shoving, "must_dos_if_any", lambda *_: found)
    out = app.do("shove", range="20:00-21:00", decision="keep_must_dos")
    assert (out["created"], out["must_do"]) == ([], []) and app.table("pins") == []
    assert out["message"] == "Can't clear that without making Essay late"


# 23 Dec, the audit: the must-dos were worked out (seconds of planning, up to ten on a full week) with the database
# held, so a tick or a timer pressed meanwhile waited for it, and failed after five seconds.
def test_the_must_dos_are_worked_out_with_the_database_free_for_other_clicks(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    essay = full_morning(app)
    laundry = app.do("add", title="Laundry", duration_min=30)["item"]["id"]
    replan(app.conn, app.now_utc)
    real, times = shoving.must_dos, []

    def meanwhile(*args: Any) -> list[MustDo]:
        assert not app.conn.in_transaction
        if not times:  # another window ticks something off while Friday works it out
            run(connect(tmp_path / "friday.db"), "done", {"id": laundry}, now_utc=app.now_utc, provisional=False)
        times.append(1)
        return real(*args)

    monkeypatch.setattr(shoving, "must_dos", meanwhile)
    asked = app.do("shove", range="1h")
    assert [m["item_id"] for m in asked["must_do"]] == [essay]
    assert len(times) == 2  # your plan changed meanwhile: worked out again for the plan you have now
    assert app.do("item", id=laundry)["item"]["status"] == "done"
    assert app.do("shove", range="1h", decision="keep_must_dos")["message"] == FULL


def test_a_preview_of_a_shove_works_them_out_the_same_way_and_keeps_nothing(app: App) -> None:
    essay = full_morning(app)
    out = app.full("shove", payload={"range": "1h"}, preview=True)
    assert out.preview and [m["item_id"] for m in out.result["must_do"]] == [essay]
    cleared = app.full("shove", payload={"range": "19:00-20:00 tue"}, preview=True)
    assert cleared.result["created"] and not [i for i in app.table("items") if i["title"] == "Shoved"]
