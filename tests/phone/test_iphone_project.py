"""Friday on your iPhone's project, as App Store Connect takes it (13 Dec, the review before the first build: "since its
painful to update builds, lets make sure that the app is very well done before releasing"). Its versions come from the
build settings, so a build number counted up for an upload reaches the app (written as "1", every upload after the
first was refused as a repeat); it runs on iOS 26 and later (the user's choice), so the code has no older iOS's way."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
IPHONE = ROOT / "iPhone"
PROJECT = (IPHONE / "project.yml").read_text()


def setting(name: str) -> str:
    found = re.search(rf"^\s*{name}:\s*\"?([^\"#\n]+?)\"?\s*(#.*)?$", PROJECT, re.M)
    assert found, name
    return found.group(1).strip()


def test_its_versions_are_the_build_settings_so_each_upload_has_its_own() -> None:
    assert setting("CFBundleShortVersionString") == "$(MARKETING_VERSION)"
    assert setting("CFBundleVersion") == "$(CURRENT_PROJECT_VERSION)"
    assert re.fullmatch(r"\d+\.\d+(\.\d+)?", setting("MARKETING_VERSION"))
    assert re.fullmatch(r"\d+", setting("CURRENT_PROJECT_VERSION"))


def test_it_runs_on_ios_26_and_its_code_has_no_older_ios_way() -> None:
    assert re.search(r"deploymentTarget:\s*\n\s*iOS:\s*\"26\.0\"", PROJECT)
    for source in sorted((IPHONE / "Sources").glob("*.swift")):
        text = source.read_text()
        assert not re.search(r"#available\(iOS|@available\(iOS", text), f"{source.name}: iOS 26 is the least"
