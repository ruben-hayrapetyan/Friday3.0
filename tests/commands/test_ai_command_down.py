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
from friday.commands.registry import run
from friday.core.db import connect
from friday.core.plain import kept
from friday.ingest import llm
from friday.planner.store import load_settings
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
        if why == "signed out":  # in the words `plain` has for it, though it's one of Friday's own errors now
            assert uploads(app)["last_error"].startswith("Claude Code isn't signed in. Run `claude`")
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

    @pytest.mark.parametrize("hangs", [1, 2, 3])
    @pytest.mark.parametrize("asked", ["another AI", "read again"])
    def test_what_you_ask_for_while_it_hangs_is_asked_at_the_next_pass(self, app: App, hangs: int, asked: str) -> None:
        """24 Dec, the audit: another AI chosen, or "Read again" pressed, in the three minutes a hanging command takes
        to give up was forgotten when it did, and everything waited ten minutes to an hour more."""
        upload(app, "One", "Two")
        app.conn.execute("UPDATE raw_inputs SET status = 'failed' WHERE title = 'Two'")
        path = app.conn.execute("PRAGMA database_list").fetchone()[2]
        calls: list[int] = []

        def meanwhile(prompt: str) -> subprocess.CompletedProcess | Exception:
            calls.append(1)
            if len(calls) == hangs:
                other = connect(path)  # as the page's own request has it
                key, given = "document_retry", {"id": two}
                if asked == "another AI":
                    chosen = load_settings(other)["llm"].model_dump() | {"provider": "openai", "model": "gpt-x"}
                    key, given = "settings_set", {"key": "llm", "value": chosen | {"small_model": "gpt-x"}}
                run(other, key, given, now_utc=app.now_utc, actor="you", provisional=False)
                other.commit()
                other.close()
            return DOWN["too slow"]

        (two,) = [d["id"] for d in app.do("documents") if d["name"] == "Two"]
        later, down = 0, Command(meanwhile)
        while len(calls) < hangs:
            sync(app.conn, app.now_utc + later, client=down.client)
            later += 1
        sync(app.conn, app.now_utc + later, client=Command(lambda prompt: READ).client)
        assert statuses(app)["One"] == "extracted", f"it still waits after failure {hangs}"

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
