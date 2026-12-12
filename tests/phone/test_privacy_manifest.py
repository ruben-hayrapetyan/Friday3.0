"""Friday on your iPhone's privacy manifest (iPhone/Resources/PrivacyInfo.xcprivacy) against its code (12 Dec, for App
Store Connect: an app that uses one of Apple's required-reason APIs without saying why is flagged at upload). Each API
the app's code uses is declared, with its reason, and nothing else is; it tracks nobody and collects nothing. The phone
reads no calendar of its own (its calendar comes from the Mac), so it has no calendar permission text, and a calendar
read would need one; its encryption is Apple's own, said once in its Info.plist."""

import plistlib
import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
IPHONE = ROOT / "iPhone"
MANIFEST = IPHONE / "Resources" / "PrivacyInfo.xcprivacy"

# Apple's required-reason APIs (developer.apple.com, "Describing use of required reason API"), as Swift calls them,
# and the one reason that fits an app reading back only what it wrote itself.
REQUIRED = {
    "NSPrivacyAccessedAPICategoryUserDefaults": (r"\bUserDefaults\b|@AppStorage|@SceneStorage", "CA92.1"),
    "NSPrivacyAccessedAPICategoryFileTimestamp": (
        r"attributesOfItem|creationDateKey|contentModificationDateKey|NSFileModificationDate|NSFileCreationDate"
        r"|getattrlist|\bstat\(",
        "C617.1",
    ),
    "NSPrivacyAccessedAPICategorySystemBootTime": (r"systemUptime|mach_absolute_time", "35F9.1"),
    "NSPrivacyAccessedAPICategoryDiskSpace": (r"volumeAvailableCapacity|systemFreeSize|statfs", "E174.1"),
    "NSPrivacyAccessedAPICategoryActiveKeyboards": (r"activeInputModes", "54BD.1"),
}


def app_sources() -> list[Path]:
    """The app target's Swift: its own Sources and the Mac files project.yml shares with it."""
    spec = (IPHONE / "project.yml").read_text()
    target = spec.split("  FridayPhone:", 1)[1].split("\n  FridayPhone", 1)[0]  # up to the next target
    shared = [IPHONE / p for p in re.findall(r"- path: (\.\./\S+\.swift)", target)]
    return sorted((IPHONE / "Sources").glob("*.swift")) + shared


def code() -> str:
    # comments say what the code does in words that would match ("UserDefaults, for how you last left..."): left out
    return "\n".join(re.sub(r"//.*", "", p.read_text()) for p in app_sources())


def manifest() -> dict:
    return plistlib.loads(MANIFEST.read_bytes())


def test_the_app_target_takes_its_shared_files_and_the_manifest() -> None:
    names = {p.name for p in app_sources()}
    assert {"LinkZone.swift", "CloudZone.swift", "Calendar.swift"} <= names
    assert all(p.exists() for p in app_sources())
    assert re.search(r"^      - Resources\b", (IPHONE / "project.yml").read_text(), re.M)  # the manifest ships


def test_each_required_reason_api_the_code_uses_is_declared_and_no_other() -> None:
    used = {name for name, (pattern, _) in REQUIRED.items() if re.search(pattern, code())}
    declared = {a["NSPrivacyAccessedAPIType"]: a["NSPrivacyAccessedAPITypeReasons"]
                for a in manifest()["NSPrivacyAccessedAPITypes"]}  # fmt: skip
    assert used == set(declared)
    assert "NSPrivacyAccessedAPICategoryUserDefaults" in used  # the views it keeps: the check isn't vacuous
    for name, reasons in declared.items():
        assert reasons == [REQUIRED[name][1]]


def test_it_tracks_nobody_and_collects_nothing() -> None:
    said = manifest()
    assert said["NSPrivacyTracking"] is False
    assert said["NSPrivacyTrackingDomains"] == [] and said["NSPrivacyCollectedDataTypes"] == []
    # the network: only your iCloud's private database (the stand-in's web calls are the tests')
    assert "privateCloudDatabase" in code() and "publicCloudDatabase" not in code()


def test_no_calendar_of_its_own_and_encryption_said_once() -> None:
    spec = (IPHONE / "project.yml").read_text()
    if re.search(r"import EventKit|EKEventStore", code()):
        assert "NSCalendarsFullAccessUsageDescription" in spec  # a calendar read asks with its reason
    assert re.search(r"ITSAppUsesNonExemptEncryption: false", spec)
    assert re.search(r'MARKETING_VERSION: "\d+\.\d+(\.\d+)?"', spec)


def test_the_patterns_find_what_they_name() -> None:
    samples = {"NSPrivacyAccessedAPICategoryUserDefaults": "UserDefaults.standard.set(1, forKey: k)",
               "NSPrivacyAccessedAPICategoryFileTimestamp": "try FileManager.default.attributesOfItem(atPath: p)",
               "NSPrivacyAccessedAPICategorySystemBootTime": "ProcessInfo.processInfo.systemUptime",
               "NSPrivacyAccessedAPICategoryDiskSpace": "values.volumeAvailableCapacityForImportantUsage",
               "NSPrivacyAccessedAPICategoryActiveKeyboards": "UITextInputMode.activeInputModes"}  # fmt: skip
    for name, sample in samples.items():
        assert re.search(REQUIRED[name][0], sample), name
    assert not re.search(
        REQUIRED["NSPrivacyAccessedAPICategoryFileTimestamp"][0], "record.modificationDate"
    )  # iCloud's
