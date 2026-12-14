"""The sample week the iPhone app carries (iPhone/Resources/SampleWeek.json, made by tests/phone/sample_week.py; 12 Dec,
for App Review and anyone without a Mac): in today's snapshot shape (a field added or gone: make it again), Alex's
Thursday at 2pm with something timed and meals and sleep tracked, and nothing that could be a real person's or place's:
no email address, no real university or building."""

import json
import re
from pathlib import Path

from friday.api.views import PhoneSnapshot
from friday.commands.phone_link import VERSION
from tests.phone.review_video import sample_moment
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
    # the Inbox asks something, its badge says so (13 Dec: an empty Inbox showed App Review nothing)
    assert said["decisions"] and said["badge"] == len(said["decisions"])
    assert any("Research paper" in json.dumps(d) for d in said["decisions"])


def test_titles_read_as_titles() -> None:
    """ "gym" as one types it quickly reads "Gym" in the store's shots (13 Dec)."""
    titles = [b["title"] for b in sample()["plan"]["blocks"]] + [t["title"] for t in sample()["todos"]]
    assert "Gym" in titles and "gym" not in titles
    assert neutral({"title": "gym", "notes": "gym bag"}) == {"title": "Gym", "notes": "gym bag"}


def test_nothing_real_in_it() -> None:
    """In general words, as the site's examples are (12 Dec, the user: "extremly vague and general"): no school's
    course codes, products, or words of its own."""
    text = FILE.read_text()
    assert not EMAIL.search(text)
    for real in PLAIN:
        assert real not in text
    assert not re.search(r"\b[A-Z]{2,5} \d{4}\b", text)  # "CHEM 2090"
    assert not re.search(r"sk-|AIza|xox[bp]-|BEGIN (RSA |EC )?PRIVATE", text)  # no key of any kind


def test_its_making_neutral_covers_what_it_says() -> None:
    made = neutral({"calendars": [{"name": "aj452@cornell.edu"}], "fixed": [
        {"title": "Cornell Rocketry general meeting", "location": "Statler Auditorium"},
        {"title": "Office hours", "location": "Baker Lab 200"}, {"title": "Cornell Classes"}],
        "key": "F12@2026-11-12T13:25"})  # fmt: skip
    assert made["calendars"][0]["name"] == "School"
    assert [f.get("location") for f in made["fixed"]] == ["Auditorium", "Lab 200", None]
    assert [f["title"] for f in made["fixed"]] == ["Club meeting", "Office hours", "Classes"]
    assert made["key"] == "F12@2026-11-12T13:25"  # a block's key isn't an address
    general = {"PHYS 1112 Mastering Physics 9": "Physics problem set 9", "MATH 1910 WebWork 9": "Math homework 9",
               "Prep: MATH 1910 Prelim 2": "Prep: Math exam 2", "CHEM 2090 Lab": "Chemistry Lab",
               "ENGL 1170 Seminar": "Writing Seminar", "FWS essay draft": "Essay draft", "Canvas": "Assignments",
               "written homework 2": "worksheet 2", "HIST 2000 Reading": "History Reading",
               "ZZZ 1234": "Class"}  # fmt: skip
    assert {real: neutral(real) for real in general} == general
    assert neutral({"MATH 1910 WebWork 9": 1.5}) == {"Math homework 9": 1.5}  # a title as a key too


def test_the_status_bar_reads_the_minute_it_was_made(tmp_path: Path) -> None:
    """The store's shots, preview and review video put the sample's own minute in the status bar (13 Dec: "2:00" over a
    Now line at 1:58pm, then at 2:09pm when a busy Mac took nine minutes to plan it)."""
    said = sample()
    hour, minute = int(said["made"][11:13]), int(said["made"][14:16])
    assert sample_moment() == f"2026-11-12T{hour + 5:02d}:{minute:02d}:00.000Z"  # New York in November: UTC-5
    summer = tmp_path / "summer.json"
    summer.write_text(json.dumps({"made": "2026-07-02T09:05", "timezone": "America/Los_Angeles"}))
    assert sample_moment(summer) == "2026-07-02T16:05:00.000Z"
    assert "sample_moment" in (ROOT / "iPhone" / "store-shots.sh").read_text()
