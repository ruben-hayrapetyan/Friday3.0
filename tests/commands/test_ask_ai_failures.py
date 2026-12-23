"""An AI that can't answer Ask Claude says why, in words (23 Dec, the audit: over its limit, not signed in, a refused
key or no internet all read "Something went wrong inside Friday (RuntimeError)", as if Friday were broken; and a long
list, its answer cut at 4000 tokens, "(JSONDecodeError)"). The real clients, with what they talk to standing in."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from friday.core.items import FieldError
from friday.core.plain import plain
from friday.ingest import llm
from tests.commands.helpers import App, new_app

LIMIT = "Claude usage limit reached. Your limit will reset at 3pm"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def command(result: subprocess.CompletedProcess | Exception) -> llm.CliClient:
    def run(args: list[str], **_: Any) -> subprocess.CompletedProcess:
        if isinstance(result, Exception):
            raise result
        return result

    return llm.CliClient(Path("/bin/claude"), run=run)


def ended(code: int = 0, out: str = "", err: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, stdout=out, stderr=err)


def service(answer: httpx.Response | Exception) -> llm.OpenAIClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    return llm.OpenAIClient("https://ai.example/v1", "key", "openai", transport=httpx.MockTransport(handler))


def chat(text: str, finish: str = "stop") -> httpx.Response:
    message = {"choices": [{"message": {"content": text}, "finish_reason": finish}]}
    return httpx.Response(200, json=message | {"usage": {"prompt_tokens": 5, "completion_tokens": 4}})


class Anthropic:
    """The SDK's client, answering `text`, stopped for `stop`."""

    def __init__(self, text: str, stop: str = "end_turn") -> None:
        self.messages, self.text, self.stop, self.asked = self, text, stop, []

    def create(self, **request: Any) -> Any:
        self.asked.append(request)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)], stop_reason=self.stop,
                               usage=SimpleNamespace(input_tokens=100, output_tokens=4000))  # fmt: skip


@pytest.mark.parametrize(
    ("client", "says"),
    [
        (lambda: command(ended(out=json.dumps({"is_error": True, "result": LIMIT}))), LIMIT),
        (lambda: command(ended(1, err="Invalid API key. Please run /login")), "sign in; then ask again"),
        (lambda: command(subprocess.TimeoutExpired("claude", 180)),
         "The claude command didn't answer within 3 minutes. Try again in a moment."),
        (lambda: service(httpx.Response(401, json={"error": {"message": "Incorrect API key provided"}})),
         "Incorrect API key provided"),
        (lambda: service(httpx.Response(402, json={"error": {"message": "Insufficient credits"}})),
         "out of credit (402). Add some on the AI company's billing page; then ask again"),
        (lambda: service(httpx.Response(429, json={"error": {"message": "Slow down"}})), "Try again in a few minutes"),
        (lambda: service(httpx.ConnectError("nodename nor servname provided")), "Couldn't reach"),
        (lambda: service(chat("", "length")), "ran out of room"),
        (lambda: service(httpx.Response(200, json={"choices": []})), "answered with nothing"),
    ],
    ids=["over its limit", "not signed in", "too slow", "a refused key", "out of credit", "too many requests",
         "offline", "out of room", "nothing"],
)  # fmt: skip
@pytest.mark.parametrize("purpose", ["anything", "rule"])
def test_a_call_that_fails_says_what_the_ai_said(
    app: App, monkeypatch: pytest.MonkeyPatch, client: Any, says: str, purpose: str
) -> None:
    monkeypatch.setattr(llm, "client", lambda *_: client())
    with pytest.raises(FieldError) as refused:
        app.do("ask_claude", text="move my 5pm to thursday", purpose=purpose)
    said = str(refused.value)
    assert says in said and refused.value.field == "text"
    # you asked, so nothing asks again by itself; and it isn't Friday that broke
    assert "by itself" not in said and "didn't expect" not in said and "Error" not in said


def test_check_the_ai_says_the_commands_words_too() -> None:
    with pytest.raises(RuntimeError) as failed:
        command(ended(out=json.dumps({"is_error": True, "result": LIMIT}))).messages.create(
            model="m", system="s", messages=[{"role": "user", "content": "Ping"}]
        )
    assert LIMIT in plain(failed.value, "The AI") and "didn't expect" not in plain(failed.value, "The AI")


CUT = '{"reply": "Forty birthdays.", "actions": [{"sentence": "Add Mira\'s Birthday", "command": "add", "inp'


@pytest.mark.parametrize(
    "client",
    [lambda: Anthropic(CUT, "max_tokens"), lambda: Anthropic("", "max_tokens"), lambda: service(chat(CUT, "length"))],
    ids=["cut mid-way", "cut before a word", "another service"],
)
def test_an_answer_too_long_for_one_go_says_to_ask_in_parts(
    app: App, monkeypatch: pytest.MonkeyPatch, client: Any
) -> None:
    monkeypatch.setattr(llm, "client", lambda *_: client())
    out = app.do("ask_claude", text="add these forty birthdays: …")
    assert "smaller parts" in out["reply"] and out["actions"] == []
    # what it cost counts toward the day's budget, answer or not
    assert next(json.loads(r["value"]) for r in app.table("kv") if r["key"] == "llm_usage")["2026-10-19"]["tokens"] > 0


def test_a_long_list_has_room_to_be_answered(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    ai = Anthropic('{"reply": "Nothing.", "actions": []}')
    monkeypatch.setattr(llm, "client", lambda *_: ai)
    assert app.do("ask_claude", text="add these forty birthdays: …")["reply"] == "Nothing."
    assert ai.asked[0]["max_tokens"] >= 16_000  # as reading a syllabus has


@pytest.mark.parametrize("client", [Anthropic, lambda said: service(chat(said))], ids=["anthropic", "another service"])
def test_an_answer_that_isnt_one_is_said_so(app: App, monkeypatch: pytest.MonkeyPatch, client: Any) -> None:
    monkeypatch.setattr(llm, "client", lambda *_: client("Sorry, what do you mean?"))
    with pytest.raises(FieldError, match="Friday couldn't read"):
        app.do("ask_claude", text="hm")
