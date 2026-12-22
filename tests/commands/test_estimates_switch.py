"""The "Adjust new estimates automatically" switch keeps your choice from the first click (Friday Notes, 23 Nov: the
first click said "Nothing learned yet" and the switch stayed off until Friday was quit and reopened; older than 0.6.6).
On from the start since 22 Dec: Friday's lengths come from what you timed until you switch it off. Monday 19 Oct 2026,
9am."""

from pathlib import Path

import pytest

from friday.planner.store import kv_set
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def timed(app: App) -> None:
    for _ in range(3):
        made = app.do("add", title="Chem problem set", preset="Assignment", duration_min=60)["item"]["id"]
        app.do("done", id=made, actual_min=300)


def new_length(app: App) -> int:
    return app.do("add", title="Chem problem set", preset="Assignment")["item"]["duration_min"]


def test_its_on_from_the_start(app: App) -> None:
    assert app.do("learning")["durations_wanted"] is True
    timed(app)
    assert new_length(app) == 300


def test_switched_off_before_anything_is_timed_it_stays_off(app: App) -> None:
    app.do("learn_module", module="durations", use=False)
    assert app.do("learning")["durations_wanted"] is False
    timed(app)
    assert new_length(app) == 120
    assert app.do("learning")["durations"] == {"in_use": False, "n": 3}


def test_switched_on_again_what_you_timed_meanwhile_counts(app: App) -> None:
    app.do("learn_module", module="durations", use=False)
    timed(app)
    app.do("learn_module", module="durations", use=True)
    assert new_length(app) == 300


def test_a_choice_made_before_22_dec_is_kept(app: App) -> None:
    kv_set(app.conn, "learned_durations_wanted", False)
    timed(app)
    assert new_length(app) == 120


def test_switching_it_on_wins_over_off_in_settings(app: App) -> None:
    """Settings → Learning could say Off while Insights' switch said on, and neither turned the other."""
    app.do("settings_set", key="learn", value={"durations": "off"})
    timed(app)
    assert app.do("learning")["durations_wanted"] is False
    app.do("learn_module", module="durations", use=True)
    assert app.do("learning")["durations_wanted"] is True and new_length(app) == 300
    app.do("learn_module", module="durations", use=False)
    assert app.do("learning")["durations_wanted"] is False
