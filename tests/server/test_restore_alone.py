"""Going back to a backup in a server that's running (tests/features.toml: backups, 24 Dec): nothing else of Friday's
runs meanwhile (server/gate.py), a plan half made isn't saved after it, every window is told, and a backup you
downloaded comes in through the page, from you alone. tests/system/test_restore_system.py does it with a real one."""

import threading
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friday.commands.backups import CHOSEN, backup
from friday.core.items import FieldError
from friday.server.app import Services, create_app
from friday.server.events import Hub
from friday.server.gate import Gate
from friday.server.placer import Placer
from friday.server.worker import Job, Supervisor, Waiter
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


@pytest.fixture
def client(app: App, tmp_path: Path) -> Iterator[TestClient]:
    served = create_app(tmp_path / "friday.db", clock=lambda: app.now_utc, background=False, plugin_dir=tmp_path)
    with TestClient(served) as client:
        yield client


def services(client: TestClient) -> Services:
    return client.app.state.services  # type: ignore[attr-defined]


def night(app: App, tmp_path: Path) -> str:
    return backup(app.conn, tmp_path / "backups", 14, date(2026, 10, 19)).name


class TestTheGate:
    def test_side_by_side_until_one_goes_alone(self) -> None:
        gate, said = Gate(), []
        with gate.beside(), gate.beside():
            said.append("both")
        started, done = threading.Event(), threading.Event()

        def work() -> None:
            with gate.beside():
                started.set()
                done.wait(5)
                said.append("work")

        worker = threading.Thread(target=work)
        worker.start()
        started.wait(5)
        threading.Timer(0.1, done.set).start()
        with gate.alone(5):  # waits for what's under way
            said.append("alone")
            late = threading.Thread(target=lambda: said.append(next(iter(entered(gate)))))
            late.start()
            time.sleep(0.1)
            assert said[-1] == "alone"  # what comes meanwhile waits
        late.join(5)
        worker.join(5)
        assert said == ["both", "work", "alone", "after"]

    def test_what_takes_too_long_is_said_and_everything_goes_on(self) -> None:
        gate = Gate()
        with gate.beside(), pytest.raises(FieldError, match="in the middle of something"), gate.alone(0.05):
            raise AssertionError("not alone")
        with gate.beside():
            pass
        with gate.alone(1):
            pass

    def test_two_at_once_the_second_is_told(self) -> None:
        gate = Gate()
        with gate.alone(1), pytest.raises(FieldError, match="Nothing has changed"), gate.alone(1):
            raise AssertionError("both alone")
        with gate.alone(1):
            pass

    def test_one_that_fails_opens_it_again(self) -> None:
        gate = Gate()
        with pytest.raises(ValueError, match="no"), gate.alone(1):
            raise ValueError("no")
        with gate.beside():
            pass


def entered(gate: Gate) -> Iterator[str]:
    with gate.beside():
        yield "after"


class TestOverHttp:
    def test_the_whole_way(self, client: TestClient, app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        client.post("/api/c/add", json={"title": "Essay"})
        file = night(app, tmp_path)
        client.post("/api/c/add", json={"title": "Since"})
        told: list[tuple[str, Any]] = []
        monkeypatch.setattr(services(client).hub, "publish", lambda event, data=None: told.append((event, data)))
        assert [b["file"] for b in client.get("/api/q/backups").json()["backups"]] == [file]
        look = client.get("/api/q/backup_look", params={"file": file}).json()
        assert look["said"] == "What you did since then goes: 1 to-do added."
        out = client.post("/api/c/backup_restore", json={"file": file})
        assert out.status_code == 200 and out.json()["result"]["come_back"]
        assert [i["title"] for i in client.get("/api/q/items").json()] == ["Essay"]
        assert ("items.changed", {"command": "backup_restore"}) in told  # every window reads its page again

    def test_a_refusal_is_said_in_words_and_tells_no_window(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        told: list[str] = []
        monkeypatch.setattr(services(client).hub, "publish", lambda event, data=None: told.append(event))
        out = client.post("/api/c/backup_restore", json={"file": "friday-2020-01-01.db"})
        assert (out.status_code, out.json()["message"]) == (422, "file: That backup isn't there any more")
        assert told == []
        assert client.post("/api/c/add", json={"title": "And on"}).status_code == 200  # the gate is open again

    def test_it_waits_for_a_change_under_way_and_holds_the_next(
        self, client: TestClient, app: App, tmp_path: Path
    ) -> None:
        file = night(app, tmp_path)
        gate, order = services(client).gate, []
        inside, leave = threading.Event(), threading.Event()

        def change() -> None:
            with gate.beside():
                inside.set()
                leave.wait(10)
                order.append("the change")

        def restore() -> None:
            assert client.post("/api/c/backup_restore", json={"file": file}).status_code == 200
            order.append("the restore")

        threads = [threading.Thread(target=t) for t in (change, restore)]
        threads[0].start()
        inside.wait(5)
        threads[1].start()
        time.sleep(0.3)
        assert order == []
        leave.set()
        for thread in threads:
            thread.join(20)
        assert order == ["the change", "the restore"]

    def test_what_was_worked_out_from_before_is_let_go(self, client: TestClient, app: App, tmp_path: Path) -> None:
        file = night(app, tmp_path)
        placer = services(client).placer
        placer.request(1, (5, {99}, {}))
        client.post("/api/c/backup_restore", json={"file": file})
        assert placer.due == {} and placer.asked == set()


class TestABackupYouDownloaded:
    def test_comes_in_through_the_page_and_is_gone_back_to(self, client: TestClient, app: App, tmp_path: Path) -> None:
        client.post("/api/c/add", json={"title": "Essay"})
        whole = client.get("/api/backup").content
        client.post("/api/c/add", json={"title": "Since"})
        out = client.post("/api/backup", content=whole)
        assert out.status_code == 200 and out.json() == {"file": CHOSEN}
        assert client.get("/api/q/backup_look", params={"file": CHOSEN}).json()["said"].endswith("1 to-do added.")
        assert client.post("/api/c/backup_restore", json={"file": CHOSEN}).status_code == 200
        assert [i["title"] for i in client.get("/api/q/items").json()] == ["Essay"]
        assert client.get("/api/q/backups").json()["backups"][0]["before"] is True  # it isn't one of the nights

    def test_a_file_thats_something_else_is_refused_in_words(self, client: TestClient) -> None:
        assert client.post("/api/backup", content=b"%PDF-1.4 my essay").status_code == 200
        look = client.get("/api/q/backup_look", params={"file": CHOSEN})
        assert (look.status_code, look.json()["message"]) == (422, "file: That file isn't a backup of Friday's")

    def test_only_from_you(self, client: TestClient, app: App, tmp_path: Path) -> None:
        file = night(app, tmp_path)
        token = app.do("token_add", name="claude", scope="read-write")["token"]
        for who in ({"authorization": f"Bearer {token}"}, {"x-friday-client": "phone"}):
            assert client.post("/api/backup", content=b"x", headers=who).status_code == 422
            for ask in (
                client.post("/api/c/backup_restore", json={"file": file}, headers=who),
                client.post("/api/c/backup_restore", json={"file": CHOSEN}, headers=who),
            ):
                assert ask.status_code == 422 and "nly you" in ask.text or "on your Mac" in ask.text
        assert not (tmp_path / "backups" / CHOSEN).exists()

    def test_a_page_from_elsewhere_cant(self, client: TestClient, tmp_path: Path) -> None:
        out = client.post("/api/backup", content=b"x", headers={"origin": "https://example.com"})
        assert out.status_code == 403 and not (tmp_path / "backups" / CHOSEN).exists()


def test_a_plan_being_made_isnt_saved_after(app: App, tmp_path: Path) -> None:
    """It's of to-dos that may be gone: let go, whoever waits for it told so, and one made from scratch."""
    worker = Supervisor(tmp_path / "friday.db", Hub(), lambda: app.now_utc, tmp_path)
    waiter = Waiter(5)
    worker.waiters.append(waiter)
    worker.job = Job(snapshot=None, warm=True, reason="commands")  # type: ignore[arg-type]
    worker.start_over("backup_restore")
    assert worker.job.cancelled and worker.cancel[0] == 1
    assert waiter.done.is_set() and waiter.plan_id is None
    assert worker.due is not None and worker.warm is False
    worker.finished(app.conn, "plan", object())  # it came in all the same: nothing is saved
    assert app.table("plans") == []


def test_the_quick_placement_lets_go_of_what_changed_before(app: App, tmp_path: Path) -> None:
    placer = Placer(tmp_path / "friday.db", Hub(), lambda: app.now_utc)
    placer.request(1, (5, {1}, {}))
    placer.start_over()
    assert placer.due == {} and placer.asked == set()
