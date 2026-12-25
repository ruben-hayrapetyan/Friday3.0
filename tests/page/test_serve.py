"""A page's Friday answers what the server does, word for word (change 1): the web app asks it in the server's place and
can't tell. Black box: the same questions to a real server and to a page's, each with a week of its own, the same."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friday.commands.all import REGISTRY
from friday.commands.backups import CHOSEN, NOT_ONE
from friday.page.serve import Page
from friday.server.app import create_app, has_required, query_by_get
from tests.commands.helpers import App, new_app


class Both:
    """One question to each, and that they agree."""

    def __init__(self, server: TestClient, page: Page) -> None:
        self.server, self.page = server, page

    def ask(self, method: str, url: str, body: Any = None, raw: str | None = None, **headers: str) -> tuple[int, Any]:
        text = raw if raw is not None else None if body is None else json.dumps(body)
        named = {k.replace("_", "-"): v for k, v in headers.items()}
        theirs = self.server.request(method, url, content=text, headers={"content-type": "application/json"} | named)
        status, mine = self.page.answer(method, url, text, named)
        mine = mine.replace(*(str(s.db_path.parent) for s in (self.page.services, self.server.app.state.services)))
        # how long its plan took is each one's own (25 Dec: 0.5 s here and 0.6 there, on a busy machine)
        said, other = (re.sub(r", \d+\.\d s, ", ", a moment, ", one) for one in (mine, theirs.text))
        assert (status, json.loads(said)) == (theirs.status_code, json.loads(other)), f"{method} {url} {text}"
        return status, json.loads(mine)


@pytest.fixture
def told() -> list[tuple[str, Any]]:
    return []


@pytest.fixture
def both(tmp_path: Path, told: list) -> Iterator[Both]:
    mine: list[App] = []
    for name in ("server", "page"):
        (tmp_path / name).mkdir()
        mine.append(new_app(tmp_path / name, horizon_days=3))
    served = create_app(tmp_path / "server" / "friday.db", clock=lambda: mine[0].now_utc, background=False,
                        plugin_dir=tmp_path)  # fmt: skip
    page = Page(tmp_path / "page" / "friday.db", lambda *event: told.append(event), clock=lambda: mine[1].now_utc)
    with TestClient(served) as server:
        yield Both(server, page)


def test_a_week_is_kept_the_same(both: Both) -> None:
    both.ask("POST", "/api/c/add", {"text": "essay due tue 17:00 ~2h"})
    both.ask("POST", "/api/c/add", {"text": "math homework due wed 23:59 ~3h"})
    status, said = both.ask("POST", "/api/c/add?preview=true", {"text": "report due tue 12:00 ~1h"})
    assert status == 200 and said["preview"]
    assert both.ask("POST", "/api/c/replan")[1]["result"]["status"] == "current"
    blocks = both.ask("GET", "/api/q/plan")[1]["blocks"]
    assert {b["title"] for b in blocks} == {"essay", "math homework"}
    first = both.ask("GET", "/api/q/items")[1][0]
    done = both.ask("POST", "/api/c/done", {"id": first["id"]})[1]
    both.ask("POST", "/api/c/undo", {"command_id": done["command_id"]})
    both.ask("GET", f"/api/q/item?id={first['id']}")


def test_every_question_with_nothing_to_say_is_answered_the_same(both: Both) -> None:
    both.ask("POST", "/api/c/add", {"text": "essay due tue 17:00 ~2h"})
    both.ask("POST", "/api/c/replan")
    asked = 0
    for name, spec in REGISTRY.items():
        if not spec.mutates and not has_required(spec.input_type):
            by_get = query_by_get(spec)
            both.ask("GET" if by_get else "POST", f"/api/q/{name}", None if by_get else {})
            asked += 1
    assert asked > 40


def test_what_its_asked_with_is_read_the_same(both: Both) -> None:
    """In the address: words, numbers, one of several, some given twice; what isn't right, said about the same field."""
    for url in ("/api/q/calendar?start=2026-10-19&days=7", "/api/q/calendar?days=many", "/api/q/calendar?days=1&days=3",
                "/api/q/log_list?limit=2", "/api/q/log_list?limit=0", "/api/q/item", "/api/q/item?id=99999",
                "/api/q/items?nothing=here", "/api/q/item?id=99999999999999999999999"):  # fmt: skip
        both.ask("GET", url)


def test_what_goes_wrong_is_said_the_same(both: Both) -> None:
    both.ask("POST", "/api/c/add", {"title": "essay", "firmness": "hard"})  # refused by the command
    both.ask("POST", "/api/c/edit", {"title": "no id"})  # by its input
    both.ask("POST", "/api/c/edit", {"id": "one", "title": 3})
    both.ask("POST", "/api/c/edit")  # nothing said
    both.ask("POST", "/api/c/edit", raw="{not json")
    both.ask("POST", "/api/c/settings_set", {"key": "planner", "value": {"debounce_s": "soon"}})
    both.ask("POST", "/api/c/add?preview=maybe", {"text": "essay"})
    both.ask("POST", "/api/c/no_such_command", {})
    both.ask("GET", "/api/q/no_such_query")
    both.ask("GET", "/api/c/add")  # a change isn't asked for by reading


def test_the_same_change_sent_twice_is_made_once(both: Both) -> None:
    first = both.ask("POST", "/api/c/add", {"text": "essay ~2h"}, idempotency_key="k1")[1]
    again = both.ask("POST", "/api/c/add", {"text": "essay ~2h"}, idempotency_key="k1")[1]
    assert again["repeated"] and again["command_id"] == first["command_id"]
    assert len(both.ask("GET", "/api/q/items")[1]) == 1


def test_something_failing_inside_is_said_and_kept_to_look_at(both: Both, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("no such week")

    monkeypatch.setattr("friday.server.app.run", broken)
    status, said = both.page.answer("GET", "/api/q/items", None, {})
    assert status == 500 and "Something went wrong inside Friday (RuntimeError)" in json.loads(said)["message"]
    monkeypatch.undo()
    assert "items failed inside Friday (RuntimeError)" in both.page.answer("GET", "/api/q/problems", None, {})[1]


def test_the_page_is_told_what_changed(both: Both, told: list) -> None:
    both.page.answer("GET", "/api/q/items", None, {})
    assert told == []
    both.page.answer("POST", "/api/c/add", '{"text": "essay ~2h"}', {})
    assert ("items.changed", {"command": "add"}) in told


def test_your_week_moves_as_a_file_from_a_page_to_a_server_and_back(both: Both) -> None:
    """A backup saved from the one is gone back to in the other: how a week begun in a page comes to the Mac app."""

    def titles(q: str) -> set[str]:
        return {i["title"] for i in json.loads(q)}

    items = "/api/q/items"
    both.page.answer("POST", "/api/c/add", '{"text": "essay due tue 17:00 ~2h"}', {})
    saved = Path(both.page.to_save())
    assert both.server.post("/api/backup", content=saved.read_bytes()).json() == {"file": CHOSEN}
    assert both.server.post("/api/c/backup_restore", json={"file": CHOSEN}).status_code == 200
    assert "essay" in titles(both.server.get(items).text)

    both.server.post("/api/c/add", json={"text": "lab report due wed 17:00 ~1h"})
    back = Path(both.page.chosen())
    back.write_bytes(both.server.get("/api/backup").content)
    look = both.page.answer("GET", f"/api/q/backup_look?file={back.name}", None, {})
    assert look[0] == 200, look
    status, _ = both.page.answer("POST", "/api/c/backup_restore", json.dumps({"file": back.name}), {})
    assert status == 200 and {"essay", "lab report"} <= titles(both.page.answer("GET", items, None, {})[1])


def test_a_file_that_isnt_a_backup_changes_nothing_in_a_page(both: Both) -> None:
    both.page.answer("POST", "/api/c/add", '{"text": "essay due tue 17:00 ~2h"}', {})
    was = both.page.answer("GET", "/api/q/items", None, {})
    chosen = Path(both.page.chosen())
    chosen.write_bytes(b"a photo of a cat")
    status, said = both.page.answer("POST", "/api/c/backup_restore", json.dumps({"file": chosen.name}), {})
    assert (status, json.loads(said)["message"]) == (422, f"file: {NOT_ONE}")
    assert both.page.answer("GET", "/api/q/items", None, {}) == was
