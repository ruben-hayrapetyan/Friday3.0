"""Friday's shortcuts, the whole system (21 Dec, approved: UI/shortcuts/index.html; the user's recording of 20 Dec: the
keys from any app took ⌃Space and ⌃⌥Space from switching input sources, and nothing could be changed): a real `fridayd
serve` asked and told as Settings → Shortcuts and the Mac app do it."""

from collections.abc import Iterator

import pytest

from tests.system.test_beat_plan_system import Friday

FRIDAYS = {"open": "ctrl+alt+cmd+KeyF", "new_event": "ctrl+alt+cmd+KeyN", "ask_claude": "ctrl+alt+cmd+KeyA"}


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("shortcuts"))
    yield server
    server.stop()


def test_a_new_friday_has_keys_your_mac_doesnt_use_and_keeps_the_ones_you_change(friday: Friday) -> None:
    kept = friday.q("settings")["shortcuts"]
    assert kept == {**FRIDAYS, "anywhere": True, "keys": {}}
    mine = {**kept, "open": "ctrl+cmd+KeyJ", "keys": {"quickAdd": "q", "three": "w", "week": "3"}}
    friday.c("settings_set", key="shortcuts", value=mine)
    assert friday.q("settings")["shortcuts"] == mine
    friday.c("settings_set", key="shortcuts", value=kept)
    assert friday.q("settings")["shortcuts"] == kept, "Friday's own, put back"


def test_a_key_that_types_a_character_is_refused_over_http(friday: Friday) -> None:
    kept = friday.q("settings")["shortcuts"]
    refused = friday.http.post("/api/c/settings_set", json={"key": "shortcuts", "value": {**kept, "open": "alt+Space"}})
    assert refused.status_code == 422, refused.text
    assert "types a character" in refused.text
    assert friday.q("settings")["shortcuts"] == kept


def test_the_mac_app_reports_one_it_couldnt_take_and_settings_says_why(friday: Friday) -> None:
    kept = friday.q("settings")["shortcuts"]
    friday.c("settings_set", key="shortcuts", value={**kept, "ask_claude": "ctrl+Space"})
    why = "your Mac's “Select the previous input source”"
    friday.c("shortcuts_report", taken={"ask_claude": {"key": "ctrl+Space", "why": why}})
    assert friday.q("shortcuts_taken") == {"ask_claude": why}
    friday.c("settings_set", key="shortcuts", value=kept)
    assert friday.q("shortcuts_taken") == {}, "a key changed since isn't said to be taken"
