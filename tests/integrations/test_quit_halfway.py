"""Friday quits while it follows what a to-do app says (24 Dec, the audit): what it hadn't come to yet is taken up at
the next reading. It noted each to-do as dealt with before doing it, so one ticked off there could stay open here."""

from pathlib import Path
from typing import Any

import pytest

from friday.integrations import sync
from tests.commands.helpers import new_app
from tests.integrations.contract import THU, World
from tests.integrations.fake_mac_reminders import HARNESS as REMINDERS
from tests.integrations.fake_todoist import HARNESS as TODOIST


class Quit(BaseException):
    """Friday quits: nothing after it runs."""


def quit_at(monkeypatch: pytest.MonkeyPatch, w: World, command: str) -> None:
    """A reading during which Friday quits as it's about to run `command`."""
    ordinary = sync.run

    def run(conn: Any, name: str, *args: Any, **kwargs: Any) -> Any:
        if name == command:
            raise Quit
        return ordinary(conn, name, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(sync, "run", run)
        with pytest.raises(Quit):
            w.sync()


@pytest.fixture
def todoist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    fake = TODOIST.fake(TODOIST.token)
    monkeypatch.setitem(sync.TRANSPORTS, "todoist", fake.transport)
    world = World(TODOIST, new_app(tmp_path), fake)
    world.fake.add("Pay rent", THU)
    world.connect()
    world.sync()
    return world


def test_done_there(todoist: World, monkeypatch: pytest.MonkeyPatch) -> None:
    (task,) = todoist.fake.tasks
    TODOIST.finish(todoist.fake, task)
    quit_at(monkeypatch, todoist, "done")
    assert [i["title"] for i in todoist.items()] == ["Pay rent"]
    todoist.sync()
    assert todoist.items() == [] and [i["title"] for i in todoist.items("done")] == ["Pay rent"]


def test_opened_again_there(todoist: World, monkeypatch: pytest.MonkeyPatch) -> None:
    (task,) = todoist.fake.tasks
    TODOIST.finish(todoist.fake, task)
    todoist.sync()
    TODOIST.open_again(todoist.fake, task)
    quit_at(monkeypatch, todoist, "reopen")
    todoist.sync()
    assert [i["title"] for i in todoist.items()] == ["Pay rent"] and todoist.items("done") == []


def test_moved_into_a_list_thats_off_and_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = World(REMINDERS, new_app(tmp_path), REMINDERS.fake(""))
    w.fake.add("Milk", None, where="Home")
    w.fake.add("Eggs", None, where="Shopping List")
    w.connect()
    w.sync()
    lists = {t["name"]: t["id"] for t in w.app.do("integration_lists", id=w.source_id)}
    w.app.do("integration_list_set", id=w.source_id, list=lists["Shopping List"], on=False)
    milk = next(i for i, r in w.fake.reminders.items() if r["title"] == "Milk")
    w.fake.move_to(milk, "Shopping List")
    quit_at(monkeypatch, w, "drop")
    w.sync()
    assert w.items() == []
    w.fake.move_to(milk, "Home")
    w.sync()
    assert [i["title"] for i in w.items()] == ["Milk"]
