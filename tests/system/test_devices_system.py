"""Your devices in step (tests/features.toml: apart, apart_say, calendar_targets and calendars_elsewhere), the whole
pipeline: two real `fridayd serve` and a real postbox, each a process of its own. The desktop joins the laptop with its
nine words, lists the calendars only the laptop has, and what the two said apart, while the postbox was away, is asked
in the Inbox and answered on one for both. The tests run in order on the same two."""

import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.system.test_beat_plan_system import REPO, Friday, free_port
from tests.system.test_mac_pipeline import mac_sync

CALENDARS = [
    {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#2a6c9c", "writable": True},
    {"id": "birthdays", "name": "Birthdays", "account": "Other", "type": "birthday"},
]


class Postbox:
    def __init__(self, folder: Path) -> None:
        self.folder, self.port = folder, free_port()
        self.start()

    def start(self) -> None:
        command = [sys.executable, "-m", "friday.devices.postbox", "--data", str(self.folder), "--port", str(self.port)]
        self.process = subprocess.Popen(command, cwd=REPO)
        for _ in range(240):
            try:
                httpx.get(f"http://127.0.0.1:{self.port}/")
                return
            except httpx.HTTPError:
                time.sleep(0.25)
        raise RuntimeError("the postbox didn't start")

    def stop(self) -> None:
        self.process.kill()  # as a server that goes, whoever is waiting for a letter
        self.process.wait(15)


@pytest.fixture(scope="module")
def postbox(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Postbox]:
    postbox = Postbox(tmp_path_factory.mktemp("postbox"))
    yield postbox
    postbox.stop()


@pytest.fixture(scope="module")
def two(tmp_path_factory: pytest.TempPathFactory, postbox: Postbox) -> Iterator[tuple[Friday, Friday]]:
    at = {"FRIDAY_PAGE_AT": f"http://127.0.0.1:{postbox.port}/app/"}
    laptop, desktop = (Friday(tmp_path_factory.mktemp(name), **at) for name in ("laptop", "desktop"))
    yield laptop, desktop
    laptop.stop()
    desktop.stop()


def device(friday: Friday, name: str, /, **given: Any) -> Any:
    answer = friday.http.post(f"/api/devices/{name}", json=given)
    assert answer.status_code == 200, answer.text
    return answer.json()


def others(friday: Friday) -> list[str]:
    return [o["name"] for o in friday.http.get("/api/devices").json()["others"]]


def titles(friday: Friday) -> set[str]:
    return {i["title"] for i in friday.q("items")}


def test_nine_words_put_two_computers_in_step(two: tuple[Friday, Friday]) -> None:
    laptop, desktop = two
    laptop.c("add", title="Essay", duration_min=120)
    words = " ".join(device(laptop, "invite", name="Laptop", at="")["words"])
    assert device(desktop, "look", words=words)["name"] == "Laptop"
    device(desktop, "join", name="Desktop", bring=False)
    assert others(desktop) == ["Laptop"]
    assert titles(desktop) == {"Essay"}
    desktop.c("add", title="Milk", duration_min=15)
    laptop.until(lambda: titles(laptop) == {"Essay", "Milk"})


def test_the_laptops_calendars_are_listed_on_the_desktop(two: tuple[Friday, Friday]) -> None:
    laptop, desktop = two
    assert mac_sync(laptop, CALENDARS)["message"]
    laptop.c("calendar_set", id="home", mac=True, on=True)
    (home,) = desktop.until(lambda: desktop.q("calendars_elsewhere"))
    assert (home["name"], home["account"], home["device"]) == ("Home", "iCloud", "Laptop")
    assert [(t["name"], t["device"]) for t in desktop.q("calendar_targets")] == [("Home", "Laptop")]
    assert laptop.q("calendars_elsewhere") == []
    assert [(t["name"], t["device"]) for t in laptop.q("calendar_targets")] == [("Home", None)]


def test_what_the_two_said_apart_is_asked_and_answered_on_one_for_both(
    two: tuple[Friday, Friday], postbox: Postbox
) -> None:
    laptop, desktop = two
    (essay,) = [i["id"] for i in laptop.q("items") if i["title"] == "Essay"]
    assert laptop.q("apart") == {"asked": []}
    postbox.stop()
    laptop.c("edit", id=essay, title="History essay")
    desktop.c("edit", id=essay, title="Essay on Rome")
    postbox.start()
    (asked,) = desktop.until(lambda: desktop.q("apart")["asked"])
    laptop.until(lambda: laptop.q("apart")["asked"])
    mine = next(c for c in asked["choices"] if "History essay" in c["label"])
    desktop.c("apart_say", key=asked["key"], said=mine["said"])
    for friday in two:
        friday.until(lambda friday=friday: friday.q("apart")["asked"] == [] and "History essay" in titles(friday))
        assert "Essay on Rome" not in titles(friday)


def test_a_device_is_renamed_and_last_heard_from_just_now(two: tuple[Friday, Friday]) -> None:
    laptop, desktop = two
    (other,) = laptop.http.get("/api/devices").json()["others"]
    device(laptop, "rename", device=other["id"], name="Study computer")
    desktop.until(lambda: desktop.http.get("/api/devices").json()["here"] == "Study computer")

    def just_now() -> bool:
        (seen,) = laptop.http.get("/api/devices").json()["others"]
        return seen["in_step"] and seen["ago_s"] < 30

    laptop.until(just_now)


def test_one_that_leaves_keeps_its_week_and_can_come_back(two: tuple[Friday, Friday]) -> None:
    laptop, desktop = two
    before = titles(desktop)
    assert device(desktop, "leave")["joined"] is False
    laptop.until(lambda: others(laptop) == [])
    desktop.c("add", title="Only here", duration_min=15)
    laptop.c("add", title="Only there", duration_min=15)
    time.sleep(3)  # as long as a letter takes, and longer
    assert titles(desktop) == before | {"Only here"} and titles(laptop) == before | {"Only there"}
    words = " ".join(device(laptop, "invite", name="Laptop", at="")["words"])
    assert device(desktop, "look", words=words) == {"name": "Laptop", "todos": 1, "events": 0}
    device(desktop, "join", name="Study computer", bring=True)
    all_of_it = before | {"Only here", "Only there"}
    for friday in two:  # within seconds, though neither had anyone to listen to
        friday.until(lambda friday=friday: titles(friday) == all_of_it, timeout=20)


def test_a_removed_computer_has_nothing_of_fridays_left(two: tuple[Friday, Friday]) -> None:
    """Its database, backups, log and the keys to your accounts; and nothing that's yours, though it's beside them."""
    laptop, desktop = two
    folder, secrets = desktop.folder / "data", desktop.folder / "config/secrets.toml"
    secrets.write_text('[todoist]\ntoken = "abc"\n')
    for name in ("backups/friday-2026-12-26.db", "backups/before-2026-12-26T0900.db", "snapshots/generation-1.pickle",
                 "secrets.json", "logs/fridayd.log.1", "notes of mine.txt"):  # fmt: skip
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text("History essay")
    assert has_in_it(folder, "History essay")
    (other,) = laptop.http.get("/api/devices").json()["others"]
    device(laptop, "remove", device=other["id"])
    assert others(laptop) == []
    desktop.until(lambda: desktop.q("status")["removed"] == "Laptop")
    assert titles(desktop) == set() and others(desktop) == [] and not desktop.q("setup")["done"]
    desktop.until(lambda: not secrets.exists())
    assert [p.name for p in has_in_it(folder, "History essay")] == ["notes of mine.txt"]
    assert not list(folder.glob("fresh.db*"))
    device(desktop, "begin")
    assert desktop.q("status")["removed"] is None
    desktop.c("add", title="A new start", duration_min=30)
    desktop.until(lambda: [b["title"] for b in desktop.q("plan")["blocks"]] == ["A new start"])
    assert "Only there" in titles(laptop) and "A new start" not in titles(laptop)


def has_in_it(folder: Path, words: str) -> list[Path]:
    return [p for p in folder.rglob("*") if p.is_file() and words.encode() in p.read_bytes()]


def test_only_you_remove_a_device(two: tuple[Friday, Friday]) -> None:
    """An assistant with a token of yours can't, nor add one."""
    laptop, _ = two
    token = laptop.c("token_add", name="Helper", scope="read-write")
    how = {"authorization": f"Bearer {token['token']}"}
    for name, given in (("remove", {"device": "1"}), ("leave", {}), ("invite", {"name": "x", "at": ""})):
        said = laptop.http.post(f"/api/devices/{name}", json=given, headers=how)
        assert (said.status_code, said.json()["field"]) == (422, "device"), said.text
