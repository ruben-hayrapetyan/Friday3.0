"""Errors said so you can act on them on the spot (8 Nov: "make all errors and warnings very user friendly so that
they can debug it on the spot"). Glass box: `plain` by an error's status and kind, `kept` keeping what the sign-in and
offline lines look for. Black box: a feed that answers 404 shows in words, without its private link; the server's
own unexpected failure comes back as a sentence, not "500 Internal Server Error"."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from friday.core.plain import kept, passing, plain, status_of, without_links
from friday.ingest.llm import APIConnectionError, APITimeoutError
from tests.commands.helpers import App, new_app


class Http(Exception):
    """An error as an HTTP library raises it, carrying a status somewhere."""

    def __init__(self, status: int, where: str = "status_code", text: str = "") -> None:
        super().__init__(text)
        if where == "resp":
            self.resp = type("Resp", (), {"status": str(status)})()
        else:
            setattr(self, where, status)


class TestGlassBox:
    @pytest.mark.parametrize("where", ["status_code", "status", "resp"])
    def test_the_status_is_found_wherever_a_library_keeps_it(self, where: str) -> None:
        assert status_of(Http(404, where)) == 404
        assert status_of(ValueError("x")) is None

    @pytest.mark.parametrize(
        ("status", "who", "words"),
        [
            (401, "Google Calendar", "refused Friday's access (401). Connect it again in Settings → Integrations"),
            (401, "The AI", "The AI refused the key (401). Check or replace it in Settings → Integrations → AI"),
            (400, "The AI", "won't take Friday's request (400). Choose another model in Settings → Integrations → AI"),
            (404, "The calendar link", "isn't there any more (404)"),
            (429, "Gmail", "asked Friday to slow down (429: too many requests). Friday waits and tries again"),
            (503, "Canvas", "had a problem on its side (503). Friday tries again by itself"),
            (418, "Canvas", "Canvas said no (418)"),
        ],
    )
    def test_each_status_is_said_with_what_to_do(self, status: int, who: str, words: str) -> None:
        assert words in plain(Http(status), who)

    def test_googles_own_way_of_saying_slow_down(self) -> None:
        # 23 Dec, the audit: Google says 403 for it, which read as a refusal, to be connected again
        busy, refused = Http(403, "resp", "Rate Limit Exceeded"), Http(403, "resp", "Insufficient Permission")
        assert "asked Friday to slow down (403" in plain(busy, "Google") and passing(busy)
        assert "refused Friday's access (403)" in plain(refused, "Google") and not passing(refused)

    def test_a_retired_model_is_said_as_that(self) -> None:
        said = plain(Http(404, text="model: claude-x not found"), "The AI")
        assert "isn't offered any more" in said and "Settings → Integrations → AI" in said

    @pytest.mark.parametrize(
        "said",
        [
            "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade",
            "Error code: 400 - {'error': {'message': 'Your credit balance is too low'}}",
        ],
    )
    def test_an_account_out_of_credit_is_said_as_that(self, said: str) -> None:
        """23 Dec, the audit: it said to choose another model, which fails the same way."""
        words = plain(Http(400, text=said), "The AI")
        assert (
            words == "Your AI account is out of credit (400). Add some on the AI company's billing page; Friday "
            "tries again by itself."
        )
        assert plain(Http(402, text=said), "The AI") == words.replace("400", "402")

    @pytest.mark.parametrize(
        ("status", "text", "words"),
        [
            (502, "<html><head><title>502 Bad Gateway</title></head>", "The AI had a problem on its side (502)."),
            (500, "HTTP 500", "The AI had a problem on its side (500)."),
            (401, "Unauthorized", "The AI refused the key (401)."),
            (429, "You exceeded your current quota", "The AI asked Friday to slow down (429: too many requests)."),
            (400, "Invalid image data", "The AI model won't take Friday's request (400)."),
        ],
    )
    def test_another_services_refusal_is_said_in_words_too(self, status: int, text: str, words: str) -> None:
        """23 Dec, the audit: an AI other than Anthropic's showed its page of HTML, "HTTP 500" or "Unauthorized"."""
        from friday.ingest.llm import AIError

        said = plain(AIError(status, text), "The AI")
        assert said.startswith(words) and "<html" not in said and "HTTP 500" not in said
        assert ("It said: You exceeded your current quota" in said) == (status == 429)  # its reason, when it gives one
        assert ("It said: Invalid image data" in said) == (status == 400)

    @pytest.mark.parametrize(
        "said", ["Rate Limit Exceeded", "rateLimitExceeded", "domain: usageLimits", "Calendar usage limits exceeded."]
    )
    def test_googles_limit_is_not_a_refusal(self, said: str) -> None:
        """23 Dec, the audit: a 403 for too many requests said to connect Google again."""
        busy = Http(403, text=said)
        words = plain(busy, "Google Calendar")
        assert "asked Friday to slow down (403: too many requests). Friday waits and tries again by itself" in words
        assert passing(busy)  # and it is tried again, as the words say

    def test_a_calendar_you_can_only_read_is_said_as_that(self) -> None:
        words = plain(Http(403, text="You need to have writer access to this calendar."), "Google Calendar")
        assert (
            words == "This calendar can only be read (403), so Friday can't write to it. Pick another calendar in "
            "Settings → Integrations."
        )
        assert "Connect it again" in plain(Http(403, text="Forbidden"), "Google Calendar")

    def test_a_command_that_isnt_signed_in_says_how_to(self) -> None:
        said = plain(RuntimeError("claude exited 1: Not logged in · Please run /login"), "The AI")
        assert (
            said == "Claude Code isn't signed in. Run `claude` in a terminal and sign in; Friday tries again by itself."
        )
        assert plain(RuntimeError("claude exited 1: Invalid API key · Please run /login"), "The AI") == said

    def test_no_answer_and_unreadable_answers(self) -> None:
        assert "didn't answer in time" in plain(TimeoutError(), "Gmail")
        assert "couldn't be reached" in plain(ConnectionRefusedError(61, "refused"), "The AI")
        assert "couldn't read" in plain(json.JSONDecodeError("Expecting value", "", 0), "The AI")

    @pytest.mark.parametrize("address", ["https://api.openai.com/v1/chat/completions", "http://localhost:11434/v1/x"])
    @pytest.mark.parametrize(
        ("error", "says"),
        [
            (lambda at: APITimeoutError(f"{at} didn't answer in time"), "The AI didn't answer in time."),
            (lambda at: APIConnectionError(f"Couldn't reach {at}: [Errno 8] nodename nor servname provided"),
             "Couldn't reach the AI."),
        ],
    )  # fmt: skip
    def test_an_ai_that_didnt_answer_is_said_without_its_address(self, address: str, error: Any, says: str) -> None:
        """24 Dec, the audit: "Https://api.openai.com/v1/chat/completions didn't answer in time", with nothing to do."""
        said = plain(error(address), "The AI", again=False)
        assert said.startswith(f"{says} Try again in a moment") and "://" not in said and "Errno" not in said
        waiting = plain(error(address), "The AI")
        assert waiting.startswith(f"{says} Friday tries again by itself")

    def test_a_server_of_yours_that_is_off_says_where_its_address_is(self) -> None:
        said = plain(APIConnectionError("Couldn't reach http://localhost:11434/v1: refused"), "The AI", again=False)
        assert said.endswith("if it lasts, check the address in Settings.")

    def test_fridays_own_words_are_kept_as_they_are(self) -> None:
        assert plain(LookupError("no longer on your Mac")) == "No longer on your Mac"

    def test_anything_else_keeps_its_reason_short_and_without_links(self) -> None:
        said = plain(ValueError("tool_choice is not supported, see https://x.example/secret?token=abc"), "The AI")
        assert "tool_choice is not supported" in said and "token=abc" not in said and "Diagnose" in said
        assert without_links("at https://feed.example/x.ics?k=1 now") == "at (link) now"
        assert without_links("webcal://feed.example/cal?token=t and url: /x.ics?token=t") == "(link) and url: (link)"

    def test_kept_leaves_what_the_sign_in_and_offline_lines_read(self) -> None:
        class RefreshError(Exception):
            pass

        assert kept(RefreshError("invalid_grant: Token has been expired"), "Gmail").startswith("RefreshError:")
        assert "nodename nor servname" in kept(OSError("[Errno 8] nodename nor servname provided"), "Gmail")
        assert kept(Http(503), "Gmail").startswith("Gmail had a problem on its side")


class TestBlackBox:
    def test_a_feed_that_is_gone_says_so_in_words_without_its_link(self, tmp_path: Path) -> None:
        from friday.commands import fetching

        app = new_app(tmp_path)
        url = "https://canvas.example.edu/feeds/calendars/user_SECRETTOKEN.ics"

        def gone(link: str) -> str:
            request = httpx.Request("GET", link)
            raise httpx.HTTPStatusError(
                "Client error '404 Not Found'", request=request, response=httpx.Response(404, request=request)
            )

        app.do("source_add", kind="ics", name="canvas", url=url)
        fetching.sync(app.conn, app.now_utc, 1, fetch=gone)
        said = next(s for s in app.table("sources") if s["name"] == "canvas")["last_error"]
        assert said.startswith("The calendar link isn't there any more (404)") and "SECRETTOKEN" not in said


@pytest.fixture
def client(tmp_path: Path) -> Iterator[tuple[App, TestClient]]:
    from friday.server.app import create_app

    app = new_app(tmp_path)
    served = create_app(tmp_path / "friday.db", clock=lambda: app.now_utc, background=False, plugin_dir=tmp_path)
    with TestClient(served, raise_server_exceptions=False) as client:
        yield app, client


def test_an_unexpected_failure_is_a_sentence_not_a_500_page(
    client: tuple[App, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole server: a query that breaks inside answers JSON in words, the toast's words."""
    from friday.commands import queries

    def broken(*_: object, **__: object) -> None:
        raise KeyError("plan_id")

    monkeypatch.setattr(queries, "current_plan", broken)
    _, http = client
    answer = http.get("/api/q/status")
    assert answer.status_code == 500
    body = answer.json()
    assert body["field"] is None and body["message"].startswith("Something went wrong inside Friday (KeyError)")
    assert "Try again" in body["message"] and "Diagnose" in body["message"]
