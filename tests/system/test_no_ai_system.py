"""None as the AI (tests/features.toml: ai), the whole pipeline (24 Dec, the user's answer: "Nothing is sent to an AI"):
a real `fridayd serve`, set up, with a `claude` command on this computer that notes each time it's run. Nobody chose an
AI, so its jobs go round with a syllabus and an event to sort, and it isn't run; once Claude is chosen, it is."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.system.test_beat_plan_system import Friday

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@pytest.fixture(scope="module")
def asked(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """What the stand-in `claude` was run with, a line each time; it answers nothing."""
    folder = tmp_path_factory.mktemp("command")
    (folder / "claude").write_text(f'#!/bin/sh\necho "$*" >> "{folder}/asked"\nexit 1\n')
    (folder / "claude").chmod(0o755)
    return folder / "asked"


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory, asked: Path) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("none"), FRIDAY_CLAUDE=str(asked.parent / "claude"))
    yield server
    server.stop()


def rounds(friday: Friday) -> list[tuple[str, int]]:
    """When the jobs that read your mail and rate your events last went round."""
    db = sqlite3.connect(friday.folder / "data" / "friday.db")
    try:
        names = "SELECT name, last_run_utc FROM job_runs WHERE name IN ('sync', 'ratings') ORDER BY name"
        return db.execute(names).fetchall()
    finally:
        db.close()


def test_a_command_on_this_computer_is_run_only_once_you_choose_it(friday: Friday, asked: Path) -> None:
    night = {"bedtime": "23:30", "wake": "07:30", "margin_min": 60}
    friday.c("settings_set", key="sleep", value=dict.fromkeys(DAYS, night))
    assert friday.q("settings")["llm"]["provider"] == "none"
    said = friday.c("document_add", name="Bio 101", content="PS1 is due Friday at 5pm.")["message"]
    assert "No AI is chosen: choose one in Settings → Integrations → AI" in said
    friday.c("add", title="Poker night", when="fixed", start="2027-01-05T19:00", end="2027-01-05T22:00")
    before = dict(rounds(friday))

    def gone_round() -> bool:
        now = dict(rounds(friday))
        return len(now) == 2 and all(at != before.get(name) for name, at in now.items())

    friday.until(gone_round, 150)
    refused = friday.http.post("/api/c/ask_claude", json={"text": "move my 5pm"})
    assert refused.status_code == 422 and "No AI is chosen" in refused.json()["message"]
    assert not asked.exists()
    assert not friday.q("status")["problems"] and friday.q("documents")[0]["status"] == "reading"
    friday.c("settings_set", key="llm", value={"provider": "claude"})
    friday.until(asked.exists, 150)  # what waited is read
