"""The day's questions appear together (5 Dec): written one by one as they were drawn, a read between two found some of
them (debian under load: the review asked one of three, and the learning pipeline's later steps failed)."""

import sqlite3
from pathlib import Path

import pytest

from friday.commands import refit
from friday.commands.refit import prepare_questions
from friday.core.db import connect, transaction
from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=3)
    for text in ("essay due wed 17:00 ~3h", "reading due wed ~2h", "laundry ~1h", "PS2 due wed 12:00 ~2h", "gym ~1h"):
        app.do("add", text=text)
    replan(app.conn, app.now_utc)
    return app


def questions(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM comparisons WHERE source = 'question'").fetchone()[0]


def test_a_read_while_they_are_drawn_finds_none_of_them(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Glass-box: each pick after the first looks from another connection, as the review would."""
    other = connect(tmp_path / "friday.db")
    seen: list[int] = []
    choose = refit.choose

    def looking(*args: object, **kwargs: object) -> int | None:
        seen.append(questions(other))
        return choose(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(refit, "choose", looking)
    made = prepare_questions(app.conn, app.now_utc)
    assert made >= 2 and len(seen) >= 2  # more than one, or nothing could be seen half-made
    assert set(seen) == {0} and questions(other) == made


def test_a_write_that_fails_leaves_none_of_them(app: App) -> None:
    """Black-box: the second question refused by the database, the first isn't kept either."""
    app.conn.execute(
        "CREATE TEMP TRIGGER one_only BEFORE INSERT ON comparisons "
        "WHEN (SELECT count(*) FROM comparisons WHERE source = 'question') >= 1 "
        "BEGIN SELECT RAISE(ABORT, 'one only'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="one only"):
        prepare_questions(app.conn, app.now_utc)
    assert questions(app.conn) == 0 and not app.conn.in_transaction
    app.conn.execute("DROP TRIGGER one_only")
    assert prepare_questions(app.conn, app.now_utc) >= 1  # and the day's are drawn the next time


def test_inside_a_callers_transaction_they_go_with_it(app: App) -> None:
    """A caller's own transaction (the sample term's) keeps them, or undoes them, with the rest of its work."""
    with pytest.raises(RuntimeError), transaction(app.conn):
        assert prepare_questions(app.conn, app.now_utc) >= 1
        raise RuntimeError("the caller's work failed")
    assert questions(app.conn) == 0
    with transaction(app.conn):
        made = prepare_questions(app.conn, app.now_utc)
    assert made >= 1 and questions(app.conn) == made
