"""The copies of Friday macOS knows (scripts/mac_apps.py): read from `lsregister -dump`, and the ones to forget (2 Dec,
the user: "the shortcuts and siri doesn't work at all": macOS knew 55 copies of Friday and Friday Test, test downloads
and build folders among them, and took Friday Test's Siri and Shortcuts actions from a stale one)."""

import plistlib
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scripts.mac_apps import FRIDAY_IDS, LSREGISTER, forget, fridays, inside, others, parse, registered

DUMP = """--------------------------------------------------------------------------------
bundle id:                  37836
path:                       /Applications/Friday.app (0x9dcc)
name:                       Friday
identifier:                 com.rubenhayrapetyan.friday.web
--------------------------------------------------------------------------------
bundle id:                  1
path:                       /private/var/folders/x/T/pytest-of-me/pytest-7/mac0/Downloads/Friday.app (0x8ef4)
identifier:                 com.rubenhayrapetyan.friday.web
--------------------------------------------------------------------------------
path:                       /System/Library/Something.bundle (0x10)
--------------------------------------------------------------------------------
path:                       /Users/me/Code/Friday3.0-breaks/Mac/build/Friday Test.app (0x9dd8)
identifier:                 com.rubenhayrapetyan.friday.test
--------------------------------------------------------------------------------
path:                       /Users/me/Code/Friday3.0-projects-v2/Mac/build/Friday Test.app (0x8368)
identifier:                 com.rubenhayrapetyan.friday.test
--------------------------------------------------------------------------------
path:                       /Applications/Notes.app (0x20)
identifier:                 com.apple.Notes
"""


def test_reads_each_app_and_its_path_without_the_record_number() -> None:
    assert parse(DUMP) == [
        ("com.rubenhayrapetyan.friday.web", "/Applications/Friday.app"),
        ("com.rubenhayrapetyan.friday.web", "/private/var/folders/x/T/pytest-of-me/pytest-7/mac0/Downloads/Friday.app"),
        ("com.rubenhayrapetyan.friday.test", "/Users/me/Code/Friday3.0-breaks/Mac/build/Friday Test.app"),
        ("com.rubenhayrapetyan.friday.test", "/Users/me/Code/Friday3.0-projects-v2/Mac/build/Friday Test.app"),
        ("com.apple.Notes", "/Applications/Notes.app"),
    ]


def test_a_path_with_no_identifier_isnt_given_the_next_ones() -> None:
    assert ("com.rubenhayrapetyan.friday.test", "/System/Library/Something.bundle") not in parse(DUMP)


def test_only_fridays_are_listed() -> None:
    assert {i for i, _ in fridays(parse(DUMP))} <= set(FRIDAY_IDS)


def test_keep_only_forgets_every_other_copy_of_that_app_and_nothing_else() -> None:
    entries = parse(DUMP)
    keep = "/Users/me/Code/Friday3.0-breaks/Mac/build/Friday Test.app"
    assert others(entries, "com.rubenhayrapetyan.friday.test", keep) == [
        "/Users/me/Code/Friday3.0-projects-v2/Mac/build/Friday Test.app"
    ]
    assert others(entries, "com.rubenhayrapetyan.friday.web", "/Applications/Friday.app") == [
        "/private/var/folders/x/T/pytest-of-me/pytest-7/mac0/Downloads/Friday.app"
    ]


def test_forget_under_a_folder_takes_only_the_copies_inside_it(tmp_path: Path) -> None:
    inner = tmp_path / "pytest-7" / "mac0" / "Downloads" / "Friday.app"
    web = "com.rubenhayrapetyan.friday.web"
    entries = [(web, str(inner)), (web, "/Applications/Friday.app"), (web, str(tmp_path) + "-other/Friday.app")]
    assert inside(entries, str(tmp_path)) == [str(inner)]


def make_app(folder: Path, bundle_id: str) -> Path:
    app = folder / "Probe.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "MacOS" / "Probe").write_text("#!/bin/sh\n")
    (app / "Contents" / "MacOS" / "Probe").chmod(0o755)
    info = {"CFBundleIdentifier": bundle_id, "CFBundleName": "Probe", "CFBundleExecutable": "Probe",
            "CFBundlePackageType": "APPL"}  # fmt: skip
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(info))
    return app


@pytest.mark.skipif(sys.platform != "darwin" or not Path(LSREGISTER).exists(), reason="macOS's app list")
def test_on_this_mac_a_copy_registered_then_forgotten_is_gone_from_the_list(tmp_path: Path) -> None:
    """A real round trip, with an app of its own (never one of Friday's ids, so your Friday is never touched)."""
    probe = "com.rubenhayrapetyan.mac-apps-test"
    app = make_app(tmp_path, probe)
    subprocess.run([LSREGISTER, "-f", str(app)], check=True, capture_output=True)
    for _ in range(20):
        if any(i == probe for i, _ in registered()):
            break
        time.sleep(0.25)
    assert inside(registered(), str(tmp_path), ids=(probe,)), "registered"
    forget(inside(registered(), str(tmp_path), ids=(probe,)))
    for _ in range(20):
        if not inside(registered(), str(tmp_path), ids=(probe,)):
            break
        time.sleep(0.25)
    assert inside(registered(), str(tmp_path), ids=(probe,)) == []


def test_forgetting_a_copy_registers_again_the_copies_of_that_app_still_there(tmp_path: Path) -> None:
    """macOS drops an app's Siri and Shortcuts actions when any copy of it goes: the copy kept is registered again
    (2 Dec: Friday's actions were gone 28 hours after a test's copy went, and each time a copy was forgotten here)."""
    kept = tmp_path / "Friday.app"
    kept.mkdir()
    other_app = tmp_path / "Notes.app"
    other_app.mkdir()
    stale = "/private/var/folders/x/T/pytest-7/Friday.app"
    web = "com.rubenhayrapetyan.friday.web"
    entries = [(web, str(kept)), (web, stale), (web, "/nowhere/Friday.app"), ("com.apple.Notes", str(other_app))]
    calls: list[tuple[str, ...]] = []
    forget([stale], run=lambda *args: calls.append(args), known=lambda: entries)
    assert calls[0] == ("-u", stale)
    assert ("-f", str(kept)) in calls, "the copy kept is registered again"
    assert ("-f", "/nowhere/Friday.app") not in calls, "not one that's gone"
    assert all(c[1] != str(other_app) for c in calls), "other apps untouched"


def test_forgetting_nothing_touches_nothing() -> None:
    calls: list[tuple[str, ...]] = []
    assert forget([], run=lambda *args: calls.append(args), known=lambda: []) == 0
    assert calls == []


@pytest.mark.skipif(sys.platform != "darwin" or not Path(LSREGISTER).exists(), reason="macOS's app list")
def test_on_this_mac_forgetting_one_copy_leaves_the_other_registered(tmp_path: Path) -> None:
    probe = "com.rubenhayrapetyan.mac-apps-test-two"
    one, two = make_app(tmp_path / "one", probe), make_app(tmp_path / "two", probe)
    for app in (one, two):
        subprocess.run([LSREGISTER, "-f", str(app)], check=True, capture_output=True)
    forget([str(one)])
    left = [p for i, p in registered() if i == probe]
    assert str(two) in left and str(one) not in left
    forget([str(two)])
