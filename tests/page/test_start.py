"""Friday begun in a page (change 1): set up for whoever opens it, with this device's time zone and usual nights, and
its jobs run each minute as the server's are. Black box: what the page asks it, and what it's then told."""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from friday.core import time as friday_time
from friday.core.numbers import EACH
from friday.page.start import first_answers, start
from tests.page.test_absent import in_a_page

MONDAY_9AM = 29_873_580  # 19 Oct 2026, 9:00 AM in New York


class Kept:
    """A week in a page: opened, asked, and opened again later."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.now, self.told = folder, MONDAY_9AM, []
        self.open()

    def open(self) -> None:
        self.page = start(str(self.folder / "friday.db"), lambda *t: self.told.append(t), clock=lambda: self.now)

    def ask(self, url: str, body: Any = None) -> Any:
        status, said = self.page.answer("GET" if body is None else "POST", url, body and json.dumps(body), {})
        assert status == 200, said
        return json.loads(said)


@pytest.fixture
def zone(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str | None]]:
    at: dict[str, str | None] = {"zone": "America/New_York"}
    for place in ("friday.core.time", "friday.server.jobs", "friday.page.start"):
        monkeypatch.setattr(f"{place}.device_zone", lambda *_: at["zone"])
    monkeypatch.setenv("FRIDAY_APP_HOST", os.environ.get("FRIDAY_APP_HOST", ""))  # start's own, put back after
    yield at


@pytest.fixture
def week(tmp_path: Path, zone: dict) -> Kept:
    return Kept(tmp_path)


def test_a_new_week_is_ready_at_once(week: Kept) -> None:
    status = week.ask("/api/q/status")
    assert status["ready"] and status["host"] == "page"
    settings = week.ask("/api/q/settings")
    assert settings["time"]["timezone"] == "America/New_York"
    assert {(n["bedtime"], n["wake"]) for n in settings["sleep"].values()} == {("23:30", "07:30")}
    item = week.ask("/api/c/add", {"text": "essay due wed 17:00 ~2h"})
    assert item["result"]["item"]["title"] == "essay"
    assert ("items.changed", '{"command": "add"}') in week.told


def test_opened_again_its_as_you_left_it(week: Kept, zone: dict) -> None:
    night = {"bedtime": "01:00", "wake": "09:00", "margin_min": 0}
    nights = dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), night)
    week.ask("/api/c/settings_set", {"key": "sleep", "value": nights})
    week.ask("/api/c/add", {"text": "essay ~2h"})
    week.open()
    assert week.ask("/api/q/settings")["sleep"]["mon"]["bedtime"] == "01:00"
    assert [i["title"] for i in week.ask("/api/q/items")] == ["essay"]


def test_a_device_that_wont_say_its_time_zone_still_has_a_friday(tmp_path: Path, zone: dict) -> None:
    zone["zone"] = None
    assert Kept(tmp_path).ask("/api/q/status")["ready"]


def test_each_minute_it_does_what_the_server_would(week: Kept, zone: dict) -> None:
    week.ask("/api/c/add", {"text": "essay ~2h"})
    week.page.minute()
    zone["zone"] = "America/Chicago"  # you travelled
    week.now += 60 * 24
    week.told.clear()
    week.page.minute()
    assert week.ask("/api/q/settings")["time"]["timezone"] == "America/Chicago"
    assert ("items.changed", "{}") in week.told
    assert not (week.folder / "backups").exists(), (
        "a copy beside the week, in the same browser, would keep nothing safe"
    )


def test_every_job_ends_well_with_only_what_a_page_has(tmp_path: Path) -> None:
    said = in_a_page(f"""
import json
from friday.page.start import first_answers, start
now = [{MONDAY_9AM}]
page = start({str(tmp_path / "friday.db")!r}, lambda *t: None, clock=lambda: now[0])
page.answer("POST", "/api/c/add", '{{"text": "essay due wed 17:00 ~2h"}}', {{}})
page.minute(); now[0] += 60 * 24; page.minute()
import sqlite3
week = sqlite3.connect({str(tmp_path / "friday.db")!r})
print(json.dumps(week.execute("SELECT name, last_error FROM job_runs").fetchall()))
""")
    ran = dict(json.loads(said.splitlines()[-1]))
    assert {"nightly", "zone", "tick", "meals"} <= set(ran)
    assert {name: error for name, error in ran.items() if error} == {}


def test_the_time_zone_is_read_where_the_page_puts_it(tmp_path: Path) -> None:
    link = tmp_path / "localtime"
    link.symlink_to("/usr/share/zoneinfo/Asia/Yerevan")  # as worker.ts does; no such files in a page
    assert friday_time.device_zone(str(link)) == "Asia/Yerevan"


def test_what_the_page_comes_with_is_what_a_new_friday_says(tmp_path: Path, zone: dict[str, str | None]) -> None:
    """Friday's terms, then the first box, before it's loaded: the same for everyone, and for every build."""
    first = json.loads(first_answers(str(tmp_path / "friday.db")))
    assert set(first) == {"status", "settings", "terms", "setup"}
    assert first["status"]["ready"] and first["terms"]["needed"] and not first["setup"]["done"]
    (tmp_path / "another").mkdir()
    friday = Kept(tmp_path / "another")
    for asked in ("settings", "terms", "setup"):
        assert first[asked] == friday.ask(f"/api/q/{asked}")


def test_it_has_a_number_among_devices_from_the_start(week: Kept, tmp_path: Path) -> None:
    """So what you add before joining your other devices keeps its number when you do, and it's another's nowhere."""
    essay = week.ask("/api/c/add", {"title": "essay", "duration_min": 60})["result"]["item"]["id"]
    week.open()
    milk = week.ask("/api/c/add", {"title": "milk", "duration_min": 15})["result"]["item"]["id"]
    assert milk == essay + 1 > EACH
    (tmp_path / "another").mkdir()
    another = Kept(tmp_path / "another")
    assert another.ask("/api/c/add", {"title": "essay", "duration_min": 60})["result"]["item"]["id"] != essay
