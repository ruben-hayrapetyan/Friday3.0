"""What the app is told after a command (12 Nov, "the acceptances and rejections for the inbox are very very slow"):
each change event has the app read things again, on the same Mac, so a change names its command, for the app to
refresh only what that command touches (web/src/api/events.ts)."""

import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friday.commands import updates
from friday.server.app import create_app
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


@pytest.fixture
def heard(app: App, tmp_path: Path) -> Iterator[tuple[TestClient, list[tuple[str, Any]]]]:
    served = create_app(tmp_path / "friday.db", clock=lambda: app.now_utc, background=False, plugin_dir=tmp_path)
    events: list[tuple[str, Any]] = []
    hub = served.state.services.hub
    hub.publish = lambda event, data=None: events.append((event, data))  # type: ignore[method-assign]
    with TestClient(served) as client:
        yield client, events


def test_the_page_hears_when_a_look_for_an_update_has_ended(
    heard: tuple[TestClient, list[tuple[str, Any]]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 Dec, the audit: with a version waiting to go in, the page has no "checking" to ask about each second, so when
    it last looked, whose code it is and a newer version showed only once something else read them again."""
    client, events = heard
    monkeypatch.setenv("FRIDAY_UPDATE_FEED", "https://site.example/updates.json")
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.1.0")
    answered = threading.Event()
    monkeypatch.setattr(updates, "check", lambda *args: answered.wait(10))
    assert client.post("/api/c/update_check", json={}).json()["result"]["state"] == "checking"
    answered.set()
    for _ in range(200):
        if ("updates.changed", None) in events:
            break
        time.sleep(0.05)
    assert ("updates.changed", None) in events
    assert client.get("/api/q/update_status").json()["state"] == "idle", "told once it had ended"


def test_a_change_names_its_command(heard: tuple[TestClient, list[tuple[str, Any]]]) -> None:
    client, events = heard
    added = client.post("/api/c/add", json={"text": "essay 2h due fri"})
    assert added.status_code == 200
    assert ("items.changed", {"command": "add"}) in events
