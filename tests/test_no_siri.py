"""Friday has no Siri or Shortcuts actions (2 Dec, the user: "how about we just remove siri and shortcuts": they never
ran Friday's actions on the user's Mac). Friday's own links (friday://, Mac/Sources/FridayLink.swift) stay: a test
user's invite opens through one."""

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def test_the_mac_app_declares_no_app_intents() -> None:
    for source in (REPO / "Mac").rglob("*.swift"):
        text = source.read_text()
        assert "import AppIntents" not in text and "AppShortcutsProvider" not in text, source


def test_the_build_writes_no_siri_metadata() -> None:
    build = (REPO / "Mac" / "build.sh").read_text()
    assert "appintentsmetadataprocessor" not in build and "INAlternativeAppNames" not in build


@pytest.mark.skipif(sys.platform != "darwin", reason="a built Mac app")
@pytest.mark.parametrize("name", ["Friday.app", "Friday Test.app"])
def test_a_built_app_has_none(name: str) -> None:
    app = REPO / "Mac" / "build" / name
    if not app.exists() or app.stat().st_mtime < Path(__file__).stat().st_mtime:
        pytest.skip(f"{name} wasn't built since Siri was taken out")
    assert not (app / "Contents" / "Resources" / "Metadata.appintents").exists()


def test_friday_links_stay() -> None:
    link = (REPO / "Mac" / "Sources" / "FridayLink.swift").read_text()
    assert "friday://join?invite=" in link
