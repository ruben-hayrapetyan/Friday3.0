"""No AI at all (24 Dec, the user's answer: "None: Friday plans and times as always. Nothing is sent to an AI.").
With None chosen nothing asks any AI: not Claude Code found on the computer, not a key left behind, not the nightly
jobs, not the sorting of events. A new Friday starts with None; one in use before keeps the AI it had. Nothing real is
asked: every way there is to an AI is a stand-in that writes down that it was reached."""

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from friday.commands.registry import run
from friday.core import db
from friday.core.db import connect, rows
from friday.core.integrations import PROVIDERS, LlmSettings
from friday.core.items import FieldError
from friday.ingest import llm, local_models
from friday.planner.store import another_ai, load_settings
from friday.server import jobs
from friday.server.events import Hub
from friday.sim.fakes import FakeGoogle, answered, event
from tests.commands.helpers import App, new_app

WHERE = "Settings → Integrations → AI"
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FRIDAY_AI_KEY", "GEMINI_API_KEY", "XAI_API_KEY", "META_API_KEY")


class Reached:
    """Every AI there is a way to: what was reached, and what each was asked."""

    def __init__(self) -> None:
        self.ways: list[str] = []
        self.asked: list[str] = []
        self.then: Any = None  # called after each question, as you doing something meanwhile

    def way(self, name: str) -> Any:
        def made(*_: Any, **__: Any) -> Any:
            self.ways.append(name)
            return SimpleNamespace(messages=SimpleNamespace(create=lambda **request: self.create(name, request)))

        return made

    def create(self, name: str, request: dict[str, Any]) -> Any:
        self.asked.append(f"{name}: {json.dumps(request['messages'])}")
        if self.then is not None:
            self.then()
        return answered({"items": [], "events": [], "is_syllabus": False, "ok": True, "reply": "", "actions": []})


@pytest.fixture
def every_ai(monkeypatch: pytest.MonkeyPatch, no_personal_config: Path) -> Reached:
    """Claude Code, codex and agy installed and signed in, a key of every kind in the environment and in secrets.toml,
    and Ollama running with a model."""
    reached = Reached()
    for found in ("cli_path", "codex_path", "gemini_path"):
        monkeypatch.setattr(llm, found, lambda found=found: reached.ways.append(found) or Path("/bin") / found)
    for made in ("CliClient", "CodexClient", "GeminiCliClient", "OpenAIClient"):
        monkeypatch.setattr(llm, made, reached.way(made))
    monkeypatch.setattr(llm.anthropic, "Anthropic", reached.way("Anthropic"))
    monkeypatch.setattr(local_models.Ollama, "models", lambda self: reached.ways.append("Ollama") or {"m:latest": 1})
    for key in KEYS:
        monkeypatch.setenv(key, "sk-left-behind")
    sections = {info.section for info in PROVIDERS.values() if info.section}
    (no_personal_config / "secrets.toml").write_text(
        "".join(f'[{section}]\napi_key = "sk-left-behind"\n' for section in sorted(sections))
    )
    return reached


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def choose(app: App, provider: str) -> None:
    app.do("settings_set", key="llm", value={"provider": provider})


def with_work_for_an_ai(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """A calendar with a new event, two syllabi, a message of your mail's and a Slack mention: all the jobs send."""
    talk = event("talk", "Talk about bridges", "2026-10-21T15:00", "2026-10-21T16:00")
    google = FakeGoogle({"home@group": [talk]}, names={"home@group": "Home"})
    monkeypatch.setattr(jobs, "SAMPLE_APIS", {"google": google})
    app.do("settings_set", key="gcal", value={"read": ["Home"], "trusted": ["Home"]})
    app.do("add", title="Poker night", when="fixed", start="2026-10-20T19:00", end="2026-10-20T23:00")
    app.do("document_add", name="Syllabus", content="PS1 is due Friday at 5pm.")
    app.do("document_add", name="Lab guide", content="The lab report is due Monday.")
    for kind in ("gmail", "mail", "slack"):
        source = "INSERT INTO sources (user_id, kind, name) VALUES (1, ?, ?)"
        said = app.conn.execute(source, [kind, kind]).lastrowid
        app.conn.execute(
            "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, title, content, "
            "media_type, status) VALUES (1, ?, ?, '2026-10-19T13:00Z', '', ?, 'Could you send the form by Friday?', "
            "'text/plain', 'new')",
            [said, f"{kind}-1", f"From {kind}"],
        )


def days_pass(app: App, tmp_path: Path, days: int = 2) -> set[str]:
    """Every job run as it's due, hour by hour, the nights too."""
    ran: set[str] = set()
    for hour in range(days * 24 + 1):
        ran |= set(jobs.run_due(app.conn, app.now_utc + hour * 60, Hub(), None, tmp_path / "backups"))
    return ran


class TestNobodyIsAsked:
    def test_with_none_no_ai_is_even_looked_for(self, every_ai: Reached) -> None:
        none = LlmSettings(provider="none", model="claude-sonnet-5-5", via="command")
        assert llm.client(none) is None and llm.client() is None
        said = llm.describe(none)
        assert (said["provider"], said["name"], said["ready"], said["key"], said["cli"]) == (
            "none", "AI", False, False, False,
        )  # fmt: skip
        assert said["why"] == llm.missing(none) == f"No AI is chosen: choose one in {WHERE}"
        assert llm.models_of(none) == [] and llm.key_source("none") == (None, "")
        assert every_ai.ways == []
        for provider in ("claude", "openai", "gemini", "grok", "local"):  # each of the ways there is, else
            assert llm.client(LlmSettings(provider=provider, model="m")) is not None, provider

    def test_a_new_friday_starts_with_none(self, app: App) -> None:
        assert app.do("settings")["llm"]["provider"] == "none" and LlmSettings().model == ""
        assert app.do("inbox")["llm"]["name"] == "AI"

    def test_every_job_of_two_days_asks_nobody(
        self, app: App, every_ai: Reached, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        with_work_for_an_ai(app, monkeypatch)
        ran = days_pass(app, tmp_path)
        assert {"nightly", "sync", "integrations", "ratings", "questions", "clashes", "meals"} <= ran
        assert every_ai.ways == [] and every_ai.asked == []
        waiting = [r["title"] for r in app.table("raw_inputs") if r["status"] == "new"]
        assert waiting == ["Syllabus", "Lab guide", "From gmail", "From mail", "From slack"]  # they wait, unread
        # a choice, not trouble with your mail (Slack says it isn't signed in, which it isn't here)
        assert not any("AI" in (s["last_error"] or "") for s in app.table("sources"))
        for document in app.do("documents"):  # and each says what it waits for
            assert (document["status"], document["error"]) == ("reading", f"No AI is chosen: choose one in {WHERE}.")
        assert "Talk about bridges" in [i["title"] for i in app.table("items")]  # Friday's own rules sorted it
        assert not any("AI" in said for said in app.do("status")["problems"])  # chosen, so nothing's wrong: no banner

    def test_the_same_two_days_with_claude_chosen_ask_it_for_all_of_them(
        self, app: App, every_ai: Reached, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """What the test above proves is only as good as the work there was to ask about."""
        choose(app, "claude")
        with_work_for_an_ai(app, monkeypatch)
        days_pass(app, tmp_path)
        asked = " ".join(every_ai.asked)
        for each in ("Talk about bridges", "Poker night", "PS1 is due", "lab report", "send the form"):
            assert each in asked, each
        assert {r["status"] for r in app.table("raw_inputs")} <= {"extracted", "accepted", "ignored"}

    def test_every_question_you_put_says_where_to_choose_one(self, app: App, every_ai: Reached) -> None:
        for command, given in (
            ("ask_claude", {"text": "move my 5pm"}),
            ("ask_claude", {"text": "no mornings", "purpose": "rule"}),
            ("ask_ai", {"text": "essay sometime"}),
        ):
            with pytest.raises(FieldError, match=f"No AI is chosen: choose one in {WHERE}"):
                app.do(command, **given)
        assert {c["said"] for c in app.do("ai_check")} == {f"No AI is chosen: choose one in {WHERE}"}
        assert f"No AI is chosen: choose one in {WHERE}" in app.do("document_add", name="S", content="PS1")["message"]
        assert every_ai.ways == []

    @pytest.mark.parametrize("then", ["none", "openai"])
    def test_none_chosen_while_it_reads_stops_what_was_still_to_go(
        self, app: App, every_ai: Reached, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, then: str
    ) -> None:
        choose(app, "claude")
        with_work_for_an_ai(app, monkeypatch)
        app.do("settings_set", key="gcal", value={"read": []})

        def change() -> None:
            every_ai.then = None
            choose(app, then)

        every_ai.then = change
        jobs.sync_sources(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)
        claude, others = [[a for a in every_ai.asked if a.startswith("CliClient") is mine] for mine in (True, False)]
        assert len(claude) == 1 and others == [] if then == "none" else len(claude) == 1  # the one it was reading
        # the other four go to what you chose: nobody, or the next to be asked
        assert len([r for r in app.table("raw_inputs") if r["status"] == "new"]) + len(others) == 4

    def test_events_still_to_sort_or_rate_stop_too(
        self, app: App, every_ai: Reached, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        choose(app, "claude")
        many = [event(f"e{n}", f"Talk {n}", "2026-10-21T15:00", "2026-10-21T16:00") for n in range(120)]
        google = FakeGoogle({"home@group": many}, names={"home@group": "Home"})
        monkeypatch.setattr(jobs, "SAMPLE_APIS", {"google": google})
        app.do("settings_set", key="gcal", value={"read": ["Home"], "trusted": ["Home"]})
        every_ai.then = lambda: choose(app, "none")
        jobs.sync_sources(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)
        assert len(every_ai.asked) == 1  # 50 of the 120, not three times
        choose(app, "claude")
        jobs.rate_events(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)
        assert len(every_ai.asked) == 2  # 40 of them, not three times

    def test_choosing_one_reads_what_waited(
        self, app: App, every_ai: Reached, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        with_work_for_an_ai(app, monkeypatch)
        days_pass(app, tmp_path, 0)
        choose(app, "claude")
        jobs.run_due(app.conn, app.now_utc + 1, Hub(), None, tmp_path / "backups")
        assert not [r for r in app.table("raw_inputs") if r["status"] == "new"]


class TestALocalModelComing:
    def test_one_still_downloading_doesnt_become_your_ai_after_none(
        self, app: App, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stopped = []
        monkeypatch.setattr(local_models.DOWNLOADS, "cancel", lambda: stopped.append(True) or True)
        choose(app, "claude")
        assert stopped == []
        choose(app, "none")
        assert stopped == [True]


class TestFridayToml:
    def test_a_claude_model_named_alone_chooses_claude_as_it_always_did(self, app: App) -> None:
        app.do("settings_set", key="llm", value={"model": "claude-haiku-5-5"})
        now = app.do("settings")["llm"]
        assert (now["provider"], now["model"], now["small_model"]) == ("claude", "claude-haiku-5-5", "claude-haiku-5-5")

    def test_a_daily_limit_alone_chooses_nothing(self, app: App) -> None:
        app.do("settings_set", key="llm", value={"daily_calls": 5})
        now = app.do("settings")["llm"]
        assert (now["provider"], now["daily_calls"], now["model"]) == ("none", 5, "")

    def test_none_with_a_model_named_stays_none(self, app: App) -> None:
        app.do("settings_set", key="llm", value={"provider": "none", "model": "claude-haiku-5-5"})
        assert app.do("settings")["llm"]["provider"] == "none"


def before_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> sqlite3.Connection:
    """A database as it was before there was a None."""
    every, before = db.MIGRATIONS, tmp_path / "before"
    before.mkdir()
    for file in every.glob("*.sql"):
        if db.number_of(file) < 59:
            (before / file.name).write_text(file.read_text())
    monkeypatch.setattr(db, "MIGRATIONS", before)
    conn = connect(tmp_path / "friday.db")
    monkeypatch.setattr(db, "MIGRATIONS", every)
    return conn


def saved(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings (user_id, key, value, version, updated_utc) VALUES (1, ?, ?, 7, '2026-12-01T10:00Z')",
        [key, json.dumps(value)],
    )


NIGHT = {"bedtime": "23:30", "wake": "07:30", "margin_min": 60}
SLEEP = dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), NIGHT)


class TestTheUpdate:
    """Who's new and who isn't: migration 059."""

    def after(self, conn: sqlite3.Connection, tmp_path: Path) -> LlmSettings:
        conn.close()
        return load_settings(connect(tmp_path / "friday.db"))["llm"]

    @pytest.mark.parametrize("key", ["time", "sleep"])
    def test_one_in_use_that_never_chose_keeps_claude(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str
    ) -> None:
        conn = before_none(tmp_path, monkeypatch)
        saved(conn, key, {"timezone": "America/New_York"} if key == "time" else SLEEP)
        now = self.after(conn, tmp_path)
        assert (now.model, now.small_model) == PROVIDERS["claude"].models
        assert now == LlmSettings(provider="claude")

    def test_one_that_chose_keeps_its_choice_whole(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        conn = before_none(tmp_path, monkeypatch)
        saved(conn, "time", {"timezone": "America/New_York"})
        saved(conn, "llm", {"provider": "openai", "model": "gpt-9", "small_model": "gpt-9", "daily_calls": 9})
        now = self.after(conn, tmp_path)
        assert (now.provider, now.model, now.daily_calls) == ("openai", "gpt-9", 9)

    def test_one_saved_without_a_provider_meant_claude(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        conn = before_none(tmp_path, monkeypatch)
        saved(conn, "time", {"timezone": "America/New_York"})
        saved(conn, "llm", {"daily_calls": 9})
        now = self.after(conn, tmp_path)
        assert (now.provider, now.daily_calls) == ("claude", 9)

    def test_a_new_one_starts_with_none_and_keeps_it_at_the_next_start(self, tmp_path: Path) -> None:
        conn = connect(tmp_path / "friday.db")
        run(conn, "settings_set", {"key": "time", "value": {"timezone": "America/New_York"}}, now_utc=0, actor="cli")
        run(conn, "settings_set", {"key": "sleep", "value": SLEEP}, now_utc=0, actor="cli")
        assert self.after(conn, tmp_path).provider == "none"  # opened again: the migration ran once, before

    def test_a_database_nobody_set_up_yet_is_a_new_persons(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        conn = before_none(tmp_path, monkeypatch)
        saved(conn, "clock", "24h")
        assert self.after(conn, tmp_path).provider == "none"


def test_another_ai_is_told_by_its_provider(app: App) -> None:
    asked = load_settings(app.conn)["llm"]
    assert not another_ai(app.conn, asked)
    app.do("settings_set", key="llm", value={"daily_calls": 7})
    assert not another_ai(app.conn, asked)
    choose(app, "claude")
    assert another_ai(app.conn, asked)
    assert rows(app.conn, "SELECT count(*) AS n FROM settings WHERE key = 'llm'") == [{"n": 1}]
