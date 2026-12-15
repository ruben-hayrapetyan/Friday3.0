"""Friday on your iPhone through your real iCloud (C145, step 3): the Mac's side is the Mac app's own link
(PhoneLink.app: Mac/tools/PhoneLinkRound with Friday Test's identity and profile) against the screen tests' demo
Friday; the phone is the iPhone app in the simulator "Friday iPhone tests", signed into the same Apple ID as this Mac;
between them, a zone of the test's own in your iCloud's private database, CloudKit's Development environment (your
real data is Production's), deleted at the end. The Mac's day reaches the phone, and a to-do added on the phone is made
on the Mac once.

It uses your iCloud, so it runs only when asked (FRIDAY_ICLOUD_TESTS=1, the release check's Mac half), with Mac/
provision.sh's profiles made and the simulator signed in. Never your Friday, never Friday Test itself."""

import os
import subprocess
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.phone.demo import SCREEN, running, shift_to_screen
from tests.system.test_iphone_app import ROOT, XCODE, ask, device, free_port, simulator_ready, xcode

PROFILE = ROOT / "Mac" / "profiles" / "FridayTest.provisionprofile"

pytestmark = pytest.mark.skipif(
    os.environ.get("FRIDAY_ICLOUD_TESTS") != "1" or not simulator_ready() or not PROFILE.exists(),
    reason="uses your iCloud: FRIDAY_ICLOUD_TESTS=1, with Mac/provision.sh run and the simulator signed in",
)


@pytest.fixture(scope="module")
def link_app(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("linkapp")
    subprocess.run([str(ROOT / "Mac/tools/PhoneLinkRound/PhoneLinkApp.sh"), str(out)], check=True, capture_output=True)
    return out / "PhoneLink.app" / "Contents" / "MacOS" / "phonelink"


def test_the_zone_holds_its_contract_in_your_icloud(link_app: Path) -> None:
    """The contract the stand-in is held to (test_phone_link_e2e.py), in your iCloud: saved again, a record is whole,
    with nothing left of what it had (iCloud kept a field the new version left out, 10 Dec); a deletion marked."""
    zone = f"contract-{uuid.uuid4().hex[:12]}"
    try:
        out = subprocess.run([str(link_app), "--store", "icloud", "--zone", zone, "--contract"],
                             capture_output=True, text=True, timeout=300)  # fmt: skip
    finally:
        subprocess.run([str(link_app), "--store", "icloud", "--zone", zone, "--drop"], capture_output=True, timeout=120)
    assert out.returncode == 0 and "FAILED" not in out.stdout, out.stdout + out.stderr
    # and the zone a phone makes: not there until something's saved (14 Dec); a token from before it was made again:
    # refused, and read from the start (15 Dec)
    assert out.stdout.count("ok: ") == 7


@pytest.fixture(scope="module")
def world(link_app: Path) -> Iterator[tuple[int, str, int]]:
    """The demo Friday and the Mac's link to a zone of the test's own in your iCloud: Friday's port, the zone, shift."""
    friday_port, shift, zone = free_port(), shift_to_screen(), f"e2e-{uuid.uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory() as folder, running(SCREEN[0], friday_port, free_port(), Path(folder), shift,
                                                          ready=True, link=False):  # fmt: skip
        link = subprocess.Popen([str(link_app), "--store", "icloud", "--zone", zone, "--server",
                                 f"http://127.0.0.1:{friday_port}/", "--mac", "demo-mac", "--every", "3"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)  # fmt: skip
        try:
            yield friday_port, zone, shift
        finally:
            link.terminate()
            link.wait(20)
            subprocess.run([str(link_app), "--store", "icloud", "--zone", zone, "--drop"], timeout=120)


def test_productions_schema_takes_every_record_type_and_field_the_link_uses(tmp_path: Path) -> None:
    """CloudKit's Production side takes only the schema deployed to it (14 Dec, the user deployed Snapshot, Command and
    Result in CloudKit Console): the App Store's iPhone app and a release save there, so a type or field the link uses
    that wasn't deployed would be refused on someone's Mac or phone. Checked as your Friday signs for Production, in a
    zone of its own, deleted after."""
    subprocess.run([str(ROOT / "Mac/tools/PhoneLinkRound/PhoneLinkApp.sh"), str(tmp_path), "friday-production"],
                   check=True, capture_output=True)  # fmt: skip
    tool = tmp_path / "PhoneLink.app" / "Contents" / "MacOS" / "phonelink"
    zone = f"schema-{uuid.uuid4().hex[:12]}"
    try:
        out = subprocess.run([str(tool), "--store", "icloud", "--zone", zone, "--schema"], capture_output=True,
                             text=True, timeout=300)  # fmt: skip
    finally:
        subprocess.run([str(tool), "--store", "icloud", "--zone", zone, "--drop"], capture_output=True, timeout=120)
    assert out.returncode == 0 and "FAILED" not in out.stdout, out.stdout + out.stderr
    assert out.stdout.count("ok: ") == 3


def test_the_phone_and_the_mac_link_through_your_icloud(world: tuple[int, str, int], tmp_path: Path) -> None:
    friday_port, zone, shift = world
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
         "-only-testing:FridayPhoneUITests/FridayPhoneICloudTests"],
        env={**os.environ, "DEVELOPER_DIR": XCODE, "TEST_RUNNER_FRIDAY_ZONE": zone,
             "TEST_RUNNER_FRIDAY_SHIFT_MINUTES": str(shift), "TEST_RUNNER_SHOTS": str(shots)},
        capture_output=True, text=True, timeout=1800,
    )  # fmt: skip
    (shots / "icloud-steps.txt").write_text(tested.stdout)
    failed = [line for line in tested.stdout.splitlines() if "error:" in line or "failed" in line.lower()]
    assert tested.returncode == 0, "\n".join(failed[-30:]) or tested.stdout[-3000:]
    titles = [i["title"] for i in ask(friday_port, "items")]  # type: ignore[union-attr]
    assert titles.count("Pick up the dry cleaning") == 1  # made on the Mac, once, from the phone through iCloud
    link = ask(friday_port, "phone_status")["iphone"]  # type: ignore[index]
    assert (link["state"], link["said"]) == ("linked", None)  # Settings → Phone: linked through iCloud
