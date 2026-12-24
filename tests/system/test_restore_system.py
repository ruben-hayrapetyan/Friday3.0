"""Going back to a backup (tests/features.toml: backups), the whole pipeline (24 Dec, the user's answer): a real
`fridayd serve` with its planner, its jobs and its placer running, a window listening to its live updates, and changes
coming in from other windows all the while. After it, all of Friday is as in the backup, planned again from there, and
as it is today after coming back."""

import json
import shutil
import sqlite3
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.system.test_beat_plan_system import Friday

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("restore"))
    server.c(
        "settings_set", key="sleep", value=dict.fromkeys(DAYS, {"bedtime": "23:30", "wake": "07:30", "margin_min": 60})
    )
    yield server
    server.stop()


def titles(friday: Friday) -> list[str]:
    return sorted(i["title"] for i in friday.q("items"))


def planned(friday: Friday) -> set[str]:
    return {b["title"] for b in friday.q("plan")["blocks"] if b.get("item_id")}


def settled(friday: Friday) -> bool:
    """The plan has seen everything there is."""
    status = friday.q("status")
    return status["plan_generation"] is not None and status["plan_generation"] >= status["generation"]


class Window:
    """Another window: what the server tells it, live."""

    def __init__(self, friday: Friday) -> None:
        self.told: list[tuple[str, Any]] = []
        self.http = httpx.Client(base_url=str(friday.http.base_url), timeout=None)
        self.thread = threading.Thread(target=self.listen, daemon=True)
        self.thread.start()

    def listen(self) -> None:
        try:
            with self.http.stream("GET", "/events") as stream:
                event = ""
                for line in stream.iter_lines():
                    if line.startswith("event:"):
                        event = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        self.told.append((event, json.loads(line.split(":", 1)[1] or "null")))
        except httpx.HTTPError:
            pass  # closed


def soon(days: int) -> str:
    return (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%dT17:00")


def test_there_and_back_with_everything_running(friday: Friday) -> None:
    essay = friday.c("add", title="Essay", due=soon(5), duration_min=90)["item"]["id"]
    # the night's pass, due at the first start, makes the backup; here one made now stands for it
    friday.until(lambda: friday.q("backups")["backups"] or friday.q("status")["ready"])
    data = friday.folder / "data"
    (data / "backups").mkdir(exist_ok=True)
    for old in (data / "backups").glob("friday-*.db"):
        old.unlink()
    friday.until(lambda: settled(friday) and "Essay" in planned(friday))
    whole = friday.http.get("/api/backup").content
    file = f"friday-{datetime.now():%Y-%m-%d}.db"
    (data / "backups" / file).write_bytes(whole)
    assert [b["file"] for b in friday.q("backups")["backups"]] == [file]

    gone = [friday.c("add", title=f"Since {n}", due=soon(4), duration_min=30)["item"]["id"] for n in range(3)]
    friday.c("done", id=essay)
    look = friday.q("backup_look", file=file)
    assert look["said"] == "What you did since then goes: 3 to-dos added, 1 ticked off."
    friday.until(lambda: settled(friday) and "Since 1" in planned(friday))
    before = friday.q("status")

    window, stop, sent = Window(friday), threading.Event(), []

    def another_window() -> None:
        """Changes all the while: each is wholly before the restore, and goes with it, or wholly after, and stays."""
        with httpx.Client(base_url=str(friday.http.base_url), timeout=60) as http:
            n = 0
            while not stop.is_set():
                n += 1
                out = http.post("/api/c/add", json={"title": f"Meanwhile {n}"})
                sent.append((out.status_code, out.json()))
                time.sleep(0.05)

    busy = threading.Thread(target=another_window)
    busy.start()
    time.sleep(0.5)
    out = friday.c("backup_restore", file=file)
    after_restore = len(sent)
    time.sleep(0.5)
    stop.set()
    busy.join(60)

    assert all(status == 200 for status, _ in sent), [s for s in sent if s[0] != 200][:2]
    assert out["message"].startswith("Friday is as it was today") or "last night" in out["message"]
    now = titles(friday)
    assert "Essay" in now and not [t for t in now if t.startswith("Since")]
    numbers = [answer["result"]["item"]["id"] for _, answer in sent]
    assert len(set(numbers) | set(gone)) == len(numbers) + len(gone)  # none given twice, before or after
    assert [t for t in now if t.startswith("Meanwhile")] and after_restore
    assert friday.q("status")["generation"] > before["generation"]
    assert ("items.changed", {"command": "backup_restore"}) in window.told

    # planned again, from what there is now
    friday.until(lambda: settled(friday) and "Essay" in planned(friday))
    assert not [t for t in planned(friday) if t.startswith("Since")]
    assert friday.q("status")["plan_id"] > before["plan_id"] and friday.q("status")["problems"] == []

    # and today again
    friday.c("backup_restore", file=out["come_back"])
    now = titles(friday)
    assert [t for t in now if t.startswith("Since")] == ["Since 0", "Since 1", "Since 2"] and "Essay" not in now
    friday.until(lambda: settled(friday) and "Since 1" in planned(friday))
    db = sqlite3.connect(data / "friday.db")
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    db.close()
    assert [p.name for p in (data / "backups").iterdir() if "restoring" in p.name or ".part" in p.name] == []


def test_a_downloaded_one_through_the_page_and_a_damaged_one_refused(friday: Friday) -> None:
    whole = friday.http.get("/api/backup").content
    friday.c("add", title="After the download")
    half = friday.http.post("/api/backup", content=whole[: len(whole) // 2]).json()["file"]
    refused = friday.http.post("/api/c/backup_restore", json={"file": half})
    assert refused.status_code == 422 and "damaged" in refused.json()["message"]
    assert "After the download" in titles(friday)
    file = friday.http.post("/api/backup", content=whole).json()["file"]
    friday.c("backup_restore", file=file)
    assert "After the download" not in titles(friday)


def test_friday_starts_again_as_it_was_left(friday: Friday, tmp_path: Path) -> None:
    """What's on the disk is the whole of it: a copy taken with the server running opens, checked."""
    friday.c("add", title="After it all")
    copy = tmp_path / "friday.db"
    for part in ("", "-wal", "-shm"):
        if (found := friday.folder / "data" / f"friday.db{part}").exists():
            shutil.copyfile(found, f"{copy}{part}")
    db = sqlite3.connect(copy)
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("SELECT count(*) FROM items WHERE title = 'After it all'").fetchone()[0] == 1
    db.close()
