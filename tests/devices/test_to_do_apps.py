"""Ticked off on the phone, a to-do your laptop reads from Todoist, Notion or any other app is ticked off there too
(change 1; 26 Dec: it was done in Friday on every device, and still open in the app). The phone, a page, has none of
them connected: the laptop, once it hears of it, tells the app as if you had ticked it there."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.integrations import sync
from friday.notify import webhooks
from friday.planner.store import kv_get
from tests.devices.test_link import Around, Device, around, join, settled, share, two  # noqa: F401 (fixtures)
from tests.integrations.contract import FRI_5PM, World
from tests.integrations.fake_notion import HARNESS as NOTION
from tests.integrations.fake_todoist import HARNESS as TODOIST
from tests.integrations.kit import Harness
from tests.integrations.test_contract import HARNESSES

BOTH_WAYS = [h for h in HARNESSES if h.two_way]


class Apps:
    """A laptop with an app connected, its to-dos read, and a phone in step with it."""

    def __init__(self, devices: list[Device], h: Harness, patch: pytest.MonkeyPatch, *titles: str) -> None:
        self.laptop, self.phone = self.devices = devices
        self.h, self.fake = h, h.fake(h.token)
        patch.setitem(sync.TRANSPORTS, h.kind, self.fake.transport)
        self.w = World(h, self.laptop.app, self.fake)
        self.there = {t: h.add(self.fake, t, FRI_5PM) for t in titles or ("PS5",)}
        self.w.bring_in()
        settled(devices)

    def id(self, title: str) -> int:
        (found,) = [i["id"] for i in self.phone.app.table("items") if i["title"] == title]
        return found

    def on_phone(self, command: str, which: str = "PS5", /, **more: Any) -> None:
        self.phone.do(command, id=self.id(which), **more)

    def later(self) -> int:
        """The laptop hears of it, reads what's asked for and sends what waits; how much it sent the app."""
        before = len(self.w.writes())
        settled(self.devices)
        self.w.sync()
        self.w.send()
        settled(self.devices)
        return len(self.w.writes()) - before

    def done(self, title: str = "PS5") -> bool:
        return self.h.is_done(self.fake, self.there[title])


@pytest.fixture
def apps(two: list[Device], monkeypatch: pytest.MonkeyPatch) -> Callable[..., Apps]:  # noqa: F811
    return lambda h=TODOIST, *titles: Apps(two, h, monkeypatch, *titles)


@pytest.mark.parametrize("h", BOTH_WAYS, ids=lambda h: h.label or h.kind)
def test_done_on_the_phone_is_done_there_once_and_reopened_too(apps: Callable[..., Apps], h: Harness) -> None:
    a = apps(h)
    a.on_phone("done")
    assert a.later() >= 1 and a.done()
    assert a.later() == 0
    a.on_phone("reopen")
    assert a.later() >= 1 and not a.done()
    assert a.later() == 0
    assert [i["status"] for d in a.devices for i in d.app.table("items")] == ["todo", "todo"]


def test_taken_back_before_the_laptop_hears_nothing_is_sent(apps: Callable[..., Apps]) -> None:
    a = apps()
    a.on_phone("done")
    a.on_phone("reopen")
    assert a.later() == 0 and not a.done()


def test_taken_back_once_it_has_heard_but_not_sent_nothing_is_sent(apps: Callable[..., Apps]) -> None:
    a = apps()
    a.on_phone("done")
    settled(a.devices)
    a.on_phone("reopen")
    assert a.later() == 0 and not a.done()


def test_undone_on_the_phone_its_open_there_again(apps: Callable[..., Apps]) -> None:
    a = apps()
    a.on_phone("done")
    assert a.later() == 1
    (last,) = a.phone.app.conn.execute("SELECT max(id) FROM command_log WHERE command = 'done'").fetchone()
    a.phone.do("undo", command_id=last)
    assert a.later() == 1 and not a.done()


def test_ticked_off_in_both_nothing_is_sent(apps: Callable[..., Apps]) -> None:
    a = apps()
    a.on_phone("done")
    a.h.finish(a.fake, a.there["PS5"])
    assert a.later() == 0 and a.done()


def test_the_app_is_read_first_so_what_it_says_by_now_is_known(apps: Callable[..., Apps]) -> None:
    """At once, not at its next reading."""
    a = apps()
    a.laptop.conn.execute("DELETE FROM kv WHERE key = 'integrations_now'")
    sync.READ_NOW.clear()
    sync.WAKE.clear()
    a.on_phone("edit", notes="Problems 1 to 9")
    settled(a.devices)
    assert not kv_get(a.laptop.conn, "integrations_now", False) and not sync.READ_NOW.is_set()
    a.on_phone("done")
    settled(a.devices)
    assert kv_get(a.laptop.conn, "integrations_now", False) and sync.READ_NOW.is_set()
    assert not sync.WAKE.is_set()


def test_a_project_ticked_off_on_the_phone_takes_its_steps_along(apps: Callable[..., Apps]) -> None:
    a = apps(TODOIST, "Outline", "Draft")
    a.phone.do("add", title="Thesis", preset="Project", due="2026-11-20T17:00")
    thesis = a.id("Thesis")
    for step in ("Outline", "Draft"):
        a.on_phone("edit", step, parent_id=thesis)
    settled(a.devices)
    a.phone.do("done", id=thesis)
    assert a.later() == 2 and a.done("Outline") and a.done("Draft")


def test_out_of_reach_it_goes_once_the_app_answers(apps: Callable[..., Apps]) -> None:
    a = apps()
    a.on_phone("done")
    a.fake.fail_next(503, times=9)
    a.later()
    assert not a.done()
    a.fake.failures.clear()
    a.later()
    assert a.done() and a.later() == 0


def test_gone_back_on_the_phone_to_before_you_ticked_it_nothing_is_sent(apps: Callable[..., Apps]) -> None:
    """As when you go back here: what the app has stands, so it's done in Friday again once it's read."""
    a = apps()
    kept = Path(a.phone.page.chosen())
    kept.write_bytes(Path(a.phone.page.to_save()).read_bytes())
    a.on_phone("done")
    assert a.later() == 1
    a.phone.app.now_utc += 5
    a.phone.do("backup_restore", file=kept.name)
    assert a.later() == 0 and a.done()
    assert {i["status"] for d in a.devices for i in d.app.table("items")} == {"done"}


@pytest.mark.parametrize("command, more", [("drop", {}), ("edit", {"title": "Problem set 5"})])
def test_nothing_else_you_do_on_the_phone_is_sent(
    apps: Callable[..., Apps], command: str, more: dict[str, Any]
) -> None:
    a = apps()
    a.on_phone(command, **more)
    assert a.later() == 0 and not a.done()


def test_what_the_app_finished_isnt_sent_back_by_another_computer(
    around: Around,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both computers have it connected: one read there that it's done, and the other, asleep, hears that from the
    first. Opened again there too, Notion's own status would have gone back to To-do."""
    devices = [around.device(), around.device()]
    join(*devices)
    a = Apps(devices, NOTION, monkeypatch)
    second = World(NOTION, devices[1].app, a.fake)
    second.bring_in()
    settled(devices)
    a.h.finish(a.fake, a.there["PS5"])
    for w in (a.w, second):
        w.sync()
        settled(devices)
    a.h.open_again(a.fake, a.there["PS5"])
    for w in (a.w, second):
        w.sync()
        settled(devices)
    assert [w["op"] for w in second.app.table("source_writes")] == ["done", "reopen"]
    assert a.w.writes() == []


def test_the_laptops_webhook_hears_of_it(two: list[Device], monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """`item.done` is posted however a task was finished (23 Dec, the audit), on whichever device too."""
    laptop, phone = two
    told: list[tuple[str, str]] = []

    def fire(hooks: Any, event: str, data: Any) -> None:
        if hooks:
            told.append((event, data["item"]["title"]))

    monkeypatch.setattr(webhooks, "fire", fire)
    laptop.do("settings_set", key="webhooks", value=[{"url": "https://hooks.example/me", "events": ["item.done"]}])
    phone.do("add", text="essay ~2h")
    share(two)
    (essay,) = [i["id"] for i in phone.app.table("items")]
    assert told == []
    phone.do("done", id=essay)
    settled(two)
    assert told == [("item.done", "essay")]
    phone.do("edit", id=essay, notes="Handed in")
    settled(two)
    assert told == [("item.done", "essay")]
