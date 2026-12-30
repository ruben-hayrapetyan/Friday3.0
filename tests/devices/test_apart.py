"""What two of your devices said of one thing while apart, asked in your Inbox (commands/apart.py; change 1, as drawn:
"Your laptop said Friday, 5pm. Your phone, later, said Thursday, 11:59pm. Planned for Thursday until you say.")."""

from pathlib import Path
from typing import Any

import pytest

from friday.core.among import DEVICES
from friday.core.items import FieldError
from friday.core.time import parse_utc, to_local
from friday.planner.store import kv_set
from tests.commands.helpers import TZ
from tests.devices.devices import Device, as_it_says, share, together, week


@pytest.fixture
def two(tmp_path: Path) -> list[Device]:
    devices = together(tmp_path)
    kv_set(devices[0].conn, DEVICES, {"7": "laptop", "8": "phone"})
    devices[0].step.say(devices[0].ms)
    share(devices)
    return devices


def ask(device: Device) -> list[dict]:
    return device.app.do("apart")["asked"]


def add(device: Device, title: str, **more: Any) -> int:
    return device.do("add", title=title, **{"duration_min": 60} | more)["item"]["id"]


def apart(two: list[Device], change: dict[str, Any], then: dict[str, Any], command: str = "edit") -> list[dict]:
    """One changed on the laptop, then the same on the phone, and what each device's Inbox asks once they've met."""
    laptop, phone = two
    laptop.do(command, **change)
    laptop.later(5)
    phone.later(10)
    phone.do(command, **then)
    return met(two)


def met(two: list[Device]) -> list[dict]:
    share(two)
    asked = [ask(d) for d in two]
    assert asked[0] == asked[1]
    return asked[0]


def says(asked: dict) -> tuple[str, str, list[str]]:
    return asked["title"], asked["why"], [c["label"] for c in asked["choices"]]


def test_a_due_date_as_drawn(two: list[Device]) -> None:
    essay = add(two[0], "History essay", due="2026-10-26T17:00")
    share(two)
    (asked,) = apart(two, {"id": essay, "due": "2026-10-23T17:00"}, {"id": essay, "due": "2026-10-22T23:59"})
    assert says(asked) == (
        "When is History essay due?",
        "Your laptop said Friday, 5pm. Your phone, later, said Thursday, 11:59pm. Planned for Thursday until you say.",
        ["Friday, 5pm", "Thursday, 11:59pm"],
    )


def test_nothing_is_asked_of_one_device_or_of_two_that_agree(two: list[Device]) -> None:
    essay = add(two[0], "Essay", due="2026-10-26T17:00")
    assert ask(two[0]) == []
    share(two)
    change = {"id": essay, "due": "2026-10-23T17:00"}
    assert apart(two, change, change) == []
    assert apart(two, {"id": essay, "title": "Essay 1"}, {"id": essay, "duration_min": 90}) == []


SAID: dict[str, tuple[dict, dict, str, str, list[str]]] = {
    "no due date": (
        {"due": None}, {"due": "2026-10-20T23:59"}, "When is Essay due?",
        "Your laptop said no due date. Your phone, later, said Tuesday, 11:59pm. Planned for Tuesday until you say.",
        ["No due date", "Tuesday, 11:59pm"]),
    "a day further off": (
        {"due": "2026-11-05T17:00"}, {"due": "2026-11-05T12:00"}, "When is Essay due?",
        "Your laptop said Thu, Nov 5, 5pm. Your phone, later, said Thu, Nov 5, 12pm. "
        "Planned for Thu, Nov 5, 12pm until you say.",
        ["Thu, Nov 5, 5pm", "Thu, Nov 5, 12pm"]),
    "its name": (
        {"title": "History essay"}, {"title": "HIST 1200 essay"}, "What's it called?",
        "Your laptop said “History essay”. Your phone, later, said “HIST 1200 essay”. "
        "It's “HIST 1200 essay” until you say.",
        ["“History essay”", "“HIST 1200 essay”"]),
    "its length": (
        {"duration_min": 120}, {"duration_min": 195}, "How long is Essay?",
        "Your laptop said 2 h. Your phone, later, said 3 h 15 min. It's 3 h 15 min until you say.",
        ["2 h", "3 h 15 min"]),
    "its notes": (
        {"notes": "Chapters 1–4"}, {"notes": "Due in class"}, "Which notes should Essay have?",
        "Your laptop and your phone both changed them. Your phone's, the later, stay until you say.",
        ["Your laptop's", "Your phone's"]),
    "its kind": (
        {"preset": "Reading"}, {"preset": "Errand"}, "What is Essay?",
        "Your laptop said Reading. Your phone, later, said Errand. It's Errand until you say.",
        ["Reading", "Errand"]),
}  # fmt: skip


@pytest.mark.parametrize("what", SAID)
def test_each_thing_of_a_to_do_in_its_own_words(two: list[Device], what: str) -> None:
    essay = add(two[0], "Essay", due="2026-10-26T17:00")
    share(two)
    change, then, *words = SAID[what]
    asked = apart(two, {"id": essay} | change, {"id": essay} | then)
    assert words in [list(says(a)) for a in asked]


def test_the_notes_are_there_to_read(two: list[Device]) -> None:
    essay = add(two[0], "Essay")
    share(two)
    (asked,) = apart(two, {"id": essay, "notes": "Chapters 1–4"}, {"id": essay, "notes": "Due in class"})
    assert [c["text"] for c in asked["choices"]] == ["Chapters 1–4", "Due in class"]


def test_an_events_time(two: list[Device]) -> None:
    dentist = add(two[0], "Dentist", start="2026-10-21T14:00", end="2026-10-21T15:00", duration_min=None)
    share(two)
    (asked,) = apart(
        two, {"id": dentist, "start": "2026-10-22T14:00", "end": "2026-10-22T15:00"},
        {"id": dentist, "start": "2026-10-23T09:30", "end": "2026-10-23T10:00"})  # fmt: skip
    assert says(asked) == (
        "When is Dentist?",
        "Your laptop said Thursday, 2pm–3pm. Your phone, later, said Friday, 9:30am–10am. "
        "Planned for Friday until you say.",
        ["Thursday, 2pm–3pm", "Friday, 9:30am–10am"],
    )


def test_whether_its_done(two: list[Device]) -> None:
    essay = add(two[0], "Essay")
    share(two)
    two[0].do("done", id=essay)
    two[1].later(10)
    two[1].do("drop", id=essay)
    (asked,) = met(two)
    assert says(asked) == (
        "Is Essay done?",
        "Your laptop said done. Your phone, later, said dropped. It's dropped until you say.",
        ["Done", "Dropped"],
    )


def test_done_on_both_is_done(two: list[Device]) -> None:
    essay = add(two[0], "Essay")
    share(two)
    assert apart(two, {"id": essay}, {"id": essay}, "done") == []


@pytest.mark.parametrize("answerer", [0, 1])
@pytest.mark.parametrize("which", [0, 1])
def test_you_say_and_its_so_on_both_and_asked_no_more(two: list[Device], which: int, answerer: int) -> None:
    essay = add(two[0], "Essay", due="2026-10-26T17:00")
    share(two)
    (asked,) = apart(two, {"id": essay, "due": "2026-10-23T17:00"}, {"id": essay, "due": "2026-10-22T23:59"})
    choice = asked["choices"][which]
    said = two[answerer].do("apart_say", key=asked["key"], said=choice["said"])
    assert said["message"] == f"Essay: {choice['label']}"
    assert met(two) == []
    due = ["2026-10-23T21:00Z", "2026-10-23T03:59Z"][which]
    for d in two:
        as_it_says(d)
        assert d.conn.execute("SELECT due_utc FROM items WHERE id = ?", [essay]).fetchone()[0] == due
    assert week(two[0]) == week(two[1])


def test_undo_puts_it_back_as_it_stood(two: list[Device]) -> None:
    essay = add(two[0], "Essay", due="2026-10-26T17:00")
    share(two)
    (asked,) = apart(two, {"id": essay, "due": "2026-10-23T17:00"}, {"id": essay, "due": "2026-10-22T23:59"})
    two[1].do("apart_say", key=asked["key"], said=asked["choices"][0]["said"])
    two[1].do("undo", command_id=two[1].app.results[-1].command_id)
    met(two)
    for d in two:
        assert d.conn.execute("SELECT due_utc FROM items WHERE id = ?", [essay]).fetchone()[0] == "2026-10-23T03:59Z"


def test_an_answer_to_a_question_thats_over_is_told_so(two: list[Device]) -> None:
    essay = add(two[0], "Essay", due="2026-10-26T17:00")
    share(two)
    (asked,) = apart(two, {"id": essay, "due": "2026-10-23T17:00"}, {"id": essay, "due": "2026-10-22T23:59"})
    two[0].do("edit", id=essay, due="2026-10-25T12:00")
    for d in two:
        with pytest.raises(FieldError, match="changed since"):
            d.do("apart_say", key=asked["key"], said=asked["choices"][0]["said"] if d is two[0] else "1:7")


def test_what_friday_guessed_never_stands_over_what_you_said(two: list[Device]) -> None:
    """Friday looks at its own guesses again at night: on a device that hadn't heard yet, that came after your own."""
    essay = add(two[0], "Essay", duration_min=None, due="2026-10-26T17:00")
    share(two)
    two[0].do("edit", id=essay, duration_min=120)
    two[1].later(600)
    guess = (
        "UPDATE items SET duration_units = 20, friday_estimate_units = 20, duration_source = 'estimate' WHERE id = ?"
    )
    two[1].conn.execute(guess, [essay])
    assert met(two) == []
    for d in two:
        assert d.conn.execute("SELECT duration_units FROM items WHERE id = ?", [essay]).fetchone()[0] == 8


def test_gone_from_one_and_changed_on_the_other(two: list[Device]) -> None:
    laptop, phone = two
    essay = add(laptop, "Essay", due="2026-10-26T17:00")
    made = laptop.app.results[-1].command_id
    share(two)
    laptop.do("undo", command_id=made)
    phone.later(5)
    phone.do("edit", id=essay, due="2026-10-23T17:00")
    (asked,) = met(two)
    assert says(asked) == (
        "Do you still need Essay?",
        "Your laptop removed it. Your phone, later, changed it. It stays until you say.",
        ["Remove it", "Keep it"],
    )
    laptop.do("apart_say", key=asked["key"], said=asked["choices"][0]["said"])
    assert met(two) == []
    assert [d.conn.execute("SELECT count(*) FROM items WHERE id = ?", [essay]).fetchone()[0] for d in two] == [0, 0]


def test_a_repeat_changed_on_both_goes_on_twice_until_you_say_which(two: list[Device]) -> None:
    gym = {"title": "Gym", "every": "day", "start": "2026-10-19T17:00", "end": "2026-10-19T18:00"}
    two[0].do("series_add", **gym)
    share(two)
    series = two[0].conn.execute("SELECT id FROM series ORDER BY id DESC").fetchone()[0]
    changed = {"id": series, "from_date": "2026-10-21"}
    asked = apart(
        two, changed | {"start": "2026-10-21T18:00", "end": "2026-10-21T19:00"},
        changed | {"start": "2026-10-21T19:00", "end": "2026-10-21T20:00"}, "series_edit")  # fmt: skip
    assert [says(a) for a in asked] == [(
        "When is Gym?",
        "Your laptop said Every day, 6pm–7pm. Your phone, later, said Every day, 7pm–8pm. "
        "Both are on your calendar until you say.",
        ["Every day, 6pm–7pm", "Every day, 7pm–8pm"],
    )]  # fmt: skip
    two[0].do("apart_say", key=asked[0]["key"], said=asked[0]["choices"][0]["said"])
    assert met(two) == []
    for d in two:
        times = d.conn.execute("SELECT occurrence_date, start_utc FROM items WHERE title = 'Gym' AND status = 'todo' "
                               "AND occurrence_date BETWEEN '2026-10-21' AND '2026-10-30'").fetchall()  # fmt: skip
        assert sorted(t[1][11:16] for t in times) == ["22:00"] * 10
    assert week(two[0]) == week(two[1])


def test_a_repeat_yet_to_begin_is_still_one(two: list[Device]) -> None:
    two[0].do("series_add", title="Gym", every="day", start="2026-10-26T17:00", end="2026-10-26T18:00")
    share(two)
    changed = {"id": two[0].conn.execute("SELECT id FROM series ORDER BY id DESC").fetchone()[0],
               "from_date": "2026-10-26"}  # fmt: skip
    (asked,) = apart(
        two, changed | {"start": "2026-10-26T18:00", "end": "2026-10-26T19:00"},
        changed | {"start": "2026-10-26T19:00", "end": "2026-10-26T20:00"}, "series_edit")  # fmt: skip
    assert says(asked)[1] == ("Your laptop said Every day, 6pm–7pm. Your phone, later, said Every day, 7pm–8pm. "
                              "It's Every day, 7pm–8pm until you say.")  # fmt: skip
    two[1].do("apart_say", key=asked["key"], said=asked["choices"][0]["said"])
    assert met(two) == []
    for d in two:
        found = d.conn.execute("SELECT occurrence_date, start_utc FROM items WHERE title = 'Gym'").fetchall()
        assert len({day for day, _ in found}) == len(found) > 5
        assert {f"{to_local(parse_utc(start), TZ):%H:%M}" for _, start in found} == {"18:00"}
        as_it_says(d)
    assert week(two[0]) == week(two[1])


def test_what_you_wouldnt_know_by_name_isnt_asked(two: list[Device]) -> None:
    """A tag's color and a list's order: the later stands."""
    asked = apart(two, {"key": "kind_order", "value": ["Reading"]}, {"key": "kind_order", "value": ["Errand"]},
                  "settings_set")  # fmt: skip
    assert asked == []


def test_a_setting(two: list[Device]) -> None:
    early, late = ({"mon": {"bedtime": b, "wake": w}} for b, w in (("23:00", "07:00"), ("01:00", "09:00")))
    asked = apart(two, {"key": "sleep", "value": early}, {"key": "sleep", "value": late}, "settings_set")
    assert says(asked[0]) == (
        "Which do you want for your sleep on Mondays?",
        "Your laptop said to bed 11pm, up 7am. Your phone, later, said to bed 1am, up 9am. "
        "It's to bed 1am, up 9am until you say.",
        ["To bed 11pm, up 7am", "To bed 1am, up 9am"],
    )
    two[1].do("apart_say", key=asked[0]["key"], said=asked[0]["choices"][0]["said"])
    met(two)
    for d in two:
        night = d.app.do("settings")["sleep"]["mon"]
        assert (night["bedtime"], night["wake"]) == ("23:00", "07:00")


def test_three_that_said_three_things(tmp_path: Path) -> None:
    three = together(tmp_path, 3)
    kv_set(three[0].conn, DEVICES, {"7": "laptop", "8": "phone", "9": "tablet"})
    three[0].step.say(three[0].ms)
    essay = add(three[0], "Essay", due="2026-10-26T17:00")
    share(three)
    for minutes, (d, day) in enumerate(zip(three, ("21", "22", "21"), strict=True)):
        d.later(5 * minutes)
        d.do("edit", id=essay, due=f"2026-10-{day}T17:00")
    (asked,) = met(three)
    assert says(asked) == (
        "When is Essay due?",
        "Your phone said Thursday, 5pm. Your laptop and your tablet, later, said Wednesday, 5pm. "
        "Planned for Wednesday until you say.",
        ["Thursday, 5pm", "Wednesday, 5pm"],
    )
