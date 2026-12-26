"""Friday on your iPhone, end to end on the Mac's side (C94, C143–C145, 9 Dec): a real `fridayd serve`, the stand-in for
iCloud (tests/phone/standin.py) and the Mac app's own link (Mac/Sources/PhoneLink.swift, built as Mac/tools/
PhoneLinkRound) between them, the phone played by this test writing to the stand-in as the iPhone app will write to
iCloud: a change made on the phone is made on the Mac once, answered in Friday's words, and the next snapshot shows it.

Needs the Mac's Swift compiler: run in the release check's Mac half (debian skips it)."""

import base64
import json
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import uvicorn

from tests.phone.demo import LINK_SOURCES, build_link
from tests.phone.standin import Zone, app
from tests.system.test_beat_plan_system import TZ, Friday

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("xcrun"), reason="needs the Mac's Swift")
MAC = Path(__file__).parents[2] / "Mac"
NAME = "test-mac"
Kept = tuple[Zone, int]  # the stand-in's zone, and its port


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def tool(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The link, built from the app's own source."""
    return build_link(tmp_path_factory.mktemp("phonelink") / "phonelink")


@contextmanager
def served(kept: Zone) -> Iterator[int]:
    """The stand-in for iCloud, served from this process so the test reads what the link saved: its port."""
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app(kept), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    try:
        yield port
    finally:
        server.should_exit = True
        thread.join(10)


@pytest.fixture(scope="module")
def zone() -> Iterator[Kept]:
    kept = Zone()
    with served(kept) as port:
        yield kept, port


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("phone-e2e"))
    yield server
    server.stop()


def phone_sends(zone: Kept, name: str, ident: str | None = None, **given: object) -> str:
    """As the iPhone app saves a change you made there."""
    ident = ident or str(uuid.uuid4())
    zone[0].save("Command", f"command/{ident}", {"name": name, "input": json.dumps(given)})
    return ident


def a_round(tool: Path, friday: Friday, zone: Kept) -> str:
    out = subprocess.run(
        [str(tool), "--server", f"http://127.0.0.1:{friday.port}/", "--store", f"http://127.0.0.1:{zone[1]}/",
         "--mac", NAME],
        capture_output=True, text=True, timeout=120, check=True,
    )  # fmt: skip
    return out.stdout


def records(zone: Kept) -> dict[str, dict]:
    return {r["name"]: r for r in zone[0].changes(0)["records"]}


def unpacked(text: str) -> Any:
    """As the phone reads it: deflated (raw), base64."""
    return json.loads(zlib.decompress(base64.b64decode(text), -15))


def snapshot(zone: Kept) -> dict:
    return unpacked(records(zone)[f"snapshot/{NAME}"]["fields"]["body"])


def caught_up(friday: Friday) -> None:
    friday.until(lambda: (s := friday.q("status"))["plan_generation"] is not None
                 and s["plan_generation"] >= s["generation"])  # fmt: skip


def test_a_round_saves_what_the_phone_shows(tool: Path, friday: Friday, zone: Kept) -> None:
    caught_up(friday)
    said = a_round(tool, friday, zone)
    assert "snapshot saved" in said, said
    record = records(zone)[f"snapshot/{NAME}"]
    assert record["type"] == "Snapshot" and record["fields"]["mac"] == NAME and record["fields"]["version"] == "1"
    shown = snapshot(zone)
    assert shown["todos"] == friday.q("items") and shown["badge"] == len(friday.q("status")["decisions"])
    # nothing changed but the time: not saved again, though the link started afresh (as the Mac app does when it
    # opens): it reads what it saved from the zone
    assert "snapshot unchanged" in a_round(tool, friday, zone)


def test_a_change_on_the_phone_is_made_once_answered_and_shown(tool: Path, friday: Friday, zone: Kept) -> None:
    ident = phone_sends(zone, "add", text="Call the bank ~15m")
    assert "1 answered" in a_round(tool, friday, zone)
    found = records(zone)
    assert f"command/{ident}" not in found  # answered, so gone
    result = found[f"result/{ident}"]["fields"]
    assert result["ok"] == "true" and result["command"] == "add" and result["command_id"].isdigit()
    assert [t["title"] for t in friday.q("items")].count("Call the bank") == 1
    caught_up(friday)
    a_round(tool, friday, zone)
    assert "Call the bank" in {t["title"] for t in snapshot(zone)["todos"]}


def test_the_phone_sending_a_change_again_makes_it_once(tool: Path, friday: Friday, zone: Kept) -> None:
    """The phone sent it, heard nothing (it was offline), and sent it again with the same id."""
    ident = phone_sends(zone, "add", text="Water the laundry ~10m")
    a_round(tool, friday, zone)
    phone_sends(zone, "add", ident, text="Water the laundry ~10m")
    a_round(tool, friday, zone)
    assert [t["title"] for t in friday.q("items")].count("Water the laundry") == 1
    assert records(zone)[f"result/{ident}"]["fields"]["ok"] == "true"


def test_what_isnt_the_phones_is_answered_in_words(tool: Path, friday: Friday, zone: Kept) -> None:
    ident = phone_sends(zone, "settings_set", key="llm", value={"provider": "ollama"})
    a_round(tool, friday, zone)
    result = records(zone)[f"result/{ident}"]["fields"]
    assert result["ok"] == "false"
    assert result["message"] == "That's done in Friday on your Mac, not on your phone"
    assert friday.q("settings")["clock"] == "12h"


def test_the_timer_started_on_the_phone_shows_in_the_next_snapshot(tool: Path, friday: Friday, zone: Kept) -> None:
    bank = next(t["id"] for t in friday.q("items") if t["title"] == "Call the bank")
    phone_sends(zone, "start", id=bank)
    a_round(tool, friday, zone)
    a_round(tool, friday, zone)
    assert snapshot(zone)["timer"]["item_id"] == bank
    phone_sends(zone, "stop")
    a_round(tool, friday, zone)
    assert snapshot(zone)["timer"] is None or snapshot(zone)["timer"]["item_id"] is None


def test_the_phones_fixes_to_one_of_two_timers_are_made_on_the_mac_for_that_one(tool: Path, friday: Friday,
                                                                              zone: Kept) -> None:  # fmt: skip
    """16 Dec, the timer sheet's Wrong start time? and Forgot to stop?, from the phone, on one of two timers running as
    equals: started_at and stop name its id and a time, and the other goes on."""
    bank = next(t["id"] for t in friday.q("items") if t["title"] == "Call the bank")
    phone_sends(zone, "add", text="Fold the laundry ~20m")
    a_round(tool, friday, zone)
    laundry = next(t["id"] for t in friday.q("items") if t["title"] == "Fold the laundry")
    before = next(t["done_min"] for t in friday.q("items") if t["id"] == bank)
    local = lambda minutes: (datetime.now(ZoneInfo(TZ)) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M")  # noqa: E731
    phone_sends(zone, "start", id=bank)
    phone_sends(zone, "start", id=laundry, alongside=True)
    a_round(tool, friday, zone)
    started = local(25)
    fixed = phone_sends(zone, "started_at", id=bank, at=started)  # the older one, beside the timer
    a_round(tool, friday, zone)
    assert records(zone)[f"result/{fixed}"]["fields"]["ok"] == "true"
    status = friday.q("status")
    timers = {t["item_id"]: t for t in [status["timer"], *status["alongside"]]}
    assert set(timers) == {bank, laundry}
    assert timers[bank]["started"].startswith(started) and not timers[laundry]["started"].startswith(started)
    stopped = phone_sends(zone, "stop", id=bank, at=local(10))  # forgot to stop it ten minutes ago
    a_round(tool, friday, zone)
    a_round(tool, friday, zone)
    assert records(zone)[f"result/{stopped}"]["fields"]["ok"] == "true"
    status = friday.q("status")
    assert status["timer"]["item_id"] == laundry and status["alongside"] == []  # the other goes on
    assert snapshot(zone)["timer"]["item_id"] == laundry
    after = next(t["done_min"] for t in friday.q("items") if t["id"] == bank)
    assert after - before == 15  # 25 minutes ago to 10 minutes ago
    phone_sends(zone, "stop", id=laundry)
    a_round(tool, friday, zone)


def test_changes_are_made_in_the_order_made(tool: Path, friday: Friday, zone: Kept) -> None:
    first = phone_sends(zone, "add", text="First thing ~10m")
    second = phone_sends(zone, "add", text="Second thing ~10m")
    a_round(tool, friday, zone)
    found = records(zone)
    assert int(found[f"result/{first}"]["fields"]["command_id"]) < int(
        found[f"result/{second}"]["fields"]["command_id"]
    )


def test_the_link_holds_the_zones_contract_on_the_stand_in(tool: Path) -> None:
    """The contract the iCloud zone is held to (test_iphone_icloud.py), held by the stand-in too: what the tests link
    through is what iCloud does. Saved again, a record is whole (iCloud kept a field the new one left out, 10 Dec)."""
    with served(Zone()) as port:
        out = subprocess.run([str(tool), "--store", f"http://127.0.0.1:{port}/", "--contract"],
                             capture_output=True, text=True, timeout=60)  # fmt: skip
    assert out.returncode == 0 and "FAILED" not in out.stdout, out.stdout + out.stderr
    assert out.stdout.count("ok: ") == 5


def test_every_build_of_the_link_compiles_the_same_files() -> None:
    """The demo's and these tests' link (LINK_SOURCES) and the signed one the iCloud tests use (PhoneLinkApp.sh): a
    file the link needs, missing from one, broke it (CloudZone.swift, 10 Dec)."""
    script = (MAC / "tools/PhoneLinkRound/PhoneLinkApp.sh").read_text()
    signed = {f"Sources/{name}" for name in re.findall(r'"\$MAC/Sources/(\w+\.swift)"', script)}
    assert signed | {"tools/PhoneLinkRound/main.swift"} == set(LINK_SOURCES)
    assert all((MAC / source).exists() for source in LINK_SOURCES)
    used = re.findall(r"\b(CloudStore|StandInStore|PhoneLink|LocalFriday|LinkRecord)\b",
                      (MAC / "tools/PhoneLinkRound/main.swift").read_text())  # fmt: skip
    assert "CloudStore" in used and "Sources/CloudZone.swift" in LINK_SOURCES


def test_the_link_says_how_its_going_on_settings_phone(tool: Path, friday: Friday, zone: Kept) -> None:
    """Each round, the link tells the server how it went (phone_link_report, as the Mac's own), and Settings → Phone
    reads it in phone_status: a round that can't reach the zone says why and keeps when one last went through; the
    next that does is linked again."""
    out = a_round(tool, friday, zone)
    assert out.rstrip().endswith(", linked")
    linked = friday.q("phone_status")["iphone"]
    assert (linked["state"], linked["said"]) == ("linked", None) and linked["synced"] == linked["at"]
    gone = subprocess.run(
        [str(tool), "--server", f"http://127.0.0.1:{friday.port}/", "--store", f"http://127.0.0.1:{free_port()}/",
         "--mac", NAME],
        capture_output=True, text=True, timeout=120, check=True,
    )  # fmt: skip
    assert gone.stdout.rstrip().endswith(", The stand-in for iCloud can't be reached.")
    failed = friday.q("phone_status")["iphone"]
    assert (failed["state"], failed["said"]) == ("failed", "The stand-in for iCloud can't be reached.")
    assert failed["synced"] == linked["synced"]  # when one last went through, kept
    a_round(tool, friday, zone)
    assert friday.q("phone_status")["iphone"]["state"] == "linked"


def test_the_mac_app_reports_over_http_and_the_phone_cannot(friday: Friday) -> None:
    """phone_link_report as the Mac app sends it (X-Friday-Client: mac): kept and shown; the same from the phone
    (X-Friday-Client: phone) refused, so a phone can't say its own link is fine."""
    said = "Sign in to iCloud in System Settings on this Mac, with the Apple ID your iPhone uses."
    answer = friday.http.post("/api/c/phone_link_report", json={"state": "unlinked", "said": said},
                              headers={"X-Friday-Client": "mac"})  # fmt: skip
    assert answer.status_code == 200, answer.text
    shown = friday.q("phone_status")["iphone"]
    assert (shown["state"], shown["said"]) == ("unlinked", said)
    refused = friday.http.post("/api/c/phone_link_report", json={"state": "linked"},
                               headers={"X-Friday-Client": "phone"})  # fmt: skip
    assert refused.status_code == 422 and refused.json()["field"] == "command", refused.text
    assert friday.q("phone_status")["iphone"]["state"] == "unlinked"
    assert friday.c("phone_link_report", state="failed", said="This Mac isn't online.") == {"message": "Not linked"}


def page_said(result: dict) -> dict:
    """Each answer's body as the page reads it: it comes as the server wrote it, a text of JSON."""
    said = unpacked(result["message"])
    return {part: [{**one, "body": json.loads(one["body"])} for one in said[part]] for part in ("did", "answers")}


def test_a_page_behind_the_phones_eye_gets_the_macs_own_answers_after_its_change(
    tool: Path, friday: Friday, zone: Kept
) -> None:
    """26 Dec: Projects, Rules, Insights and Settings on the iPhone are the Mac's own pages, asked through iCloud."""
    ask = [{"path": f"/api/q/{path}"} for path in ("settings", "load?weeks=8", "rules", "nothing_like_it")]
    change = {
        "name": "settings_set",
        "input": {"key": "daily_cap", "value": dict.fromkeys(friday.q("settings")["daily_cap"], 5.5)},
    }
    ident = phone_sends(zone, "page", ask=ask, do=[change])
    a_round(tool, friday, zone)
    result = records(zone)[f"result/{ident}"]["fields"]
    said = page_said(result)
    assert result["ok"] == "true" and said["did"][0]["status"] == 200 and said["did"][0]["body"]["command_id"]
    assert [a["status"] for a in said["answers"]] == [200, 200, 200, 404]
    assert [a["body"] for a in said["answers"][:3]] == [
        friday.q("settings"),
        friday.q("load", weeks=8),
        friday.q("rules"),
    ]
    assert set(said["answers"][0]["body"]["daily_cap"].values()) == {5.5}
    assert f"command/{ident}" not in records(zone)

    refused = phone_sends(zone, "page", ask=ask[:1], do=[{"name": "phone_set", "input": {"on": True}}])
    a_round(tool, friday, zone)
    said = page_said(records(zone)[f"result/{refused}"]["fields"])
    assert said["did"][0]["status"] == 422 and said["answers"][0]["status"] == 200
    assert "That's done in Friday on your Mac, not on your phone" in said["did"][0]["body"]["message"]
