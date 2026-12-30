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


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> tuple[str, Path]:
    """The simulator, booted, and the app with its screen tests built once: its id and the test run's file."""
    udid = device()
    xcode("xcrun", "simctl", "boot", udid, capture_output=True)
    xcode("xcrun", "simctl", "bootstatus", udid, "-b", capture_output=True, check=True)
    folder = tmp_path_factory.mktemp("dd")
    built = xcode(str(ROOT / "iPhone" / "build.sh"), str(folder), capture_output=True)
    assert built.returncode == 0, built.stderr[-3000:]
    return udid, next((folder / "Build" / "Products").glob("*.xctestrun"))


def screen_tests(app: tuple[str, Path], world: tuple[int, int, Zone, int], only: str, shots: Path) -> None:
    """The screen tests named (`only`: a class), against the world; each step they took kept in `shots`."""
    (udid, run), (_, standin_port, _, shift) = app, world
    tested = subprocess.run(
        ["xcodebuild", "test-without-building", "-xctestrun", str(run), "-destination", f"id={udid}",
         f"-only-testing:FridayPhoneUITests/{only}"],
        env={**os.environ, "DEVELOPER_DIR": XCODE, "TEST_RUNNER_FRIDAY_STANDIN": f"http://127.0.0.1:{standin_port}/",
             "TEST_RUNNER_FRIDAY_SHIFT_MINUTES": str(shift), "TEST_RUNNER_SHOTS": str(shots)},
        capture_output=True, text=True, timeout=1800,
    )  # fmt: skip
    (shots / f"steps-{only}.txt").write_text(tested.stdout)  # each step the screen tests took, timed
    failed = [line for line in tested.stdout.splitlines() if "error:" in line or "failed" in line.lower()]
    assert tested.returncode == 0, "\n".join(failed[-30:]) or tested.stdout[-3000:]


@pytest.fixture(scope="module")
def shots(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = Path(os.environ.get("SHOTS") or tmp_path_factory.mktemp("shots"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


World = tuple[int, int, Zone, int]


def test_the_iphone_app_shows_your_macs_plan_and_its_changes_are_made_once(world: World, app: tuple[str, Path],
                                                                          shots: Path) -> None:  # fmt: skip
    friday_port, _, zone, _ = world
    # work that will be late, so the Inbox asks: a paper due tomorrow morning far bigger than the evening left
    ask(friday_port, "add", {"title": "Seminar paper", "duration_min": 1800, "due": "2026-11-13T09:00",
                             "firmness": "hard"})  # fmt: skip
    # a flight in April on the Mac's calendar, past Friday's twelve weeks: the Mac app reads a year (11 Dec: "events far
    # into the future don't show up")
    home = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}
    flight = {"id": "f1", "calendar": "home", "title": "Flight to Denver", "start": "2027-04-16T08:00:00-04:00",
              "end": "2027-04-16T11:30:00-04:00", "location": "ITH"}  # fmt: skip
    # and a club on Tuesdays and Thursdays since September: drawn on the phone from its rule past the Mac's year
    club = [{"id": f"club@{n}", "calendar": "home", "title": "Climbing Club", "start": f"2027-06-0{n}T19:00:00-04:00",
             "end": f"2027-06-0{n}T21:00:00-04:00", "series": "club", "rule": "FREQ=WEEKLY;BYDAY=TU,TH",
             "series_start": "2026-09-01T19:00:00-04:00"} for n in (1, 3)]  # fmt: skip
    ask(friday_port, "mac_sync", {"calendars": [home], "events": [flight, *club], "since": "2026-11-11T00:00:00-05:00",
                                  "until": "2027-11-12T00:00:00-05:00"})  # fmt: skip

    def ready(s: dict) -> bool:  # the Inbox asks; the flight and the club have reached the phone
        asks = any("Seminar paper" in json.dumps(d) for d in s.get("decisions", []))
        flies = any(e["title"] == "Flight to Denver" for e in s.get("ahead", []))
        return asks and flies and any(r["title"] == "Climbing Club" for r in s.get("repeats", []))

    until(lambda: ready(phone_shows(zone)))
    screen_tests(app, world, "FridayPhoneUITests", shots)
    # the day scrolls wherever a swipe starts, a block too (12 Dec: "the scrolling is a little buggy"); on the sample
    screen_tests(app, world, "FridayPhoneScrollTests", shots)
    # the screens' slips the review before the App Store found (13 Dec); on the sample
    screen_tests(app, world, "FridayPhoneScreenTests", shots)
    # what the phone changed, made on the Mac once
    titles = [i["title"] for i in ask(friday_port, "items")]  # type: ignore[union-attr]
    assert titles.count("Buy oat milk") == 1
    events = [f for f in ask_plan(friday_port)["fixed"] if f["title"] == "Study group"]
    assert len(events) == 1 and events[0]["when"] == "fixed"  # the calendar's + made an event, once
    status = ask(friday_port, "status")
    assert not any("Seminar paper" in json.dumps(d) for d in status["decisions"])  # type: ignore[index]
    assert status["timer"] is None or status["timer"]["item_id"] is None  # type: ignore[index]
    expected = {"1-calendar", "2-list", "3-todo", "3b-event", "3c-show", "4-search", "4b-todo-card", "5-inbox",
                "6-timing", "7-no-mac", "7b-sample", "7c-looking", "8-todo-by-tag", "8-two-days", "8-month", "8b-ahead",
                "8c-repeat"}  # fmt: skip
    assert {p.stem for p in shots.glob("*.png")} >= expected


def test_what_you_did_shows_beside_what_youre_timing(world: tuple[int, int, Zone, int], app: tuple[str, Path],
                                                     shots: Path) -> None:  # fmt: skip
    """11 Dec, the user: "i'm timing laundry now and i did some chem prep, then got breakfast, then did more chem prep
    but none of that shows cuz the current timinig is overshadowwing all of that". Alex's Friday times two things since
    lunchtime, with a sitting logged and lunch eaten in those hours; the phone shows each beside the timers. The timers
    are equals (16 Dec): halves of the Now bar and columns of its sheet, then thirds and rows with a third, and the
    oldest is paused from its own row."""
    friday_port, _, zone, _ = world
    items = ask(friday_port, "items")
    # the phone times Seminar paper (made by the first run: a paper, so an Assignment) alongside from its card: the
    # three timed here are others
    seminar = next(i["id"] for i in items if i["title"] == "Seminar paper")  # type: ignore[union-attr,index]
    work = [i for i in items if i["preset"] == "Assignment" and i["status"] == "todo" and i["id"] != seminar]  # type: ignore[union-attr,index]
    main, along, did = work[0]["id"], work[1]["id"], work[2]["id"]
    # a sitting timed 12:15–12:45 (timed: the calendar draws what you timed, not work logged afterwards)
    ask(friday_port, "start", {"id": did})
    ask(friday_port, "started_at", {"id": did, "at": "2026-11-12T12:15"})
    ask(friday_port, "stop", {})
    timed = next(x for x in ask_plan(friday_port)["sessions"] if x["item_id"] == did)
    ask(friday_port, "sitting_edit", {"id": did, "start": timed["start"], "end": timed["end"],
                                      "new_start": "2026-11-12T12:15", "new_end": "2026-11-12T12:45"})  # fmt: skip
    # timing one since noon, and another alongside it since 1pm: the Mac's status has the newer as its timer, the
    # first alongside it; the phone shows them as equals, oldest first
    ask(friday_port, "start", {"id": main})
    ask(friday_port, "started_at", {"id": main, "at": "2026-11-12T12:00"})
    ask(friday_port, "start", {"id": along, "alongside": True})
    ask(friday_port, "started_at", {"id": along, "at": "2026-11-12T13:00"})
    # a calendar of the Mac's that takes changes, for Study group to move to
    home = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}
    ask(friday_port, "mac_sync", {"calendars": [home], "events": [], "since": "2026-11-01T00:00:00-04:00",
                                  "until": "2026-12-31T00:00:00-05:00"})  # fmt: skip
    ask(friday_port, "settings_set", {"key": "meal_tracking", "value": {"on": True}})
    ask(friday_port, "settings_set", {"key": "sleep_tracking", "value": {"on": True}})  # the Meals & sleep tab's
    ask(friday_port, "meal_log", {"kind": "lunch", "start": "2026-11-12T12:50", "end": "2026-11-12T13:20"})
    until(lambda: (lambda s: len(s.get("alongside", [])) == 1 and s.get("meals", {}).get("days")
                   and s.get("plan", {}).get("sessions")
                   and any(t["name"] == "Home" for t in s.get("calendar_targets", []))
                   and (s.get("sleep") or {}).get("on"))(phone_shows(zone)))  # fmt: skip
    length = lambda: next(i["duration_min"] for i in ask(friday_port, "items") if i["id"] == seminar)  # type: ignore[index]  # noqa: E731
    long = length()
    screen_tests(app, world, "FridayPhoneDidTests", shots)
    # Seminar paper timed alongside from its card (three at once), then the first (noon's) paused from its row in the
    # sheet: Seminar paper is the Mac's timer and 1pm's goes on beside it; each once (the phone's last taps on their way
    # to the Mac as its screens end)
    timing = lambda: (ask(friday_port, "status")["timer"]["item_id"],  # type: ignore[index]  # noqa: E731
                      [t["item_id"] for t in ask(friday_port, "status")["alongside"]])  # type: ignore[index]  # fmt: skip
    try:
        until(lambda: timing() == (seminar, [along]), seconds=60)
    except AssertionError:
        said = [(r["fields"].get("command"), r["fields"].get("ok"), r["fields"].get("message"))
                for r in zone.records.values() if r["type"] == "Result"]  # fmt: skip
        waiting = [r["fields"].get("name") for r in zone.records.values() if r["type"] == "Command"]
        raise AssertionError(f"timing {timing()}: wanted Seminar paper ({seminar}) with {along} beside it, {main} "
                             f"stopped; the Mac said {said}; still waiting: {waiting}") from None  # fmt: skip
    # a snack eaten and a nap taken from the Meals & sleep tab, each on the Mac once
    days = ask(friday_port, "meals")["days"]  # type: ignore[index]
    snacks = [m for d in days for m in d["meals"] if m["kind"] == "snack"]
    assert len(snacks) == 1 and snacks[0]["end"] is not None
    assert len(ask(friday_port, "sleep")["naps"]) == 1  # type: ignore[index]
    # skipped, its place, moved, longer and locked from the phone, each on the Mac
    advising = lambda: next(f for f in ask_plan(friday_port)["fixed"] if f["title"] == "Advising appointment")  # noqa: E731
    until(lambda: (advising()["left_out"], advising()["location"]) == ("skipped", "Day Hall 360"))
    # dragged, its start dragged later (both pinned where let go, which Friday keeps if it can, as the Mac's drag), then
    # locked from its card: on the Mac, locked, and no pin of it left that isn't
    paper = lambda: [(b["start"][11:], b["pinned"]) for b in ask_plan(friday_port)["blocks"]  # noqa: E731
                     if b["title"] == "Seminar paper" and b.get("pinned")]  # fmt: skip
    try:
        until(lambda: (lambda p: bool(p) and all(kind == "locked" for _, kind in p))(paper()))
    except AssertionError:
        raise AssertionError(f"Seminar paper's pinned blocks on the Mac: {paper()}") from None
    # its edge dragged, the work is that much shorter on the Mac too (23 Dec, the audit: the length stayed, and the next
    # plan put it back)
    assert length() < long
    # moved on the Mac, once, from the phone's Calendar row (the plan made again after it)
    until(lambda: [f["calendar"] for f in ask_plan(friday_port)["fixed"] if f["title"] == "Study group"] == ["Home"])
    taken = {"9-did", "9-now", "9-card", "9-calendars", "9-moved", "10-meals-sleep", "11-not-going", "11-moved",
             "11-handles", "11-locked", "11-new-at"}  # fmt: skip
    assert {p.stem for p in shots.glob("*.png")} >= taken


def test_the_macs_settings_are_behind_the_phones_eye(world: World, app: tuple[str, Path], shots: Path) -> None:
    """26 Dec, the user, of Settings: "Behind the eye, top left. don't show this without a mac"; 28 Dec, of Projects,
    Rules and Insights: "why are [they] even on phone". It opens as on the Mac, and a change made there is the Mac's,
    but for the look, the phone's own (29 Dec: "the iphone visual customization should be seperate from the macs")."""
    friday_port, *_ = world
    looks = ask(friday_port, "settings")["look"]  # type: ignore[index,call-overload]
    screen_tests(app, world, "FridayPhonePagesTests", shots)
    assert ask(friday_port, "settings")["look"] == looks  # type: ignore[index,call-overload]
    assert ask(friday_port, "settings")["clock"] == "24h"  # type: ignore[index,call-overload]
    assert {p.stem for p in shots.glob("*.png")} >= {"9-eye", "9-settings", "9b-clock", "9c-dark", "9d-dark-calendar"}
