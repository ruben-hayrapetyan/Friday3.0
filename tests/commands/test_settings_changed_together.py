"""Two changes to one setting made at the same moment are both kept (23 Dec, the audit: two rules switched off one after
the other while a plan was being saved both said Saved, and one was on again). Each command reads the settings once it
has the database to itself, never before it waited for it."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from friday.commands import registry
from friday.core.db import connect
from friday.core.time import CLOCK
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def meanwhile(app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, /, **payload: Any) -> None:
    """While the next command waits for the database, another connection runs `name` and is done first."""
    real, waiting = registry.begin_write, [True]

    def wait(conn: sqlite3.Connection, who: str) -> None:
        if waiting:
            waiting.clear()
            other = connect(tmp_path / "friday.db")
            registry.run(other, name, payload, now_utc=app.now_utc, provisional=False)
            other.close()
        real(conn, who)

    monkeypatch.setattr(registry, "begin_write", wait)


def test_two_rules_switched_off_are_both_off(app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    first, second = [r["name"] for r in app.do("rules") if r["enabled"]][:2]
    meanwhile(app, monkeypatch, tmp_path, "rule_set", name=first, enabled=False)
    app.do("rule_set", name=second, enabled=False)
    on = {r["name"]: r["enabled"] for r in app.do("rules")}
    assert (on[first], on[second]) == (False, False)


def test_two_kinds_added_are_both_there(app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    meanwhile(app, monkeypatch, tmp_path, "kind_add", name="Alpha", like="Errand")
    app.do("kind_add", name="Beta", like="Errand")
    assert {"Alpha", "Beta"} <= set(app.do("settings")["presets"])


def test_a_change_waiting_on_your_clock_is_worded_on_the_new_one(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[str] = []
    real = registry.log_start
    monkeypatch.setattr(registry, "log_start", lambda *a: (seen.append(CLOCK.get()), real(*a))[1])
    meanwhile(app, monkeypatch, tmp_path, "settings_set", key="clock", value="24h")
    app.do("add", title="Essay", duration_min=60)
    assert seen[-1] == "24h"
