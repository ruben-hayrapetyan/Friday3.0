"""Two devices that send each other what they have to say (server/link.py): one plans and both show its plan."""

import json
import random
from pathlib import Path
from typing import Any

import pytest

from friday.core.numbers import begin
from friday.devices.changes import Step
from friday.server import worker
from friday.server.link import WAIT_S, unpacked
from tests.devices.devices import as_it_says, week
from tests.page.test_planner import Here


class Time:
    now = 1000.0


class Device(Here):
    """A page of Friday with a number among your devices. `conn` and `step` as tests/devices/devices.py reads them."""

    def __init__(self, folder: Path, number: int) -> None:
        folder.mkdir()
        super().__init__(folder, Time)
        self.conn = self.app.conn
        begin(self.conn, number)
        self.step = Step(self.conn)
        self.made = 0  # plans it made itself
        self.fast = 0.0  # how many seconds ahead its clock is
        self.page.link.clock_ms = lambda: int((self.app.now_utc * 60 + Time.now + self.fast) * 1000)

    def makes_its_plan(self) -> None:
        self.wait()
        while self.other.jobs:
            self.planned()
            self.made += 1
            self.wait()

    def soon(self) -> None:
        """What's due in the next few seconds."""
        while (after := self.page.planning()) is not None and after < 10:
            Time.now += after
        while self.other.jobs:
            self.planned()
            self.made += 1

    def sends(self) -> bytes | None:
        sent = self.page.to_send()
        if sent is not None:
            self.page.arrived()
        return sent

    def shown(self) -> list[tuple[str, str, str]]:
        return [(b["title"], b["start"], b["end"]) for b in self.ask("plan")["blocks"]]


@pytest.fixture
def two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Device]:
    monkeypatch.setattr(worker.time, "monotonic", lambda: Time.now)
    laptop, phone = Device(tmp_path / "laptop", 7), Device(tmp_path / "phone", 8)
    laptop.makes_its_plan()
    phone.makes_its_plan()
    join(laptop, phone)
    settled([laptop, phone])
    Time.now += WAIT_S
    settled([laptop, phone])
    for d in (laptop, phone):
        d.made = 0
        d.told.clear()
    return [laptop, phone]


def join(first: Device, *others: Device, bring: bool = True) -> None:
    """As a device does with its nine words: it's sent all there is, by whoever has said it."""
    if not first.step.joined():
        with first.page.services.connection() as conn:
            first.page.link.begin(conn, "Alex's laptop")
    said = [first.sends()]
    assert said[0] is not None
    for other in others:
        with other.page.services.connection() as conn:
            other.page.link.join(conn, said, f"Alex's {other.step.device}", bring)  # type: ignore[arg-type]


def share(devices: list[Device]) -> None:
    for d in devices:
        if (sent := d.sends()) is not None:
            for other in devices:
                if other is not d:
                    other.page.heard(sent)


def settled(devices: list[Device]) -> None:
    """A few seconds of everyone at once, until nobody has anything to say."""
    for _ in range(6):
        for d in devices:
            d.soon()
        share(devices)


def fresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *names: str) -> list[Device]:
    monkeypatch.setattr(worker.time, "monotonic", lambda: Time.now)
    return [Device(tmp_path / name, 7 + n) for n, name in enumerate(names)]


@pytest.mark.parametrize("bring", [True, False])
def test_a_device_joins_with_what_it_has_or_without(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bring: bool
) -> None:
    """"Join and bring them", "Join without them"."""
    laptop, phone = fresh(tmp_path, monkeypatch, "laptop", "phone")
    laptop.do("settings_set", key="clock", value="24h")
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.makes_its_plan()
    phone.do("add", text="milk ~15m")
    phone.do("settings_set", key="school", value=False)
    phone.makes_its_plan()
    join(laptop, phone, bring=bring)
    settled([laptop, phone])
    assert {i["title"] for i in phone.ask("items")} == {i["title"] for i in laptop.ask("items")} == \
        ({"essay", "milk"} if bring else {"essay"})  # fmt: skip
    settings = phone.ask("settings")
    assert (settings["clock"], settings["school"]) == ("24h", True)  # the first one's, for all
    assert laptop.shown() == phone.shown()
    for d in (laptop, phone):
        assert d.page.link.names(d.conn) == {"7": "Alex's laptop", "8": "Alex's 8"}
    for d in (laptop, phone):
        as_it_says(d)
    assert week(laptop) == week(phone)


def test_joining_shows_the_plan_there_is_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    laptop, phone = fresh(tmp_path, monkeypatch, "laptop", "phone")
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.makes_its_plan()
    phone.makes_its_plan()
    phone.made = 0
    join(laptop, phone, bring=False)
    assert phone.shown() == laptop.shown() != []


def test_a_repeat_and_a_tag_both_had_are_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    laptop, phone = fresh(tmp_path, monkeypatch, "laptop", "phone")
    for d in (laptop, phone):
        name = "School" if d is laptop else "school"
        d.do("area_add", name=name)
        d.do("add", title=f"Reading {d.step.device}", duration_min=30, area=name)
        d.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=690, due_offset_min=840,
             min_min=20, ideal_min=30, max_min=45)  # fmt: skip
    phone.do("series_add", title="Gym", duration_min=60, every="day")
    phone.do("area_add", name="Band")
    join(laptop, phone)
    settled([laptop, phone])
    assert week(laptop) == week(phone)
    for d in (laptop, phone):
        as_it_says(d)
        assert sorted(a["name"] for a in d.app.table("areas")) == ["Band", "School"]
        titles = [json.loads(s["template"])["title"] for s in d.app.table("series")]
        assert sorted(titles) == ["Gym", "Lunch"]
        reading = [i["area_id"] for i in d.app.table("items") if i["title"].startswith("Reading")]
        assert len(reading) == 2 and len(set(reading)) == 1


def test_one_plans_and_both_show_it(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    settled(two)
    assert laptop.shown() == phone.shown() != []
    assert (laptop.made, phone.made) == (1, 0)
    assert phone.plans() == 1  # it's told, so its page shows it
    assert week(laptop) == week(phone)


@pytest.mark.parametrize("fast", [-36_000, 36_000])
def test_a_plan_is_taken_whatever_the_clocks_say(two: list[Device], fast: float) -> None:
    """The laptop's clock is ten hours behind or ahead of the phone's: each plan is newer than the one before it."""
    laptop, phone = two
    laptop.fast = fast
    for n, d in enumerate((laptop, phone, laptop, laptop, phone)):
        d.do("add", text=f"essay {n} due wed 17:00 ~1h")
        settled(two)
        assert laptop.shown() == phone.shown()
        assert len(laptop.blocks()) == n + 1


def test_the_phones_change_is_planned_by_the_phone(two: list[Device]) -> None:
    laptop, phone = two
    phone.do("add", text="essay due tue 17:00 ~2h")
    settled(two)
    assert laptop.shown() == phone.shown() != []
    assert (laptop.made, phone.made) == (0, 1)


def test_one_that_hears_no_plan_makes_its_own_and_passes_it_on(two: list[Device]) -> None:
    """The laptop was closed before it had planned."""
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    said = laptop.sends()
    assert said is not None and "plan" not in unpacked(said)
    after = phone.page.heard(said)
    assert after == pytest.approx(WAIT_S)
    phone.makes_its_plan()
    assert phone.made == 1 and phone.shown() != []
    phone.page.minute()
    laptop.page.heard(phone.sends())  # opened again
    assert laptop.shown() == phone.shown()
    laptop.makes_its_plan()
    assert laptop.made == 0


def test_changed_on_both_while_apart_one_plans_for_both(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.makes_its_plan()
    Time.now += 5
    phone.do("add", text="lab report due wed 17:00 ~1h")
    phone.makes_its_plan()
    laptop.made = phone.made = 0
    settled(two)
    assert laptop.shown() == phone.shown()
    assert {title for title, *_ in laptop.shown()} == {"essay", "lab report"}
    assert (laptop.made, phone.made) == (0, 1)


def test_a_plan_of_another_week_isnt_taken(two: list[Device]) -> None:
    """The laptop's plan came after you'd added something on the phone, which it doesn't know of."""
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.makes_its_plan()
    sent = laptop.sends()
    Time.now += 5
    phone.do("add", text="lab report due wed 17:00 ~1h")
    phone.page.heard(sent)
    assert "essay" not in phone.blocks()
    phone.makes_its_plan()
    assert phone.blocks() == {"essay", "lab report"}


def test_what_doesnt_change_the_plan_makes_no_new_one_anywhere(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    settled(two)
    laptop.made = phone.made = 0
    laptop.do("area_add", name="Band")
    for _ in range(3):
        settled(two)
        Time.now += WAIT_S
    assert (laptop.made, phone.made) == (0, 0)
    assert week(phone)["areas"] == week(laptop)["areas"] != []


def test_what_didnt_arrive_is_sent_again(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    assert laptop.page.to_send() is not None  # no internet
    laptop.do("add", text="lab report due wed 17:00 ~1h")
    settled(two)
    assert week(laptop) == week(phone)
    assert phone.blocks() == {"essay", "lab report"}


def test_its_own_come_back_changes_nothing(two: list[Device]) -> None:
    laptop, _ = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.makes_its_plan()
    sent = laptop.sends()
    laptop.told.clear()
    laptop.page.heard(sent)
    assert laptop.told == [] and laptop.sends() is None


def test_the_other_devices_page_is_told_at_once(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    phone.page.heard(laptop.sends())
    assert "items.changed" in [event for event, _ in phone.told]
    assert [i["title"] for i in phone.ask("items")] == ["essay"]


def test_time_passing_on_both_keeps_one_plan(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    settled(two)
    for _ in range(6):
        for d in two:
            d.app.now_utc += 30
            d.page.minute()
        settled(two)
        assert laptop.shown() == phone.shown()


def test_a_friday_on_its_own_has_nothing_to_send(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.time, "monotonic", lambda: Time.now)
    alone = Device(tmp_path / "alone", 7)
    alone.do("add", text="essay due tue 17:00 ~2h")
    alone.makes_its_plan()
    assert alone.page.to_send() is None
    assert alone.app.table("in_step") == alone.app.table("touched") == []


@pytest.mark.parametrize("seed", range(4))
def test_any_day_with_two_devices_ends_with_one_plan(two: list[Device], seed: int) -> None:
    """Changed at random on both, now with internet and now without."""
    rng = random.Random(seed)
    names = iter(range(1000))
    for _ in range(12):
        d = rng.choice(two)
        there = [i["id"] for i in d.ask("items")]
        kind = rng.choice(["add", "add", "edit", "done", "pin"]) if there else "add"
        said: dict[str, Any] = {"id": rng.choice(there)} if there and kind != "add" else {}
        if kind == "add":
            said = {"title": f"Work {next(names)}", "duration_min": rng.choice([30, 60, 120]),
                    "due": "2026-10-21T17:00"}  # fmt: skip
        elif kind == "edit":
            said |= {"duration_min": rng.choice([30, 90])}
        elif kind == "pin":
            said |= {"start": f"2026-10-20T{rng.randrange(10, 16)}:00"}
        d.page.answer("POST", f"/api/c/{kind}", json.dumps(said), {})
        Time.now += rng.choice([1, 5, 60])
        if rng.random() < 0.6:
            d.soon()
        if rng.random() < 0.5:
            share(two)
    for _ in range(3):
        settled(two)
        Time.now += WAIT_S
    settled(two)
    laptop, phone = two
    assert week(laptop) == week(phone)
    assert laptop.shown() == phone.shown()
    for d in two:
        as_it_says(d)
