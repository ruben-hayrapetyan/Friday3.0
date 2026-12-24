"""`item.done` is posted however a task was finished (23 Dec, the audit: only the `done` command posted it, so a task
ticked off with the timer's check, in the Review or in Todoist was done with nothing told; DESIGN §22.8 names no
exception)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friday.notify import webhooks
from friday.server.app import create_app
from tests.commands.helpers import App, new_app
from tests.integrations.contract import THU
from tests.integrations.fake_todoist import HARNESS as TODOIST


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=3)
    app.do("settings_set", key="webhooks", value=[{"url": "https://hooks.example/me", "events": ["item.done"]}])
    return app


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    told: list[tuple[str, Any]] = []
    monkeypatch.setattr(webhooks, "fire", lambda hooks, event, data: told.append((event, data)) if hooks else None)
    return told


@pytest.fixture
def client(app: App, tmp_path: Path) -> Iterator[TestClient]:
    served = create_app(tmp_path / "friday.db", clock=lambda: app.now_utc, background=False, plugin_dir=tmp_path)
    with TestClient(served) as client:
        yield client


def titles(told: list[tuple[str, Any]]) -> list[tuple[str, str]]:
    assert all(set(data) == {"item"} and data["item"]["status"] == "done" for _, data in told)
    return [(event, data["item"]["title"]) for event, data in told]


def test_done_itself_is_told_once_as_before(app: App, client: TestClient, told: list[tuple[str, Any]]) -> None:
    essay = app.do("add", text="essay ~2h")["item"]["id"]
    answer = client.post("/api/c/done", json={"id": essay}).json()
    assert told == [("item.done", {"item": answer["result"]["item"]})]  # the item, as `done` answers it


def test_stopping_the_timer_and_marking_it_done_is_told(
    app: App, client: TestClient, told: list[tuple[str, Any]]
) -> None:
    essay = app.do("add", text="essay ~2h")["item"]["id"]
    client.post("/api/c/start", json={"id": essay})
    app.now_utc += 30
    assert client.post("/api/c/stop", json={"done": True}).status_code == 200
    assert titles(told) == [("item.done", "essay")]


def test_a_timer_only_stopped_tells_nothing(app: App, client: TestClient, told: list[tuple[str, Any]]) -> None:
    essay = app.do("add", text="essay ~2h")["item"]["id"]
    client.post("/api/c/start", json={"id": essay})
    app.now_utc += 30
    client.post("/api/c/stop", json={})
    assert told == []


def test_the_reviews_finished_is_told(app: App, client: TestClient, told: list[tuple[str, Any]]) -> None:
    essay = app.do("add", text="essay due wed ~1h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T10:00", kind="locked")
    client.post("/api/c/replan")
    app.at("2026-10-19T12:00")
    said = client.post("/api/c/review_task", json={"item_id": essay, "status": "finished"})
    assert said.status_code == 200, said.text
    assert titles(told) == [("item.done", "essay")]


def test_a_projects_steps_ticked_off_with_it_are_each_told(app: App, told: list[tuple[str, Any]]) -> None:
    project = app.do("add", text="Thesis due fri ~6h")["item"]["id"]
    for step in ("outline", "draft"):
        app.do("add", text=f"{step} ~1h", parent_id=project)
    app.do("done", id=project)
    assert {"Thesis", "outline", "draft"} <= {title for _, title in titles(told)}
    assert len(told) == len({title for _, title in titles(told)})


def test_one_ticked_off_in_todoist_is_told(
    app: App, told: list[tuple[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from friday.integrations import sync
    from tests.integrations.contract import World

    fake = TODOIST.fake(TODOIST.token)
    monkeypatch.setitem(sync.TRANSPORTS, "todoist", fake.transport)
    w = World(TODOIST, app, fake)
    w.connect()
    task = TODOIST.add(fake, "Pay rent", THU)
    w.sync()
    TODOIST.finish(fake, task)
    w.sync()
    assert titles(told) == [("item.done", "Pay rent")]


def test_a_preview_an_undo_and_a_retry_tell_nothing(app: App, client: TestClient, told: list[tuple[str, Any]]) -> None:
    essay = app.do("add", text="essay ~2h")["item"]["id"]
    client.post("/api/c/done", params={"preview": True}, json={"id": essay})
    assert told == []
    for _ in range(2):  # sent again by a phone that lost the answer
        client.post("/api/c/done", json={"id": essay}, headers={"Idempotency-Key": "k1"})
    assert len(told) == 1
    reopened = client.post("/api/c/reopen", json={"id": essay}).json()["command_id"]
    client.post("/api/c/undo", json={"command_id": reopened})  # done again, as it was already told
    assert app.do("item", id=essay)["item"]["status"] == "done" and len(told) == 1


def test_telling_that_fails_never_fails_the_change(
    app: App, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any) -> None:
        raise RuntimeError("no thread to send it on")

    monkeypatch.setattr(webhooks, "fire", broken)
    essay = app.do("add", text="essay ~2h")["item"]["id"]
    assert client.post("/api/c/done", json={"id": essay}).status_code == 200
    assert app.do("item", id=essay)["item"]["status"] == "done"
