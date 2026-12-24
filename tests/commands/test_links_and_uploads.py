"""A calendar link you replace, and a document no AI can read yet: what Friday does and says at once (23 Dec, the
audit: a new link wasn't tried for up to half an hour and its row kept the old error; a syllabus uploaded with no AI,
or with the day's reads used up, was "being read…" for ever, with no reason)."""

from pathlib import Path

import pytest

from friday.commands.fetching import sync
from friday.core.items import FieldError
from tests.commands.helpers import App, new_app, with_claude
from tests.ingest.fakes import FEED, FakeClient

NOTHING = {"is_syllabus": False, "items": []}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return with_claude(new_app(tmp_path))


@pytest.fixture
def ai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")


def broken(app: App) -> int:
    app.do("source_add", name="Canvas", url="https://example.edu/old.ics")

    def refused(url: str) -> str:
        raise ConnectionError("no such feed")

    sync(app.conn, app.now_utc, fetch=refused)
    (source,) = app.do("inbox")["sources"]
    assert source["last_error"]
    return source["id"]


def asked(app: App) -> list[str]:
    """The addresses fetched in the next minute."""
    seen: list[str] = []
    sync(app.conn, app.now_utc + 1, fetch=lambda url: seen.append(url) or FEED)
    return seen


def test_a_new_link_is_read_within_the_minute_and_the_old_error_goes_at_once(app: App) -> None:
    source = broken(app)
    app.do("source_edit", id=source, url="https://example.edu/new.ics")
    assert app.do("inbox")["sources"][0]["last_error"] is None
    assert asked(app) == ["https://example.edu/new.ics"]


def test_a_webcal_link_is_the_same_address_over_https(app: App) -> None:
    # Canvas's and Outlook's own form of the link, which nothing can fetch as it is
    source = broken(app)
    app.do("source_edit", id=source, url="  webcal://example.edu/new.ics ")
    assert asked(app) == ["https://example.edu/new.ics"]


def test_one_added_as_webcal_is_read_too(app: App) -> None:
    app.do("source_add", name="Outlook", url="WEBCAL://example.com/mine.ics")
    assert asked(app) == ["https://example.com/mine.ics"]


def test_a_new_name_alone_reads_nothing_again(app: App) -> None:
    source = broken(app)
    app.do("source_edit", id=source, name="School", url="https://example.edu/old.ics")
    assert asked(app) == [] and app.do("inbox")["sources"][0]["last_error"]


def syllabus(app: App) -> str:
    return app.do("document_add", name="CS syllabus.txt", content="PS1 due Friday 5pm.")["message"]


def test_with_no_ai_an_upload_says_it_waits_for_one_and_where_to_choose_it(app: App) -> None:
    said = syllabus(app)
    assert "within a minute" not in said and "Settings → Integrations → AI" in said
    (document,) = app.do("documents")
    assert document["status"] == "reading" and "No AI" in document["error"]
    assert "Settings → Integrations → AI" in syllabus(app)  # the same file again


def test_with_an_ai_it_is_being_read(app: App, ai: None) -> None:
    assert "within a minute" in syllabus(app)
    (document,) = app.do("documents")
    assert (document["status"], document["error"]) == ("reading", None)


def test_with_the_days_reads_used_it_says_when_they_start_again(app: App, ai: None) -> None:
    app.do("settings_set", key="llm", value={"daily_calls": 1})
    app.do("document_add", name="handout", content="Read chapter 2")
    syllabus(app)
    sync(app.conn, app.now_utc, client=FakeClient(NOTHING))
    read = {d["name"]: (d["status"], d["error"]) for d in app.do("documents")}
    assert read["handout"] == ("read", None)
    status, why = read["CS syllabus.txt"]
    assert status == "reading" and "tomorrow" in why and "llm." not in why
    assert "tomorrow" in app.do("document_add", name="another", content="Read chapter 3")["message"]
    app.now_utc += 24 * 60
    assert app.do("documents")[0]["error"] is None  # a new day


def test_a_refused_key_is_why_it_waits_until_one_works(app: App, ai: None) -> None:
    class Refused(Exception):
        status_code = 401

    class Refusing(FakeClient):
        def create(self, **request: object) -> object:
            raise Refused("invalid x-api-key")

    syllabus(app)
    sync(app.conn, app.now_utc, client=Refusing(NOTHING))
    assert "refused the key" in app.do("documents")[0]["error"]
    sync(app.conn, app.now_utc + 1, client=FakeClient(NOTHING))
    assert (app.do("documents")[0]["status"], app.do("documents")[0]["error"]) == ("read", None)
    app.do("document_add", name="another", content="Read chapter 3")
    assert app.do("documents")[0]["error"] is None  # the key works: nothing left of the old refusal


@pytest.mark.parametrize(
    ("limit", "says"),
    [({"daily_calls": 0}, "used today's AI reads"), ({"daily_tokens": 0}, "used today's AI tokens")],
)
def test_a_line_asked_past_the_days_limit_says_so_in_words(app: App, ai: None, limit: dict, says: str) -> None:
    app.do("settings_set", key="llm", value=limit)
    with pytest.raises(FieldError) as refused:
        app.do("ask_ai", text="the thing after the other thing")
    assert says in str(refused.value) and "tomorrow" in str(refused.value) and "llm." not in str(refused.value)
