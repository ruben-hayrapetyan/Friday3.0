"""The desktop's calendars through the whole of Friday for Linux (tests/features.toml: mac; 22 Dec, the user: "why
don't the linux ppl js sign into google the same way as mac does"): a real `fridayd serve` started as Linux/run.sh
starts it, with its reader beside it. The reader here is a stand-in speaking as Linux/calendars.py does, run by
Python as Friday runs it; the real one, on a real desktop's calendars, is tests/linux/calendars.sh.

Friday starts it once it answers, its events come onto the plan, an event made here for one of its calendars goes to
it and is answered, and it ends with Friday, stopped or killed."""

import contextlib
import json
import os
import signal
import sys
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.system.test_beat_plan_system import TZ, Friday

READER = """
import json, os, sys, time, urllib.request
from datetime import datetime, timedelta
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
def friday(verb, body=None):
    data = json.dumps(body).encode() if body is not None else None
    asked = urllib.request.Request(f"http://127.0.0.1:{args['--port']}/api/{'q' if body is None else 'c'}/{verb}", data,
                                   {"Content-Type": "application/json", "X-Friday-Client": "linux"})
    return json.loads(urllib.request.urlopen(asked, timeout=30).read())
open(args["--state"], "w").write(str(os.getpid()))
now = datetime.now().astimezone().replace(microsecond=0)
work = {"id": "work", "name": "Work", "account": "me@example.com", "type": "caldav", "writable": True}
start = now + timedelta(days=1)
review = {"id": "review@1", "calendar": "work", "title": "Design review", "start": start.isoformat(),
          "end": (start + timedelta(hours=1)).isoformat()}
friday("mac_sync", {"calendars": [work], "events": [review], "since": (now - timedelta(days=1)).isoformat(),
                    "until": (now + timedelta(days=364)).isoformat()})
print("reading", flush=True)
while True:
    for job in friday("mac_writes"):
        event = {"id": f"made-{job['id']}@2", "calendar": "work", "title": job["title"], "start": job["start"],
                 "end": job["end"]}
        friday("mac_written", {"id": job["id"], "ok": True, "event": event})
    time.sleep(0.5)
"""


@pytest.fixture
def friday(tmp_path: Path) -> Iterator[Friday]:
    version = tmp_path / "friday-app" / "versions" / "9.0.0"
    version.mkdir(parents=True)
    (tmp_path / "friday-app" / "current").symlink_to("versions/9.0.0")
    (version / "calendars.py").write_text(READER)
    with pytest.MonkeyPatch.context() as env:
        env.setenv("FRIDAY_APP_HOST", "linux")
        env.setenv("FRIDAY_APP_PATH", str(tmp_path / "friday-app"))
        env.setenv("FRIDAY_SYSTEM_PYTHON", sys.executable)
        friday = Friday(tmp_path)
    yield friday
    if friday.process.poll() is None:
        friday.stop()


def tomorrow() -> str:
    return (datetime.now(ZoneInfo(TZ)) + timedelta(days=1)).date().isoformat()


def reader(friday: Friday) -> int:
    kept = friday.folder / "data" / "linux-calendars.json"
    friday.until(lambda: kept.exists() and kept.read_text())
    return int(kept.read_text())


def ended(pid: int) -> bool:
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def test_the_desktops_events_come_in_and_fridays_go_out(friday: Friday) -> None:
    friday.until(lambda: friday.q("status")["desktop_calendars"] == "reading")
    (work,) = friday.q("mac_calendars")
    assert (work["name"], work["account"], work["on"]) == ("Work", "me@example.com", True)

    friday.until(lambda: "Design review" in json.dumps(friday.q("plan")))
    made = friday.c("add", title="Dentist", when="fixed", start=f"{tomorrow()}T18:00", end=f"{tomorrow()}T19:00",
                    calendar="work")["item"]  # fmt: skip
    friday.until(lambda: friday.q("mac_writes") == [])  # made there, and answered
    assert friday.q("item", id=made["id"])["item"]["calendar"] == "Work"


@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGKILL])
def test_it_ends_with_friday(friday: Friday, how: signal.Signals) -> None:
    pid = reader(friday)
    friday.process.send_signal(how)
    friday.process.wait(timeout=30)
    if how == signal.SIGKILL:  # the stand-in doesn't look (the real reader does: tests/server/test_desktop_calendars)
        with contextlib.suppress(ProcessLookupError):  # ended already, had it just asked a Friday no longer there
            os.kill(pid, signal.SIGKILL)
    assert ended(pid)
