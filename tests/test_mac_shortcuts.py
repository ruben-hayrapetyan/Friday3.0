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


def test_the_go_menus_pages_leave_the_calendars_their_keys() -> None:
    """24 Dec, the user's answer: ⌥⌘1 to 6 were the Go menu's pages and the plan's calendars both, and in the app the
    menu had them, so no calendar could be shown by its key there. The calendars keep ⌥⌘1 to 9; the pages are ⌃⌘1 to
    6."""
    menus = source("Shell.swift").split("struct FridayMenus")[1].split("struct MacSettings")[0]
    keys = re.findall(r'\.keyboardShortcut\("(.)"(?:, modifiers: \[([^\]]*)\])?\)', menus)
    held = [(key, frozenset(re.findall(r"\w+", mods)) or frozenset({"command"})) for key, mods in keys]
    assert not [key for key, mods in held if key.isdigit() and mods == {"command", "option"}], "the calendars' own"
    go = menus.split('CommandMenu("Go")')[1].split("CommandGroup")[0]
    pages = re.findall(r'Button\("([^"]+)"\).*?\.keyboardShortcut\("(\d)", modifiers: \[\.command, \.control\]\)', go)
    assert pages == [("Plan", "1"), ("To-do", "2"), ("Projects & Exams", "3"), ("Inbox", "4"), ("Insights", "5"),
                     ("Rules", "6")]  # fmt: skip
    assert '"Friday Settings"' in go and '(",", modifiers: [.command, .option])' in go, "Settings keeps ⌥⌘,"
    assert len(held) == len(set(held)), f"no two of the menus' on the same keys: {held}"


def test_the_readme_lists_the_menus_keys() -> None:
    listed = (REPO / "README.md").read_text()
    assert "| ⌃⌘1 … ⌃⌘6 | Plan, To-do, Projects, Inbox, Insights, Rules |" in listed
    assert "| ⌥⌘1 … ⌥⌘9 | A hidden calendar, shown or hidden on the plan |" in listed
    assert "⌥⌘1 … ⌥⌘6" not in listed
