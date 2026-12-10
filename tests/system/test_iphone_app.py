"""Friday on your iPhone, the whole way (C94, C143–C145, step 2): the iPhone app in the simulator, its screens driven
by its UI tests (iPhone/UITests), against the screen tests' Friday (Alex's Thursday at 2pm: tests/phone/demo.py
--screen) through the stand-in for iCloud and the Mac app's own link. The phone shows what the Mac plans; what it
changes, the Mac makes once, and the phone then shows as the Mac made it.

Needs this Mac's Xcode, an iOS simulator and xcodegen: run in the release check's Mac half (debian skips it). Its
screenshots are kept in SHOTS when that's set, for looking at."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.phone.demo import SCREEN, running, shift_to_screen
from tests.phone.standin import Zone

ROOT = Path(__file__).parents[2]
XCODE = "/Applications/Xcode.app/Contents/Developer"
DEVICE = "Friday iPhone tests"  # its own simulator: never the one you look at by hand (iPhone/run.sh's)


def simulator_ready() -> bool:
    if sys.platform != "darwin" or not Path(XCODE).exists() or not shutil.which("xcodegen"):
        return False
    found = subprocess.run(["xcrun", "simctl", "list", "runtimes", "available"], capture_output=True, text=True,
                           env={**os.environ, "DEVELOPER_DIR": XCODE})  # fmt: skip
    return "iOS" in found.stdout


pytestmark = pytest.mark.skipif(not simulator_ready(), reason="needs Xcode, an iOS simulator and xcodegen")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def xcode(*command: str, **kw: object) -> subprocess.CompletedProcess:
    return subprocess.run(list(command), env={**os.environ, "DEVELOPER_DIR": XCODE}, text=True, **kw)  # type: ignore[call-overload]


def device() -> str:
    """The simulator the tests use, made once: an iPhone 17 on the newest iOS."""
    listed = xcode("xcrun", "simctl", "list", "devices", "available", "-j", capture_output=True, check=True).stdout
    for devices in json.loads(listed)["devices"].values():
        for d in devices:
            if d["name"] == DEVICE:
                return d["udid"]
    runtimes = json.loads(xcode("xcrun", "simctl", "list", "runtimes", "available", "-j", capture_output=True,
                                check=True).stdout)["runtimes"]  # fmt: skip
    ios = [r["identifier"] for r in runtimes if r["platform"] == "iOS" and "iPhone" not in r["identifier"]]  # general
    made = xcode("xcrun", "simctl", "create", DEVICE, "com.apple.CoreSimulator.SimDeviceType.iPhone-17", ios[-1],
                 capture_output=True, check=True)  # fmt: skip
    return made.stdout.strip()


def ask(port: int, verb: str, body: dict | None = None) -> object:
    """Friday on the Mac, as you'd ask it: a GET query, or a command of yours (not the phone's)."""
    url = f"http://127.0.0.1:{port}/api/{'c' if body is not None else 'q'}/{verb}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={"content-type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as answer:
        return json.loads(answer.read())


def ask_plan(port: int) -> dict:
    """The Plan page's week from Alex's Thursday, as its calendar reads it."""
    url = f"http://127.0.0.1:{port}/api/q/plan?start=2026-11-12T04:00&end=2026-11-19T04:00&with_hidden=true"
    with urllib.request.urlopen(url, timeout=120) as answer:
        return json.loads(answer.read())


def phone_shows(zone: Zone) -> dict:
    import base64
    import zlib

    found = [r for r in zone.changes(0)["records"] if r["type"] == "Snapshot"]
    return json.loads(zlib.decompress(base64.b64decode(found[-1]["fields"]["body"]), -15)) if found else {}


@pytest.fixture(scope="module")
def world() -> Iterator[tuple[int, int, Zone, int]]:
    """The screen tests' Friday, the stand-in and the Mac's link: Friday's port, the stand-in's, its zone, the shift."""
    friday_port, standin_port, shift = free_port(), free_port(), shift_to_screen()
    with tempfile.TemporaryDirectory() as folder, running(SCREEN[0], friday_port, standin_port, Path(folder), shift,
                                                          ready=True) as zone:  # fmt: skip
        yield friday_port, standin_port, zone, shift


def until(check: object, seconds: float = 180) -> None:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():  # type: ignore[operator]
            return
        time.sleep(1)
    raise AssertionError("not in time")


def test_the_iphone_app_shows_your_macs_plan_and_its_changes_are_made_once(world: tuple[int, int, Zone, int],
                                                                          tmp_path: Path) -> None:  # fmt: skip
    friday_port, standin_port, zone, shift = world
    # work that will be late, so the Inbox asks: a paper due tomorrow morning far bigger than the evening left
    ask(friday_port, "add", {"title": "Seminar paper", "duration_min": 1800, "due": "2026-11-13T09:00",
                             "firmness": "hard"})  # fmt: skip
    until(lambda: any("Seminar paper" in json.dumps(d) for d in phone_shows(zone).get("decisions", [])))
    udid = device()
    xcode("xcrun", "simctl", "boot", udid, capture_output=True)
    xcode("xcrun", "simctl", "bootstatus", udid, "-b", capture_output=True, check=True)
    built = xcode(str(ROOT / "iPhone" / "build.sh"), str(tmp_path / "dd"), capture_output=True)
    assert built.returncode == 0, built.stderr[-3000:]
    run = next((tmp_path / "dd" / "Build" / "Products").glob("*.xctestrun"))
    shots = Path(os.environ.get("SHOTS") or tmp_path / "shots")
    shots.mkdir(parents=True, exist_ok=True)
    tested = subprocess.run(
        ["xcodebuild", "test-without-building", "-xctestrun", str(run), "-destination", f"id={udid}",
         "-only-testing:FridayPhoneUITests/FridayPhoneUITests",
         "-resultBundlePath", str(tmp_path / "results.xcresult")],
        env={**os.environ, "DEVELOPER_DIR": XCODE, "TEST_RUNNER_FRIDAY_STANDIN": f"http://127.0.0.1:{standin_port}/",
             "TEST_RUNNER_FRIDAY_SHIFT_MINUTES": str(shift), "TEST_RUNNER_SHOTS": str(shots)},
        capture_output=True, text=True, timeout=1800,
    )  # fmt: skip
    (shots / "steps.txt").write_text(tested.stdout)  # each step the screen tests took, timed
    failed = [line for line in tested.stdout.splitlines() if "error:" in line or "failed" in line.lower()]
    assert tested.returncode == 0, "\n".join(failed[-30:]) or tested.stdout[-3000:]
    # what the phone changed, made on the Mac once
    titles = [i["title"] for i in ask(friday_port, "items")]  # type: ignore[union-attr]
    assert titles.count("Buy oat milk") == 1
    events = [f for f in ask_plan(friday_port)["fixed"] if f["title"] == "Study group"]
    assert len(events) == 1 and events[0]["when"] == "fixed"  # the calendar's + made an event, once
    status = ask(friday_port, "status")
    assert not any("Seminar paper" in json.dumps(d) for d in status["decisions"])  # type: ignore[index]
    assert status["timer"] is None or status["timer"]["item_id"] is None  # type: ignore[index]
    assert {p.stem for p in shots.glob("*.png")} >= {"1-calendar", "2-list", "3-todo", "3b-event", "3c-show",
                                                     "4-search", "5-inbox", "6-timing", "7-no-mac"}  # fmt: skip
