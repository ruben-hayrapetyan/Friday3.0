"""Google's `agy` is never handed a mail (24 Dec, the user's answer: "don't offer it for mail"). It takes what it's
asked on its command line, which any program on the computer can list, whoever's account it runs in. A mailbox's
messages are read with the Gemini key behind it when there's a key and a model; without them they wait, and the mailbox
says why and what to choose. What isn't mail (a document, Slack) goes to it as before. No command or service is asked:
fakes stand in."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import extract_pending
from friday.core.integrations import LlmSettings
from friday.ingest import llm
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app

SECRET = "The offer letter is attached; sign it by Friday 5pm."
READ = {"status": "SUCCESS", "structured_output": {"is_syllabus": False, "items": []}, "usage": {}}


class Asked:
    """What each AI was handed: the command's every word, and the service's requests."""

    def __init__(self) -> None:
        self.command: list[str] = []
        self.stdin: list[str | None] = []
        self.service: list[str] = []
        self.answer: Any = subprocess.CompletedProcess(["agy"], 0, stdout=json.dumps(READ), stderr="")

    def run(self, args: list[str], **kwargs: Any) -> Any:
        self.command.append(" ".join(args))
        self.stdin.append(kwargs.get("input"))
        return self.answer


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> Asked:
    """agy on this computer, and Gemini's service, both only written down."""
    kept, real = Asked(), llm.GeminiCliClient

    class Service:
        def __init__(self, *_: Any, **__: Any) -> None:
            self.messages = self

        def create(self, **request: Any) -> Any:
            kept.service.append(str(request))
            return llm.answered(json.dumps(READ["structured_output"]), {})

    monkeypatch.setattr(llm, "gemini_path", lambda: Path("/opt/homebrew/bin/agy"))
    monkeypatch.setattr(llm, "GeminiCliClient", lambda path: real(path, run=kept.run))
    monkeypatch.setattr(llm, "OpenAIClient", Service)
    return kept


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    app.do("settings_set", key="llm", value={"provider": "gemini"})
    return app


def waiting(app: App, kind: str, text: str = SECRET) -> int:
    """One message (or document, or mention) come in from a source of this kind, waiting to be read; the source's id."""
    name = f"{kind} {len(app.table('sources')) + 1}"
    app.conn.execute("INSERT INTO sources (user_id, kind, name) VALUES (1, ?, ?)", [kind, name])
    (source,) = app.conn.execute("SELECT max(id) FROM sources").fetchone()
    app.conn.execute(
        "INSERT INTO raw_inputs (source_id, external_id, content_hash, received_utc, content) "
        "VALUES (?, 'a', 'a', ?, ?)",
        [source, "2026-10-19T13:00Z", text],
    )
    app.conn.commit()
    return int(source)


def read(app: App) -> None:
    extract_pending(app.conn, load_settings(app.conn), app.now_utc, 1, None)


def state(app: App, source: int) -> tuple[str, str | None]:
    """Whether what came from it was read, and what the source says."""
    (row,) = [r for r in app.table("raw_inputs") if r["source_id"] == source]
    return row["status"], next(s["last_error"] for s in app.table("sources") if s["id"] == source)


def the_key(monkeypatch: pytest.MonkeyPatch, app: App, model: str = "gemini-3-pro") -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    if model:
        app.do("settings_set", key="llm", value={"model": model, "small_model": model})


@pytest.mark.parametrize("kind", ["gmail", "mail"])
def test_a_mail_waits_and_its_mailbox_says_why_and_what_to_choose(app: App, asked: Asked, kind: str) -> None:
    box = waiting(app, kind)
    for _ in range(2):  # and goes on saying so
        read(app)
        status, said = state(app, box)
        assert status == "new" and asked.command == [] and asked.service == []
        assert said is not None and "agy" in said and "other programs on this computer" in said
        assert "through “An API key”, or choose another AI, in Settings → Integrations → AI" in said
        assert said.endswith("your mail waits unread")


def test_a_document_and_slack_beside_it_are_read_with_agy_as_before(app: App, asked: Asked) -> None:
    box, upload, slack = (
        waiting(app, "gmail"), waiting(app, "upload", "Essay due Friday"), waiting(app, "slack", "Lab moved")
    )  # fmt: skip
    read(app)
    assert [state(app, s)[0] for s in (box, upload, slack)] == ["new", "extracted", "extracted"]
    assert len(asked.command) == 2 and not any(SECRET in said for said in asked.command)
    assert state(app, upload)[1] is None and state(app, slack)[1] is None


def test_with_the_key_behind_it_mail_is_read_with_the_key(
    app: App, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    box, upload = waiting(app, "gmail"), waiting(app, "upload", "Essay due Friday")
    read(app)
    the_key(monkeypatch, app)
    waiting(app, "upload", "Reading due Monday")
    read(app)
    assert state(app, box) == ("extracted", None) and state(app, upload)[0] == "extracted"
    assert len(asked.service) == 1 and SECRET in asked.service[0]
    assert len(asked.command) == 2 and not any(SECRET in said for said in asked.command)  # the documents: agy's


def test_a_key_thats_refused_holds_up_the_mail_alone(app: App, asked: Asked, monkeypatch: pytest.MonkeyPatch) -> None:
    box, upload = waiting(app, "gmail"), waiting(app, "upload", "Essay due Friday")  # the mail came first
    the_key(monkeypatch, app)

    def refused(*_: Any, **__: Any) -> Any:
        raise llm.AIError(401, "bad key")

    monkeypatch.setattr(llm.OpenAIClient, "create", refused)
    read(app)
    assert state(app, upload) == ("extracted", None) and SECRET not in " ".join(asked.command)
    assert state(app, box)[0] == "new" and "refused the key" in (state(app, box)[1] or "")


def test_a_key_with_no_model_chosen_cant_read_it_yet(app: App, asked: Asked, monkeypatch: pytest.MonkeyPatch) -> None:
    box = waiting(app, "gmail")
    the_key(monkeypatch, app, model="")
    read(app)
    assert state(app, box)[0] == "new" and asked.command == [] and "“An API key”" in (state(app, box)[1] or "")


@pytest.mark.parametrize("value", [{"via": "key"}, {"provider": "claude"}])
def test_what_it_says_to_choose_reads_the_mail(
    app: App, asked: Asked, monkeypatch: pytest.MonkeyPatch, value: dict[str, str]
) -> None:
    box = waiting(app, "mail")
    read(app)
    the_key(monkeypatch, app)
    monkeypatch.setattr(llm, "cli_path", lambda: Path("/bin/claude"))
    monkeypatch.setattr(llm, "CliClient", lambda path: llm.OpenAIClient())  # any AI that isn't agy
    app.do("settings_set", key="llm", value=value)
    assert state(app, box)[1] is None  # nothing is said against the new one
    read(app)
    assert state(app, box) == ("extracted", None) and asked.command == []


def test_agy_not_answering_isnt_said_to_be_why_mail_waits(app: App, asked: Asked) -> None:
    box, upload = waiting(app, "gmail"), waiting(app, "upload", "Essay due Friday")
    asked.answer = subprocess.CompletedProcess(["agy"], 1, stdout="", stderr="not signed in")
    for _ in range(2):  # it fails, then it's waited for
        read(app)
        assert "other programs on this computer" in (state(app, box)[1] or "")
        assert "not signed in" in (state(app, upload)[1] or "")
    assert len(asked.command) == 1 and SECRET not in asked.command[0]


def test_a_mailbox_that_cant_be_reached_keeps_its_own_reason(app: App, asked: Asked) -> None:
    box = waiting(app, "gmail")
    app.conn.execute("UPDATE sources SET failures = 3, last_error = 'Sign in again' WHERE id = ?", [box])
    read(app)
    assert state(app, box) == ("new", "Sign in again")


def test_the_older_gemini_command_is_handed_mail_on_its_stdin_as_before(
    app: App, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(llm, "gemini_path", lambda: Path("/usr/local/bin/gemini"))
    asked.answer = subprocess.CompletedProcess(
        ["gemini"], 0, stdout=json.dumps({"response": json.dumps(READ["structured_output"])}), stderr=""
    )
    box = waiting(app, "gmail")
    read(app)
    assert state(app, box) == ("extracted", None)
    assert SECRET not in asked.command[0] and SECRET in (asked.stdin[0] or "")


def test_the_ais_card_and_its_check_say_so_too(app: App, asked: Asked, monkeypatch: pytest.MonkeyPatch) -> None:
    said = app.do("inbox")["llm"]
    assert said["ready"] and said["why"] is None  # it still reads documents and answers what you ask
    assert "agy" in said["mail"] and said["mail"].endswith("in Settings → Integrations → AI")
    assert app.do("ai_check")[0]["job"] == "Reads documents"
    the_key(monkeypatch, app)  # the key reads the mail
    assert app.do("inbox")["llm"]["mail"] is None
    assert app.do("ai_check")[0]["job"] == "Reads documents"  # what's checked is agy
    app.do("settings_set", key="llm", value={"via": "key"})
    assert app.do("ai_check")[0]["job"] == "Reads mail and documents"


@pytest.mark.parametrize("settings", [LlmSettings(), LlmSettings(provider="openai"), LlmSettings(provider="grok")])
def test_the_others_read_mail_as_before(settings: LlmSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "cli_path", lambda: Path("/bin/claude"))
    monkeypatch.setattr(llm, "codex_path", lambda: Path("/bin/codex"))
    assert llm.no_mail(settings) is None and llm.describe(settings)["mail"] is None


def test_agy_isnt_offered_for_mail_that_waits_for_an_ai(
    app: App, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no command and no key, a mailbox said to add a key "or install Google's agy command"."""
    monkeypatch.setattr(llm, "gemini_path", lambda: None)
    box, upload = waiting(app, "gmail"), waiting(app, "upload", "Essay due Friday")
    read(app)
    said = state(app, box)[1] or ""
    assert "No Gemini API key: add one" in said and "agy" not in said
    assert "agy" in (state(app, upload)[1] or "")
