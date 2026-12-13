"""Friday on your iPhone's sample week (12 Dec, for App Review and anyone without a Mac: "See a sample week" on the
phone's no-Mac screen): the screen tests' Friday, Alex's made-up week at 2pm on Thursday 12 Nov 2026
(tests/phone/demo.py --screen), as the Mac's link would send it (`phone_snapshot`), saved in the app:

    PYTHONPATH=src:. uv run python -m tests.phone.sample_week

As the screen tests set it up (tests/system/test_iphone_app.py): something being timed since 1:30pm, lunch eaten, meals
and sleep tracked, so the Now bar and the Meals & sleep tab have something to show. Made again when the snapshot's
shape changes (tests/phone/test_sample_week.py says when). Alex is nobody: the demo's sample, in a scratch folder, with
none of your keys; any email address in it is made neutral, and a real university's or building's name a plain one."""

import json
import re
import socket
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from tests.phone.demo import SCREEN, running, shift_to_screen

ROOT = Path(__file__).parents[2]
FILE = ROOT / "iPhone" / "Resources" / "SampleWeek.json"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
# What the screen tests' student is made of that's one school's, one product's or one place's, in the general words
# the site's own examples use ("CS Lecture", "Essay", "Shift", "Laundry"; 12 Dec, the user: "why do all of the images
# and the preview have cornell specific events ... extremly vague and general"). Longest first, as written.
PLAIN = {
    "Cornell Classes": "Classes", "Cornell Rocketry general meeting": "Club meeting", "Rocketry club meeting":
    "Club meeting", "Rocketry": "Club", "Statler Auditorium": "Auditorium", "Baker Lab 200": "Lab 200",
    "Fall Family Weekend": "Family weekend", "FWS essay draft": "Essay draft", "FWS": "Writing",
    "Mastering Physics": "problem set", "WebWork": "homework", "webwork": "homework", "Written HW": "worksheet",
    "written homework": "worksheet", "Prelim": "exam", "Canvas": "Assignments", "Cornell": "Campus",
}  # fmt: skip
LOWER = {"gym": "Gym"}
COURSE = re.compile(r"\b([A-Z]{2,5}) \d{4}\b")  # "CHEM 2090": a school's numbering
SUBJECTS = {"CHEM": "Chemistry", "MATH": "Math", "PHYS": "Physics", "ENGL": "Writing", "ECON": "Econ", "CS": "CS",
            "SPAN": "Spanish", "BIO": "Biology", "PSYCH": "Psychology", "HIST": "History"}  # fmt: skip


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def neutral(value: Any) -> Any:
    """The snapshot in general words: every email address "School" (a calendar named for an account reads as one),
    a course's code its subject ("CHEM 2090 Lab" → "Chemistry Lab"), and one school's or product's words plain
    ("MATH 1910 WebWork 9" → "Math homework 9", "PHYS 1112 Prelim 2" → "Physics exam 2"). Keys too: some name a
    title."""
    if isinstance(value, dict):
        return {neutral(k): neutral(v) for k, v in value.items()}
    if isinstance(value, list):
        return [neutral(v) for v in value]
    if isinstance(value, str):
        if value in LOWER:  # a title as one types it quickly: written as a title (13 Dec: "gym" in the store's shots)
            return LOWER[value]
        value = EMAIL.sub("School", value)
        for real, plain in PLAIN.items():
            value = value.replace(real, plain)
        return COURSE.sub(lambda m: SUBJECTS.get(m[1], "Class"), value)
    return value


def ask(port: int, verb: str, body: dict | None = None) -> Any:
    """The demo Friday, as you'd ask it: a GET query, or a command of yours."""
    url = f"http://127.0.0.1:{port}/api/{'c' if body is not None else 'q'}/{verb}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=300) as answer:
            return json.loads(answer.read())
    except urllib.error.HTTPError as refused:  # the Mac's words for why
        raise RuntimeError(f"{verb} {body}: {refused.read().decode()}") from None


def lived_in(port: int) -> None:
    """Thursday as the screen tests have it: work timed since 1:30pm (the planned work nearest 2pm), lunch eaten,
    meals and sleep tracked, up at 7:30; then Friday plans with it before the snapshot is read."""
    ask(port, "settings_set", {"key": "meal_tracking", "value": {"on": True}})
    ask(port, "settings_set", {"key": "sleep_tracking", "value": {"on": True}})
    ask(port, "meal_log", {"kind": "lunch", "start": "2026-11-12T12:15", "end": "2026-11-12T12:45"})
    ask(port, "sleep_mark", {"kind": "bed", "at": "2026-11-11T23:40"})  # slept, up at 7:30: the day as it's lived
    ask(port, "sleep_mark", {"kind": "up", "at": "2026-11-12T07:30"})
    assignments = {i["id"] for i in ask(port, "items") if i["preset"] == "Assignment" and i["status"] == "todo"}
    blocks = [b for b in ask(port, "phone_snapshot")["plan"]["blocks"] if b["item_id"] in assignments]
    work = min(blocks, key=lambda b: abs(datetime.fromisoformat(b["start"]) - datetime(2026, 11, 12, 14, 0)))
    ask(port, "start", {"id": work["item_id"]})
    ask(port, "started_at", {"id": work["item_id"], "at": "2026-11-12T13:30"})
    # a short paper that was due this morning, so the Inbox asks something (13 Dec: an empty Inbox showed App Review
    # nothing of what it's for), and the rest of the day stays as it was
    ask(port, "add", {"title": "Research paper", "duration_min": 45, "due": "2026-11-12T09:00", "firmness": "hard"})
    for _ in range(300):  # planned with it: the plan has seen every change, and the Inbox asks
        status = ask(port, "status")
        planned = status["plan_generation"] is not None and status["plan_generation"] >= status["generation"]
        if planned and status.get("decisions"):
            return
        time.sleep(1)
    raise TimeoutError("Friday didn't plan with the sample's changes")


def made() -> dict:
    """Alex's Thursday at 2pm, as the phone gets it."""
    port = free_port()
    with (
        tempfile.TemporaryDirectory() as folder,
        running(SCREEN[0], port, free_port(), Path(folder), shift_to_screen(), ready=True, link=False),
    ):
        lived_in(port)
        return neutral(ask(port, "phone_snapshot"))


if __name__ == "__main__":
    FILE.write_text(json.dumps(made(), indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"wrote {FILE} ({FILE.stat().st_size // 1024} KB)")
