"""Shove in What if (24 Dec, the user's answer): the real Shove's question, asked before the shove is tried and with
what is being tried counted; what is tried is what you chose, its line says so, and Keep makes exactly that."""

from pathlib import Path

import pytest

from friday.commands import shove, whatif
from friday.core.time import format_utc, parse_local, to_utc
from tests.commands.helpers import TZ, App, new_app
from tests.commands.test_whatif import essay_day, tried

AFTERNOON = "14:00-18:00 +0d"  # the only time the essay, 3 h of work, has: an hour of it is free
TABLES = ("items", "pins", "command_log", "plans", "kv", "settings")


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    whatif.BEFORE.clear()
    whatif.LATE.clear()
    return new_app(tmp_path)


def asks(app: App, *changes: tuple[str, dict], range: str = AFTERNOON, decision: str = "ask") -> dict:
    trying = [{"command": c, "input": i} for c, i in changes]
    return app.do("whatif_shove", changes=trying, range=range, decision=decision)


def names(out: dict) -> list[str]:
    return [m["title"] for m in out["must_do"]]


def shoved(app: App) -> list[tuple[str, str]]:
    return [(r["start_utc"], r["end_utc"]) for r in app.table("items") if r["title"] == "Shoved"]


def test_it_asks_what_the_real_one_asks_and_makes_nothing(app: App) -> None:
    essay_day(app)
    was = [app.table(t) for t in TABLES]
    out = asks(app)
    assert [app.table(t) for t in TABLES] == was
    assert names(out) == ["Essay"] and out["nothing"] is None
    assert out["must_do"] == app.do("shove", range=AFTERNOON)["must_do"]


def test_with_nothing_late_it_asks_nothing(app: App) -> None:
    essay_day(app)
    assert names(asks(app, range="14:00-14:30 +0d")) == []


def test_what_is_being_tried_counts(app: App) -> None:
    essay = essay_day(app)
    shorter = ("edit", {"id": essay, "duration_min": 30})
    assert names(asks(app, shorter, range="14:00-16:00 +0d")) == []
    first = ("shove", {"range": "14:00-15:00 +0d", "decision": "shove_anyway"})
    assert names(asks(app, first, range="17:00-17:30 +0d")) == ["Essay"]  # fine alone, late after the first
    assert names(asks(app, range="17:00-17:30 +0d")) == []


def test_kept_must_dos_stay_and_only_the_rest_is_tried_and_made(app: App) -> None:
    essay = essay_day(app)
    assert asks(app, decision="keep_must_dos")["nothing"] is None
    keeping = ("shove", {"range": AFTERNOON, "decision": "keep_must_dos"})
    out = tried(app, keeping)
    (change,) = out["changes"]
    assert change["said"] == "Keep today 2–6pm free, Essay kept there" and change["error"] is None
    assert out["later"] == [] and change["late"] == []
    shown = sorted((f["start"], f["end"]) for f in out["plan"]["fixed"] if f["title"] == "Shoved")
    hours = [b for b in out["plan"]["blocks"] if b["item_id"] == essay]
    assert shown and hours and not any(b["start"] < end and b["end"] > start for b in hours for start, end in shown)
    assert not shoved(app), "only tried"
    app.do("whatif_keep", changes=[{"command": keeping[0], "input": keeping[1]}])
    assert shoved(app) == [tuple(format_utc(to_utc(parse_local(t), TZ)) for t in span) for span in shown]
    assert {p["item_id"] for p in app.table("pins") if p["kind"] == "locked"} == {essay}


def test_shoved_anyway_its_line_says_what_goes_late_as_the_question_did(app: App) -> None:
    essay_day(app)
    (must,) = asks(app)["must_do"]
    anyway = ("shove", {"range": AFTERNOON, "decision": "shove_anyway"})
    (change,) = tried(app, anyway)["changes"]
    said = whatif.hours(must["extra_late_hours"] * 60)
    assert change["said"] == f"Keep today 2–6pm free, Essay {said} late"
    whatif.LATE.clear()  # Friday started again meanwhile: worked out again, the same
    assert tried(app, anyway)["changes"][0]["said"] == change["said"]
    app.do("whatif_keep", changes=[{"command": anyway[0], "input": anyway[1]}])
    assert shoved(app) == [("2026-10-19T18:00Z", "2026-10-19T22:00Z")] and not app.table("pins")


def test_one_that_makes_nothing_late_says_only_its_time(app: App) -> None:
    essay_day(app)
    (change,) = tried(app, ("shove", {"range": "14:00-14:30 +0d", "decision": "ask"}))["changes"]
    assert change["said"] == "Keep today 2–2:30pm free"


def test_with_all_of_it_must_dos_it_says_why_nothing_would_be_kept_free(app: App) -> None:
    essay_day(app)
    (block,) = [b for b in app.do("plan")["blocks"] if b["title"] == "Essay"]
    within = f"{block['start'][11:]}-{block['end'][11:]} +0d"
    out = asks(app, range=within, decision="keep_must_dos")
    assert out["nothing"] == "All of that time is must-dos, so nothing was cleared"
    assert out["nothing"] == app.do("shove", range=within, decision="keep_must_dos")["message"]


def test_the_question_is_worked_out_with_the_database_free(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """Seconds on a full week: a press elsewhere meanwhile isn't kept waiting."""
    essay_day(app)
    held: list[bool] = []
    real = shove.must_dos_if_any

    def seen(ctx, *rest):  # noqa: ANN001, ANN002, ANN202
        held.append(ctx.conn.in_transaction)
        return real(ctx, *rest)

    monkeypatch.setattr(shove, "must_dos_if_any", seen)
    asks(app, ("shove", {"range": "14:00-14:30 +0d", "decision": "shove_anyway"}))
    assert held and not any(held)
