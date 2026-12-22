"""The Mac app's keys from any app are Friday's settings' (21 Dec, approved: UI/shortcuts/index.html, "One place"): the
app holds none of its own, its settings window links to Settings → Shortcuts instead of a switch, and the page's word
reaches the keeper. What the keeper does is tested in Mac/test.sh; this is how the app is wired, which has no test
of its own there (Shell.swift is the app itself)."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SOURCES = REPO / "Mac" / "Sources"


def source(name: str) -> str:
    return (SOURCES / name).read_text()


def test_no_key_is_registered_but_through_the_keeper() -> None:
    made = [path.name for path in SOURCES.glob("*.swift") if re.search(r"\bGlobalHotKey\(", path.read_text())]
    assert made == ["Shortcuts.swift"], f"a key of the app's own, whatever Settings says: {made}"


def test_the_app_starts_the_keeper_with_what_each_key_does_and_never_in_friday_test() -> None:
    shell = source("Shell.swift")
    for action in ("open", "new_event", "ask_claude"):
        assert f'"{action}":' in shell, f"{action} does nothing"
    assert shell.count("ShortcutKeeper.shared.start()") == 1
    before = shell[: shell.index("ShortcutKeeper.shared.start()")]
    assert before.rindex("if !TestUser.isTest") > before.rindex("await Server.shared.ensureRunning()"), (
        "Friday Test leaves the keys to your Friday"
    )


def test_the_apps_settings_link_to_the_page_instead_of_a_switch() -> None:
    settings = source("Shell.swift").split("struct MacSettings")[1]
    assert "/settings/shortcuts" in settings or "openShortcuts" in settings
    assert "Global shortcuts" not in settings and '"hotkeys"' not in settings
    assert "⌃Space" not in source("Shell.swift"), "the old keys, gone from its words too"


def test_the_pages_word_reaches_the_keeper() -> None:
    assert "ShortcutKeeper.shared.heard(" in source("Updater.swift")
