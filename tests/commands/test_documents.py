"""Uploaded syllabi: what each one became (read, waiting in the inbox, failed and why), reading a failed one again,
and a PDF read for the claude command, which takes text, by pdftotext."""

import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.ingest.llm import CliClient, pdf_text
from tests.commands.helpers import App, new_app, with_claude

PDF = Path(__file__).parents[1] / "fixtures" / "syllabus-line.pdf"


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> App:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")  # with no AI at all, a document says it waits for one (23 Dec)
    return with_claude(new_app(tmp_path))


def test_each_upload_says_what_it_became(app: App) -> None:
    app.do("document_add", name="CS syllabus.txt", content="PS1 due Friday 5pm. PS2 due next Friday 5pm.")
    app.do("document_add", name="Chem.pdf", media_type="application/pdf", content="JVBERi0=")
    (chem, cs) = app.do("documents")
    assert (chem["name"], chem["kind"], chem["status"]) == ("Chem.pdf", "pdf", "reading")
    assert (cs["name"], cs["kind"], cs["status"]) == ("CS syllabus.txt", "text", "reading")
    raw = {r["title"]: r["id"] for r in app.table("raw_inputs")}
    app.conn.execute("UPDATE raw_inputs SET status = 'failed', error = 'no key' WHERE id = ?", [raw["Chem.pdf"]])
    failed = app.do("documents")[0]
    assert (failed["status"], failed["error"]) == ("failed", "no key")
    out = app.do("document_retry", id=failed["id"])
    assert out["message"].startswith("Reading Chem.pdf again")
    assert app.do("documents")[0]["status"] == "reading"
    with pytest.raises(FieldError, match="isn't one that failed"):
        app.do("document_retry", id=failed["id"])


def test_what_a_read_syllabus_found_is_counted(app: App) -> None:
    app.do("document_add", name="CS syllabus.txt", content="PS1 due Friday 5pm.")
    raw = app.table("raw_inputs")[-1]["id"]
    app.conn.execute("UPDATE raw_inputs SET status = 'extracted' WHERE id = ?", [raw])
    for status in ("pending", "accepted", "rejected"):
        app.conn.execute(
            "INSERT INTO suggestions (user_id, raw_input_id, command, input, status, created_utc) "
            "VALUES (1, ?, 'add', '{}', ?, '2026-10-19T13:00Z')",
            [raw, status],
        )
    (doc,) = app.do("documents")
    assert (doc["status"], doc["found"], doc["waiting"], doc["accepted"]) == ("read", 3, 1, 1)


def test_the_same_file_again_says_what_became_of_it(app: App) -> None:
    # 29 Oct: a syllabus uploaded twice was a server error (the second copy broke a unique key)
    app.do("document_add", name="Psych.txt", content="WA8 due Friday.")
    assert app.do("document_add", name="Psych.txt", content="WA8 due Friday.")["message"] == (
        "You uploaded Psych.txt already: it's still being read"
    )
    raw = app.table("raw_inputs")[-1]["id"]
    app.conn.execute("UPDATE raw_inputs SET status = 'extracted' WHERE id = ?", [raw])
    item = app.do("add", title="Psych WA8", preset="Assignment")["item"]["id"]
    for status, same in (("pending", None), ("superseded", item), ("superseded", None)):
        app.conn.execute(
            "INSERT INTO suggestions (user_id, raw_input_id, command, input, status, duplicate_of, created_utc) "
            "VALUES (1, ?, 'add', '{}', ?, ?, '2026-10-19T13:00Z')",
            [raw, status, same],
        )
    # the last set aside for the same thing waiting from a calendar (30 Oct: all five of a syllabus's were)
    twin = app.table("suggestions")[-1]["id"]
    app.conn.execute("INSERT INTO kv (user_id, key, value) VALUES (1, 'set_aside_twins', ?)", [f'{{"{twin}": 1}}'])
    out = app.do("document_add", name="Psych (1).txt", content="WA8 due Friday.")
    said = "it found 3: 1 waiting in your Inbox, 1 you have already, 1 in your Inbox from elsewhere"
    assert out["message"] == f"You uploaded Psych (1).txt already: {said}"
    (doc,) = app.do("documents")
    assert (doc["found"], doc["waiting"], doc["aside"], doc["elsewhere"]) == (3, 1, 1, 1)
    assert len(app.table("raw_inputs")) == 1


def test_a_file_that_failed_uploaded_again_is_read_again(app: App) -> None:
    app.do("document_add", name="Chem.pdf", media_type="application/pdf", content="JVBERi0=")
    raw = app.table("raw_inputs")[-1]["id"]
    app.conn.execute("UPDATE raw_inputs SET status = 'failed', error = 'no key' WHERE id = ?", [raw])
    out = app.do("document_add", name="Chem.pdf", media_type="application/pdf", content="JVBERi0=")
    assert out["message"].startswith("Reading Chem.pdf again")
    assert app.do("documents")[0]["status"] == "reading"


NO_PDFTOTEXT = shutil.which("pdftotext") is None and not Path("/opt/homebrew/bin/pdftotext").exists()


@pytest.mark.skipif(
    shutil.which("pdftotext") is None and not Path("/opt/homebrew/bin/pdftotext").exists(), reason="no pdftotext"
)
def test_a_pdf_goes_to_the_claude_command_as_its_text() -> None:
    assert pdf_text(PDF.read_bytes()) == "CHEM 2090 Problem Set 3 due October 30"
    seen = {}

    def run(args, **kwargs):  # the claude command, as a fake: what it was handed
        seen["prompt"] = kwargs["input"]  # the prompt goes in on stdin

        class Out:
            returncode, stdout, stderr = 0, '{"result": "{}", "usage": {}}', ""

        return Out()

    document = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                               "data": base64.b64encode(PDF.read_bytes()).decode()}}  # fmt: skip
    message = {"role": "user", "content": [document, {"type": "text", "text": "Find the due dates."}]}
    CliClient(Path("/bin/claude"), run=run).create(model="m", system="s", messages=[message])
    assert "CHEM 2090 Problem Set 3 due October 30" in seen["prompt"] and "Find the due dates." in seen["prompt"]


def test_an_image_goes_to_the_command_as_a_file_it_reads() -> None:
    """29 Oct ("friday should use the cli whenever it can to not use the API"): no key for a photo either."""
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}
    handed: dict = {}

    def run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        handed.update(args=args, files=[p.name for p in Path(str(kwargs["cwd"])).iterdir()])
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"result": "a photo"}), stderr="")

    reply = CliClient(Path("/bin/claude"), run=run).create(
        model="m", system="s", messages=[{"role": "user", "content": [image]}]
    )
    assert reply.content[0].text == "a photo" and handed["files"] == ["image-1.png"] and "Read" in handed["args"]


SYLLABUS_PAGE = """<!DOCTYPE html><html><head><title>CS 2112</title><style>p{color:red}</style>
<script>var tracking = 1;</script></head><body><nav>Home | Grades</nav>
<h1>CS 2112 Fall 2026</h1><p>Lectures Tue &amp; Thu 10:10&ndash;11:25am.</p>
<table><tr><th>Week</th><th>Due</th></tr><tr><td>3</td><td>PS 3 due Oct 30</td></tr></table>
<ul><li>Prelim 1: Oct 8, 7:30pm</li></ul></body></html>"""


def test_a_saved_web_page_is_read_as_its_text(app: App) -> None:
    from friday.core.html_text import html_text

    assert html_text(SYLLABUS_PAGE).splitlines() == [
        "CS 2112 Fall 2026",
        "Lectures Tue & Thu 10:10–11:25am.",
        "Week | Due",
        "3 | PS 3 due Oct 30",
        "- Prelim 1: Oct 8, 7:30pm",
    ]
    app.do("document_add", name="CS 2112 Syllabus.html", media_type="text/html", content=SYLLABUS_PAGE)
    raw = app.table("raw_inputs")[-1]
    assert raw["media_type"] == "text/plain"
    assert "PS 3 due Oct 30" in raw["content"] and "tracking" not in raw["content"]
    with pytest.raises(FieldError, match="no text"):
        app.do("document_add", name="empty.html", content="<html><script>x</script></html>")


def test_a_file_read_with_nothing_in_it_to_plan_says_so_when_uploaded_again(app: App) -> None:
    app.do("document_add", name="Notes.txt", content="Nothing to do here.")
    app.conn.execute("UPDATE raw_inputs SET status = 'extracted'")
    out = app.do("document_add", name="Notes.txt", content="Nothing to do here.")
    assert out["message"] == "You uploaded Notes.txt already: it was read, and had nothing to plan in it"


def test_a_file_too_big_to_read_is_refused(app: App) -> None:
    with pytest.raises(FieldError, match="too big"):
        app.do("document_add", name="huge.txt", content="x" * 14_000_001)


def test_retrying_a_document_that_isnt_one_is_refused(app: App) -> None:
    with pytest.raises(FieldError, match="no uploaded document 42"):
        app.do("document_retry", id=42)


def refused(app: App) -> None:
    """Read with a key the AI refuses, as the sync job keeps it: it waits, and its source says why."""
    app.conn.execute("UPDATE sources SET last_error = 'The AI refused the key (401). Check or replace it in Settings'")


@pytest.mark.parametrize("change", ["key", "setting"])
def test_with_a_new_key_a_document_isnt_said_to_wait_for_the_old_one(app: App, change: str) -> None:
    """24 Dec, the audit: right after a refused key was replaced, a document, and the next one uploaded, still said the
    AI had refused it, for up to a minute: long enough to replace a good key again."""
    app.do("document_add", name="Math.txt", content="PS1 due Friday 5pm.")
    refused(app)
    assert "refused the key" in app.do("documents")[0]["error"]
    app.do("source_add", name="Broken", url="https://example.com/feed.ics")
    app.conn.execute("UPDATE sources SET last_error = 'No such page', failures = 2 WHERE name = 'Broken'")
    app.do("source_add", name="Sorted by rules", url="https://example.com/b.ics")
    app.conn.execute("UPDATE sources SET last_error = 'its own reason' WHERE name = 'Sorted by rules'")
    if change == "key":
        app.do("ai_key_set", provider="claude", key="sk-ant-new")
    else:
        app.do("settings_set", key="llm", value={"daily_calls": 60})
    (doc,) = app.do("documents")
    assert (doc["status"], doc["error"]) == ("reading", None)
    assert app.do("document_add", name="Chem.txt", content="Lab due Friday.")["message"].startswith("Reading Chem.txt;")
    kept = {s["name"]: s["last_error"] for s in app.table("sources")}
    assert (kept["Broken"], kept["Sorted by rules"]) == ("No such page", "its own reason")


def test_the_inbox_leaves_a_scan_where_it_is(app: App) -> None:
    """24 Dec, the audit: a 10 MB scan with 40 dates waiting was read from the database once a date at every look at
    the Inbox, over a second, and thrown away. A document's text, and a calendar's event, are still shown."""
    app.do("document_add", name="Scan.pdf", media_type="application/pdf", content="JVBERi0=" * 1000)
    app.do("document_add", name="Chem.txt", content="Lab 4 due Friday.")
    for raw in app.table("raw_inputs"):
        app.conn.execute(
            "INSERT INTO suggestions (user_id, raw_input_id, command, input, created_utc) "
            "VALUES (1, ?, 'add', ?, '2026-10-19T13:00Z')",
            [raw["id"], json.dumps({"title": raw["title"], "due": "2026-10-23T17:00"})],
        )
    asked: list[str] = []
    app.conn.set_trace_callback(asked.append)
    found = {s["origin"]: s["source_text"] for s in app.do("inbox")["suggestions"]}
    app.conn.set_trace_callback(None)
    assert found == {"Scan.pdf": None, "Chem.txt": "Lab 4 due Friday."}
    (query,) = [q for q in asked if "r.media_type" in q and "s.status = 'pending'" in q]
    got = [r["content"] for r in app.conn.execute(query)]
    assert sorted(len(c or "") for c in got) == [0, len("Lab 4 due Friday.")]
