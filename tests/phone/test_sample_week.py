"""The sample week the iPhone app carries (iPhone/Resources/SampleWeek.json, made by tests/phone/sample_week.py; 12 Dec,
for App Review and anyone without a Mac): in today's snapshot shape (a field added or gone: make it again), Alex's
Thursday at 2pm with something timed and meals and sleep tracked, and nothing that could be a real person's or place's:
no email address, no real university or building."""

import json
import re
from pathlib import Path

from friday.api.views import PhoneSnapshot
from friday.commands.phone_link import VERSION
from tests.phone.sample_week import EMAIL, FILE, PLAIN, neutral

ROOT = Path(__file__).parents[2]


def sample() -> dict:
    return json.loads(FILE.read_text())


def test_its_shape_is_todays_snapshot() -> None:
    said = sample()
    assert said["version"] == VERSION
    PhoneSnapshot.model_validate(said)  # every field the Mac sends, as it sends it
    assert set(said) == set(PhoneSnapshot.model_fields), "remake it: python -m tests.phone.sample_week"


def test_alexs_thursday_at_two_with_something_to_show_on_each_tab() -> None:
    said = sample()
    assert said["made"].startswith("2026-11-12T1") and said["today"] == "2026-11-12"
    assert said["timezone"] == "America/New_York"
    assert said["timer"] and said["timer"]["started"] == "2026-11-12T13:30"  # the Now bar has something
    assert said["meals"] and said["sleep"] is not None  # the Meals & sleep tab
    assert len(said["plan"]["blocks"]) > 20 and said["plan"]["fixed"] and said["todos"]
    assert FILE.stat().st_size < 1_000_000  # in the app


def test_nothing_real_in_it() -> None:
    text = FILE.read_text()
    assert not EMAIL.search(text)
    for real in PLAIN:
        assert real not in text
    assert not re.search(r"sk-|AIza|xox[bp]-|BEGIN (RSA |EC )?PRIVATE", text)  # no key of any kind


def test_its_making_neutral_covers_what_it_says() -> None:
    made = neutral({"calendars": [{"name": "aj452@cornell.edu"}], "fixed": [
        {"title": "Cornell Rocketry general meeting", "location": "Statler Auditorium"},
        {"title": "Office hours", "location": "Baker Lab 200"}, {"title": "Cornell Classes"}],
        "key": "F12@2026-11-12T13:25"})  # fmt: skip
    assert made["calendars"][0]["name"] == "School"
    assert [f.get("location") for f in made["fixed"]] == ["Auditorium", "Lab 200", None]
    assert [f["title"] for f in made["fixed"]] == ["Rocketry club meeting", "Office hours", "Classes"]
    assert made["key"] == "F12@2026-11-12T13:25"  # a block's key isn't an address
