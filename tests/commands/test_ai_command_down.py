"""The AI's command (claude, codex, agy, gemini) not answering: its limit reached, signed out, too slow, or gone (23
Dec, the audit: each message and syllabus was marked failed for good, one after another, though the line said Friday
tries again by itself). They wait, the source says why, and they're read once it answers; a document that breaks the
command every time, while others are read, is given up and holds nothing up. No command is run: fakes stand in."""

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import sync
from friday.core.plain import kept
from friday.ingest import llm
from tests.commands.helpers import App, new_app
from tests.ingest.fakes import FakeClient

NOTHING = {"is_syllabus": False, "items": []}
LIMIT = "Claude usage limit reached. Your limit will reset at 3pm."


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


class Command:
    """The claude command, answering through `run`: every prompt it was handed kept, and what it says to each."""

    def __init__(self, says: Callable[[str], subprocess.CompletedProcess | Exception]) -> None:
        self.says, self.asked = says, []
        self.client = llm.CliClient(Path("/bin/claude"), run=self.run)

    def run(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        self.asked.append(kwargs["input"])
        out = self.says(kwargs["input"])
        if isinstance(out, Exception):
            raise out
        return out


def done(answer: dict[str, Any], code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["claude"], code, stdout=json.dumps(answer), stderr="")


READ = done({"structured_output": NOTHING, "usage": {}})
LIMITED = subprocess.CompletedProcess(["claude"], 1, stdout="", stderr=LIMIT)


def upload(app: App, *names: str) -> None:
    for name in names:
        app.do("document_add", name=name, content=f"{name} is due Friday at 5pm.")


def statuses(app: App) -> dict[str, str]:
    return {r["title"]: r["status"] for r in app.table("raw_inputs")}


def uploads(app: App) -> dict[str, Any]:
    (source,) = [s for s in app.table("sources") if s["kind"] == "upload"]
    return source


DOWN = {
    "limit": LIMITED,
    "signed out": subprocess.CompletedProcess(["claude"], 1, stdout="", stderr="Not logged in"),
    "said it failed": done({"is_error": True, "result": LIMIT}),
    "too slow": subprocess.TimeoutExpired(["claude"], 180),
    "gone": FileNotFoundError("claude"),
}


class TestItWaits:
    @pytest.mark.parametrize("why", DOWN)
    def test_everything_waits_and_is_read_once_it_answers(self, app: App, why: str) -> None:
        upload(app, "One", "Two", "Three")
        down = Command(lambda prompt: DOWN[why])
        sync(app.conn, app.now_utc, client=down.client)
        assert set(statuses(app).values()) == {"new"} and len(down.asked) == 1  # not one after another
        assert uploads(app)["last_error"]
        for later in range(1, 300):  # hours of it, a pass a minute
            sync(app.conn, app.now_utc + later, client=down.client)
        assert set(statuses(app).values()) == {"new"}
        well = Command(lambda prompt: READ)
        sync(app.conn, app.now_utc + 24 * 60, client=well.client)
        assert set(statuses(app).values()) == {"extracted"} and len(well.asked) == 3
        assert uploads(app)["last_error"] is None  # an old reason isn't shown over what comes next

    def test_one_that_waits_alone_is_never_given_up(self, app: App) -> None:
        upload(app, "One")
        down = Command(lambda prompt: LIMITED)
        for hour in range(48):
            sync(app.conn, app.now_utc + hour * 60, client=down.client)
        assert statuses(app) == {"One": "new"}

    def test_it_isnt_asked_again_every_minute(self, app: App) -> None:
        """A command that hangs is given three minutes: asked each minute, it kept Friday's other jobs waiting."""
        upload(app, "One")
        down = Command(lambda prompt: DOWN["too slow"])
        for minute in range(60):
            sync(app.conn, app.now_utc + minute, client=down.client)
        assert 2 <= len(down.asked) <= 6

    def test_sync_now_asks_it_at_once(self, app: App) -> None:
        upload(app, "One")
        sync(app.conn, app.now_utc, client=Command(lambda prompt: LIMITED).client)
        app.do("sync_now")
        sync(app.conn, app.now_utc + 1, client=Command(lambda prompt: READ).client)
        assert statuses(app) == {"One": "extracted"}

    def test_every_command_says_so_the_same_way(self) -> None:
        ask = {"model": "m", "system": "s", "messages": [{"role": "user", "content": "Ping"}]}
        for make in (llm.CliClient, llm.CodexClient, llm.GeminiCliClient):
            for name in ("agy", "gemini"):
                for out in (LIMITED, DOWN["too slow"], DOWN["gone"]):
                    with pytest.raises(llm.CommandFailed) as failed:
                        make(Path(f"/bin/{name}"), run=Command(lambda prompt, o=out: o).run).messages.create(**ask)
                    assert str(failed.value).strip()

    def test_a_key_behind_the_command_still_answers(self, app: App) -> None:
        upload(app, "One")
        routed = llm.Routed(Command(lambda prompt: DOWN["too slow"]).client, FakeClient(NOTHING))
        sync(app.conn, app.now_utc, client=routed)
        assert statuses(app) == {"One": "extracted"}


class TestADocumentThatBreaksIt:
    """One document the command can't take, every time, while it reads the rest."""

    def broken(self, prompt: str) -> subprocess.CompletedProcess:
        return done({"is_error": True, "result": "Prompt is too long"}) if "Huge" in prompt else READ

    def test_the_rest_are_read_and_it_is_given_up_with_why(self, app: App) -> None:
        upload(app, "Huge", "Two")
        command = Command(self.broken)
        for hour in range(12):
            if hour < 5:  # mail and files go on coming in
                upload(app, f"More {hour}")
            sync(app.conn, app.now_utc + hour * 60, client=command.client)
        got = statuses(app)
        assert got.pop("Huge") == "failed" and set(got.values()) == {"extracted"}
        assert sum("Huge" in prompt for prompt in command.asked) <= 5
        (huge,) = [d for d in app.do("documents") if d["name"] == "Huge"]
        assert "Prompt is too long" in huge["error"] and "tries again" not in huge["error"]

    def test_read_again_starts_it_afresh(self, app: App) -> None:
        upload(app, "Huge", "Two")
        for hour in range(12):
            upload(app, f"More {hour}")
            sync(app.conn, app.now_utc + hour * 60, client=Command(self.broken).client)
        (huge,) = [d for d in app.do("documents") if d["name"] == "Huge"]
        app.do("document_retry", id=huge["id"])
        sync(app.conn, app.now_utc + 24 * 60, client=Command(lambda prompt: READ).client)
        assert statuses(app)["Huge"] == "extracted"


class TestAFailureOfTheDocumentsOwn:
    def test_a_scan_a_command_cant_be_handed_fails_and_the_next_is_read(self, app: App) -> None:
        app.do("document_add", name="Scan.pdf", media_type="application/pdf", content="JVBERi0=")
        upload(app, "Two")

        def run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
            Path(args[args.index("-o") + 1]).write_text(json.dumps(NOTHING))
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

        sync(app.conn, app.now_utc, client=llm.CodexClient(Path("/bin/codex"), run=run))
        assert statuses(app) == {"Scan.pdf": "failed", "Two": "extracted"}

    def test_a_failed_one_never_says_friday_tries_again(self, app: App) -> None:
        """Nothing tries a failed one again: "Read again" does."""

        class Odd:
            def __init__(self) -> None:
                self.messages = self

            def create(self, **request: Any) -> Any:
                raise ValueError("the answer wasn't JSON")

        upload(app, "One")
        sync(app.conn, app.now_utc, client=Odd())
        (doc,) = app.do("documents")
        assert doc["status"] == "failed" and "wasn't JSON" in doc["error"]
        assert "tries again" not in doc["error"] and "Diagnose" in doc["error"]
        assert "tries again by itself" in kept(ValueError("x"), "The AI")  # a source is read again by itself


class TestWhatADocumentSaysWhileItWaits:
    """An upload with no AI, a refused key or the day's limit reached said "being read…" for ever."""

    def test_with_no_ai_it_says_so_and_is_read_once_there_is_one(self, app: App) -> None:
        said = app.do("document_add", name="One", content="One is due Friday.")["message"]
        assert "No AI" in said and "within a minute" not in said
        sync(app.conn, app.now_utc)
        (doc,) = app.do("documents")
        assert doc["status"] == "reading" and doc["error"].startswith("No AI")
        again = app.do("document_add", name="One", content="One is due Friday.")["message"]
        assert "it's waiting" in again and "No AI" in again
        sync(app.conn, app.now_utc + 1, client=FakeClient(NOTHING))
        (doc,) = app.do("documents")
        assert (doc["status"], doc["error"]) == ("read", None)

    def test_a_refused_key_is_said_on_the_document(self, app: App) -> None:
        class Refused:
            def __init__(self) -> None:
                self.messages = self

            def create(self, **request: Any) -> Any:
                raise llm.AIError(401, "invalid x-api-key")

        upload(app, "One")
        sync(app.conn, app.now_utc, client=Refused())
        (doc,) = app.do("documents")
        assert doc["status"] == "reading" and "refused the key" in doc["error"]
        sync(app.conn, app.now_utc + 1, client=FakeClient(NOTHING))
        upload(app, "Two")
        two = next(d for d in app.do("documents") if d["name"] == "Two")
        assert two["error"] is None  # the reason is gone with the trouble

    def test_the_days_limit_is_said(self, app: App) -> None:
        app.do("settings_set", key="llm", value={"daily_calls": 5})
        upload(app, *[f"File {n}" for n in range(6)])
        sync(app.conn, app.now_utc, client=FakeClient(NOTHING))
        waits = [d for d in app.do("documents") if d["status"] == "reading"]
        assert len(waits) == 1 and "limit" in waits[0]["error"] and "tomorrow" in waits[0]["error"]
        sync(app.conn, app.now_utc + 24 * 60, client=FakeClient(NOTHING))
        assert {d["status"] for d in app.do("documents")} == {"read"}
