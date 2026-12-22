"""The sample week the iPhone app carries (iPhone/Resources/SampleWeek.json, made by tests/phone/sample_week.py; 12 Dec,
for App Review and anyone without a Mac): in today's snapshot shape (a field added or gone: make it again), Alex's
Thursday at 2pm with something timed and meals and sleep tracked, and nothing that could be a real person's or place's:
no email address, no real university or building."""

import json
import re
import time
from datetime import datetime
from pathlib import Path

import pytest

from friday.api.views import PhoneSnapshot
from friday.commands.phone_link import VERSION
from tests.phone.review_video import sample_minute, sample_moment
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


@pytest.mark.parametrize("zone", ["America/New_York", "Europe/Vienna", "Asia/Kolkata", "America/Los_Angeles"])
@pytest.mark.parametrize("made", [None, "2026-07-02T09:05"])
def test_the_status_bar_reads_the_minute_it_was_made(
    zone: str, made: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The store's shots, preview and review video put the sample's own minute in the status bar (13 Dec: "2:00" over a
    Now line at 1:58pm, then at 2:09pm when a busy Mac took nine minutes to plan it), in whatever zone the Mac that
    makes them is: a simulator draws the moment on that Mac's clock (22 Dec, in Vienna: "8:00" over a day at 2pm)."""
    file = FILE
    if made:  # a summer's, in another zone than the sample's
        file = tmp_path / "summer.json"
        file.write_text(json.dumps({"made": made, "timezone": "America/Chicago"}))
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        moment = sample_moment(file)
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:00\.000Z", moment), "a full UTC time, as simctl takes it"
        drawn = datetime.fromisoformat(moment).astimezone()  # on this Mac's clock, as the simulator draws it
        assert f"{drawn:%Y-%m-%dT%H:%M}" == (made or sample()["made"][:16])
    finally:
        monkeypatch.undo()
        time.tzset()


def test_the_now_lines_minute_is_the_status_bars(tmp_path: Path) -> None:
    """What the screenshots look for on the Now line, as Friday writes a time (22 Dec: the sample was made again at 2pm,
    and the shots still looked for 2:09pm)."""
    for made, said in (
        ("14:00", "2pm"),
        ("14:09", "2:09pm"),
        ("09:05", "9:05am"),
        ("00:30", "12:30am"),
        ("12:00", "12pm"),
    ):
        file = tmp_path / "sample.json"
        file.write_text(json.dumps({"made": f"2026-11-12T{made}", "timezone": "America/New_York"}))
        assert sample_minute(file) == said
    script = (ROOT / "iPhone" / "store-shots.sh").read_text()
    assert "sample_moment()" in script and "sample_minute()" in script
