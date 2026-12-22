"""Friday's shortcuts, all in one place and none that fight your Mac (21 Dec, approved: UI/shortcuts/index.html; the
user's recording of 20 Dec: the keys from any app took ⌃Space and ⌃⌥Space from switching input sources, could only be
switched off in the menu bar's settings, and nothing could be changed). Kept with your settings: the keys from any app
(the Mac app registers them) and the in-app keys you changed. Black box: Monday 19 Oct 2026, 9am in New York.
"""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app

# macOS's own shortcuts with Space as it ships them, and ⌥Space, which types a non-breaking space
MACS_OWN = {"ctrl+Space", "ctrl+alt+Space", "cmd+Space", "alt+cmd+Space", "ctrl+cmd+Space", "alt+Space"}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def shortcuts(app: App) -> dict:
    return app.do("settings")["shortcuts"]


def test_the_keys_from_any_app_are_ones_your_mac_doesnt_use(app: App) -> None:
    said = shortcuts(app)
    assert said["anywhere"] is True
    assert (said["open"], said["new_event"], said["ask_claude"]) == (
        "ctrl+alt+cmd+KeyF", "ctrl+alt+cmd+KeyN", "ctrl+alt+cmd+KeyA")  # fmt: skip
    assert not {said["open"], said["new_event"], said["ask_claude"]} & MACS_OWN
    assert said["keys"] == {}, "the in-app keys are Friday's until you change one"


def test_changed_and_kept(app: App) -> None:
    app.do("settings_set", key="shortcuts", value={**shortcuts(app), "ask_claude": "ctrl+alt+cmd+KeyC",
                                                   "keys": {"quickAdd": "q", "palette": "cmd+k"}})  # fmt: skip
    said = shortcuts(app)
    assert said["ask_claude"] == "ctrl+alt+cmd+KeyC" and said["keys"] == {"quickAdd": "q", "palette": "cmd+k"}
    app.do("settings_set", key="shortcuts", value={**said, "anywhere": False})
    assert shortcuts(app)["anywhere"] is False


def test_a_key_from_any_app_needs_a_modifier_and_keys_are_well_formed(app: App) -> None:
    with pytest.raises(FieldError, match="from any app"):
        app.do("settings_set", key="shortcuts", value={**shortcuts(app), "open": "KeyF"})  # it'd take the letter
    with pytest.raises(FieldError, match="from any app"):
        app.do("settings_set", key="shortcuts", value={**shortcuts(app), "open": "alt+Space"})  # a non-breaking space
    with pytest.raises(FieldError, match="shortcut"):
        app.do("settings_set", key="shortcuts", value={**shortcuts(app), "keys": {"quickAdd": "ctrl+"}})
    with pytest.raises(FieldError, match="shortcut"):
        app.do("settings_set", key="shortcuts", value={**shortcuts(app), "keys": {"quickAdd": "cmd+ctrl+q"}})  # order


INPUT_SOURCE = "your Mac's “Select the previous input source”"


def test_the_mac_app_says_which_it_couldnt_take(app: App) -> None:
    app.do("settings_set", key="shortcuts", value={**shortcuts(app), "ask_claude": "ctrl+Space"})
    assert app.do("shortcuts_taken") == {}
    app.do("shortcuts_report", taken={"ask_claude": {"key": "ctrl+Space", "why": INPUT_SOURCE}})
    assert app.do("shortcuts_taken") == {"ask_claude": INPUT_SOURCE}
    app.do("shortcuts_report", taken={})
    assert app.do("shortcuts_taken") == {}
    assert not [r for r in app.table("command_log") if r["command"] == "shortcuts_report"], "a reading, nothing to undo"


def test_why_a_key_wasnt_taken_is_said_of_that_key_only(app: App) -> None:
    """22 Dec: changed to a free key, the row said "⌃⌥⌘C: your Mac's …" until the Mac app's next report."""
    was = shortcuts(app)
    app.do("settings_set", key="shortcuts", value={**was, "ask_claude": "ctrl+Space"})
    app.do("shortcuts_report", taken={"ask_claude": {"key": "ctrl+Space", "why": INPUT_SOURCE}})
    app.do("settings_set", key="shortcuts", value={**was, "ask_claude": "ctrl+alt+cmd+KeyC"})
    assert app.do("shortcuts_taken") == {}, "the reason was the old key's"
    app.do("settings_set", key="shortcuts", value={**was, "ask_claude": "ctrl+Space"})
    assert app.do("shortcuts_taken") == {"ask_claude": INPUT_SOURCE}, "back to it, it's true again"
    app.do("settings_set", key="shortcuts", value={**was, "ask_claude": "ctrl+Space", "anywhere": False})
    assert app.do("shortcuts_taken") == {}, "switched off, none is wanted"
