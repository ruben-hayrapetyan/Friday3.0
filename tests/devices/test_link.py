"""Your devices, each a page of Friday, through a postbox that runs here (server/link.py, server/post.py): joining, one
plan on all of them, and what becomes of letters that are late, lost or not to be read."""

import json
import random
import zlib
from collections.abc import Callable, Iterator
from hashlib import blake2b
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient

from friday.core import among
from friday.core.items import FieldError
from friday.core.numbers import begin
from friday.core.problems import kept
from friday.devices.changes import TABLES, Step
from friday.devices.postbox import INVITED_S, YEAR, served
from friday.planner.store import kv_get
from friday.server import link, worker
from friday.server.carrier import Carrier, seal
from friday.server.link import OVER, WAIT_S, packed
from friday.server.post import LONGEST_S, UNREACHED, UPDATED_S, Between, Fetch, Open, Pair, Post, Seal
from tests.devices.devices import as_it_says, week
from tests.page.test_planner import Here


class Time:
    now = 1000.0


class NoInternet:
    def request(self, *_: Any, **__: Any) -> httpx.Response:
        raise httpx.ConnectError("no internet")


class Carried:
    """What a device does at the postbox (server/post.py), each to its end."""

    def __init__(self, post: Post, at: Any) -> None:
        self.post, self.at = post, at

    def invite(self, name: str) -> dict[str, Any]:
        return Carrier(self.at).run(self.post.invite(name, "https://friday.example/"))

    def __getattr__(self, name: str) -> Any:
        return lambda *given, **more: Carrier(self.at).run(getattr(self.post, name)(*given, **more))


class Device(Here):
    """A page of Friday with a number among your devices. `conn` and `step` as tests/devices/devices.py reads them."""

    def __init__(self, folder: Path, number: int, postbox: TestClient) -> None:
        folder.mkdir()
        super().__init__(folder, Time)
        self.conn = self.app.conn
        begin(self.conn, number)
        self.step = Step(self.conn)
        self.made = 0  # plans it made itself
        self.fast = 0.0  # how many seconds ahead its clock is
        self.link = self.page.devices.post.link
        self.link.clock_ms = lambda: int((self.app.now_utc * 60 + Time.now + self.fast) * 1000)
        self.post = Carried(self.page.devices.post, postbox)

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

    def state(self) -> dict[str, Any]:
        return self.link.state(self.conn)

    def shown(self) -> list[tuple[str, str, str]]:
        return [(b["title"], b["start"], b["end"]) for b in self.ask("plan")["blocks"]]


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


class Around:
    """Devices and the postbox between them."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.clock, self.numbers = folder, Clock(), iter(range(7, 100))
        self.client = TestClient(served(folder / "postbox.db", self.clock))

    def device(self) -> Device:
        number = next(self.numbers)
        return Device(self.folder / str(number), number, self.client)

    def letters(self, device: Device) -> list[bytes | None]:
        """All that's at the postbox for this device's box, opened."""
        keys = device.link.keys(device.conn)
        assert keys is not None
        return [said for _, said in device.post.letters(keys, 0, 0)[1]]


@pytest.fixture
def around(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Around]:
    monkeypatch.setattr(worker.time, "monotonic", lambda: Time.now)
    around = Around(tmp_path)
    with around.client:
        yield around


@pytest.fixture
def two(around: Around) -> list[Device]:
    laptop, phone = around.device(), around.device()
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
    """Nine words read off the first and typed on each of the others."""
    for other in others:
        whose = other.post.look(" ".join(first.post.invite("Laptop")["words"]))
        assert whose["name"] == first.link.names(first.conn)[str(first.step.device)]
        other.post.join("Phone", bring)


def words(device: Device) -> str:
    return " ".join(device.post.invite("Laptop")["words"])


def share(devices: list[Device]) -> None:
    for d in devices:
        d.post.send()
    for d in devices:
        d.post.hear(0)


def settled(devices: list[Device]) -> None:
    """A few seconds of everyone at once, until nobody has anything to say."""
    for _ in range(6):
        for d in devices:
            d.soon()
        share(devices)


@pytest.mark.parametrize("smaller", [True, False])
def test_a_plan_for_this_week_is_taken_whatever_one_for_the_week_before_said(around: Around, smaller: bool) -> None:
    """The laptop planned its own week in the very moment the phone joined and planned both of theirs."""
    laptop, phone = sorted((around.device(), around.device()), key=lambda d: d.step.device, reverse=not smaller)
    laptop.do("add", text="essay due tue 17:00 ~2h")
    phone.do("add", text="milk ~15m")
    join(laptop, phone)
    phone.makes_its_plan()
    Time.now += 5
    laptop.makes_its_plan()
    laptop.post.send()
    laptop.made = 0
    settled([laptop, phone])
    assert laptop.blocks() == phone.blocks() == {"essay", "milk"} and laptop.made == 0


@pytest.mark.parametrize("bring", [True, False])
def test_a_device_joins_with_what_it_has_or_without(around: Around, bring: bool) -> None:
    """ "Join and bring them", "Join without them"."""
    laptop, phone = around.device(), around.device()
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
        assert d.link.names(d.conn) == {"7": "Laptop", "8": "Phone"}
    for d in (laptop, phone):
        as_it_says(d)
    assert week(laptop) == week(phone)


def test_joining_shows_the_plan_there_is_at_once(around: Around) -> None:
    laptop, phone = around.device(), around.device()
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.makes_its_plan()
    phone.makes_its_plan()
    phone.made = 0
    join(laptop, phone, bring=False)
    assert phone.shown() == laptop.shown() != []


@pytest.mark.parametrize("planned", [True, False])
def test_what_it_brings_is_planned_too(around: Around, planned: bool) -> None:
    """It shows the others' plan at once, and that has none of what's brought: it plans for all of them then, once."""
    laptop, phone = around.device(), around.device()
    laptop.do("add", text="essay due tue 17:00 ~2h")
    if planned:
        laptop.makes_its_plan()
    phone.do("add", text="buy strings due wed 17:00 ~1h")
    phone.makes_its_plan()
    laptop.made = phone.made = 0
    join(laptop, phone)
    settled([laptop, phone])
    assert laptop.shown() == phone.shown()
    assert phone.blocks() == {"essay", "buy strings"}
    assert phone.made == 1 and laptop.made == (not planned)


def test_a_repeat_and_a_tag_both_had_are_one(around: Around) -> None:
    laptop, phone = around.device(), around.device()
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


def led_to(device: Device) -> list[str]:
    return [i["command"] for i in device.ask("changes")["inputs"]]


@pytest.mark.parametrize("busy", [0, 1], ids=["laptop", "phone"])
def test_what_led_to_a_plan_is_what_was_done_since_the_one_before_whoever_made_that(
    two: list[Device], busy: int
) -> None:
    """A plan says up to which of your changes it goes, by its maker's own count of them. Taken by another device it
    was read by that one's count: where it had more, the next plan there said nothing led to it, and didn't learn from
    a block you moved; where it had fewer, it said days of changes had (26 Dec)."""
    does, other = two[busy], two[1 - busy]
    for n in range(12):
        does.do("add", title=f"Errand {n}", duration_min=30)
    settled(two)
    does.do("add", title="Essay", duration_min=60, due="2026-10-22T17:00")
    settled(two)
    for d in (other, does, other):
        essay = next(i["id"] for i in d.app.table("items") if i["title"] == "Essay")
        learned = len(d.app.table("comparisons"))
        d.do(
            "pin",
            id=essay,
            start=f"2026-10-2{two.index(d)}T1{len(d.app.table('command_log')) % 8}:00",
            kind="preferred",
        )
        d.makes_its_plan()
        assert led_to(d) == ["pin"]
        assert len(d.app.table("comparisons")) == learned + 1, "you moved it: that's how you like it"
        settled(two)
        assert led_to(two[0]) == led_to(two[1]) == ["pin"]


def test_one_that_hears_no_plan_makes_its_own_and_passes_it_on(two: list[Device]) -> None:
    """The laptop was closed before it had planned."""
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.post.send()
    phone.post.hear(0)
    assert phone.page.planning() == pytest.approx(WAIT_S)
    phone.makes_its_plan()
    assert phone.made == 1 and phone.shown() != []
    phone.page.minute()
    phone.post.send()
    laptop.post.hear(0)  # opened again
    assert laptop.shown() == phone.shown()
    laptop.makes_its_plan()
    assert laptop.made == 0


def pressed_a_rule(device: Device, essay: int) -> None:
    device.do("rule_add", text="avoid work after 9pm")


def switched_pace(device: Device, essay: int) -> None:
    device.do("pace", name="Easy")


def paced_a_project(device: Device, essay: int) -> None:
    device.do("project_set", id=essay, pacing="front")


def rule_then_pace(device: Device, essay: int) -> None:
    pressed_a_rule(device, essay)
    device.post.send()
    switched_pace(device, essay)


def renamed_it(device: Device, essay: int) -> None:
    """Its rule says its new name, and holds as it did."""
    device.do("edit", id=essay, title="Essay on Hume")


@pytest.mark.parametrize(
    ("press", "held"),
    [(pressed_a_rule, 0.0), (switched_pace, 0.2), (paced_a_project, 0.0), (rule_then_pace, 0.2), (renamed_it, None)],
)
def test_a_plan_asked_for_on_one_and_made_on_the_other_isnt_held_where_it_was(
    two: list[Device], press: Callable[[Device, int], None], held: float | None
) -> None:
    """A rule changed on the phone, put away before it had planned: the laptop's plan follows the rule once, as the
    phone's would have."""
    laptop, phone = two
    laptop.do("add", title="Essay", preset="Project", duration_min=300, due="2026-10-30T17:00")
    essay = next(i["id"] for i in laptop.ask("items") if i["title"] == "Essay")
    laptop.do("project_set", id=essay, early_days=2)
    settled(two)
    press(phone, essay)
    phone.post.send()
    laptop.post.hear(0)
    assert kv_get(laptop.conn, "next_stability") == held
    laptop.makes_its_plan()
    assert kv_get(laptop.conn, "next_stability") is None
    settled(two)
    assert kv_get(phone.conn, "next_stability") is None and laptop.shown() == phone.shown()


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
    laptop.post.send()
    Time.now += 5
    phone.do("add", text="lab report due wed 17:00 ~1h")
    phone.post.hear(0)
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
    there, laptop.post.at = laptop.post.at, NoInternet()
    assert laptop.post.send() is False
    assert [laptop.post.hear() for _ in range(7)] == [2, 4, 8, 16, 32, LONGEST_S, LONGEST_S]  # when to try again
    assert laptop.page.devices.post.devices()["reached"] is False
    laptop.post.at = there
    assert laptop.post.hear(0) == 0 and laptop.page.devices.post.devices()["reached"] is True
    laptop.do("add", text="lab report due wed 17:00 ~1h")
    settled(two)
    assert week(laptop) == week(phone)
    assert phone.blocks() == {"essay", "lab report"}


def test_its_own_come_back_changes_nothing(two: list[Device]) -> None:
    laptop, _ = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.makes_its_plan()
    laptop.post.send()
    laptop.told.clear()
    laptop.link.keep(laptop.conn, heard=0)  # as when others wrote meanwhile: it reads its own too
    laptop.post.hear(0)
    assert laptop.told == [] and laptop.state()["heard"] > 0


def test_what_it_sent_itself_isnt_fetched_again(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.post.send()
    keys, heard = laptop.link.keys(laptop.conn), laptop.state()["heard"]
    assert keys is not None and laptop.post.letters(keys, heard, 0)[1] == []
    laptop.do("add", text="milk")
    phone.do("add", text="bread")
    phone.post.send()
    laptop.post.send()  # after one it hasn't read
    assert laptop.state()["heard"] == heard
    settled(two)
    assert week(laptop) == week(phone)


def test_the_other_devices_page_is_told_at_once(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.post.send()
    phone.post.hear(0)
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


def test_a_friday_on_its_own_has_nothing_to_send(around: Around) -> None:
    alone = around.device()
    alone.do("add", text="essay due tue 17:00 ~2h")
    alone.makes_its_plan()
    alone.page.minute()
    alone.post.at = None  # nothing's asked of any postbox
    assert alone.post.send() is True and alone.post.hear() == LONGEST_S
    assert {r["name"] for r in alone.app.table("among")} == {"own", "number"}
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


# ---- the nine words ----


def test_the_words_are_good_once_for_fifteen_minutes(around: Around) -> None:
    laptop, phone, tablet = around.device(), around.device(), around.device()
    words = " ".join(laptop.post.invite("Laptop")["words"])
    phone.post.look(words)
    with pytest.raises(FieldError, match=OVER):
        tablet.post.look(words)
    phone.post.join("Phone", bring=False)
    words = " ".join(laptop.post.invite("Laptop")["words"])
    around.clock.now += INVITED_S + 1
    with pytest.raises(FieldError, match=OVER):
        tablet.post.look(words)
    with pytest.raises(FieldError, match=OVER):
        tablet.post.join("Tablet", bring=True)  # with no words that were good
    assert tablet.step.joined() is False


def test_words_are_read_however_theyre_typed(around: Around) -> None:
    laptop, phone = around.device(), around.device()
    words = laptop.post.invite("Laptop")["words"]
    assert len(words) == 9  # what's mistyped doesn't use them up
    with pytest.raises(FieldError, match="“frend” isn't one of the words"):
        phone.post.look(" ".join([*words[:4], "frend", *words[5:]]))
    with pytest.raises(FieldError, match="That's 8 words. There are nine"):
        phone.post.look(" ".join(words[:8]))
    assert phone.post.look("  " + ",\n".join(w.title() for w in words) + ". ")["name"] == "Laptop"


def test_it_says_how_many_to_dos_are_here_already(around: Around) -> None:
    laptop, phone = around.device(), around.device()
    for text in ("essay due tue 17:00 ~2h", "milk", "Statistics MWF 10-10:50", "Study group tue 19:00-21:00"):
        phone.do("add", text=text)
    phone.do("series_add", title="Gym", duration_min=60, every="day")
    phone.do("done", id=phone.do("add", text="bread")["result"]["item"]["id"])
    phone.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=690, due_offset_min=840,
             min_min=20, ideal_min=30, max_min=45)  # fmt: skip
    here = {"name": "Laptop", "todos": 3, "events": 2}  # the Gym is one, and so is Statistics
    assert phone.post.look(words(laptop)) == here


@pytest.mark.parametrize("bring", [True, False])
def test_one_that_asked_for_words_of_its_own_can_still_join(around: Around, bring: bool) -> None:
    """Add a device was pressed on the new one: nobody typed its words."""
    laptop, phone = around.device(), around.device()
    laptop.do("add", text="essay due tue 17:00 ~2h")
    phone.do("add", text="milk")
    phone.post.invite("Phone")
    phone.do("add", text="bread")
    join(laptop, phone, bring=bring)
    settled([laptop, phone])
    assert week(laptop) == week(phone)
    assert {i["title"] for i in laptop.ask("items")} == ({"essay", "milk", "bread"} if bring else {"essay"})
    for d in (laptop, phone):
        as_it_says(d)
        assert d.link.names(d.conn) == {"7": "Laptop", "8": "Phone"}


def test_no_two_invitations_are_alike(around: Around) -> None:
    laptop = around.device()
    said = [tuple(laptop.post.invite("Laptop")["words"]) for _ in range(20)]
    assert len(set(said)) == 20


def test_a_device_in_step_takes_no_other_invitation(two: list[Device], around: Around) -> None:
    laptop, phone = two
    stranger = around.device()
    for words in (laptop.post.invite("Laptop")["words"], stranger.post.invite("Another")["words"]):
        with pytest.raises(FieldError, match="in step with others already"):
            phone.post.look(" ".join(words))


def test_an_invitation_with_no_internet_leaves_both_as_they_were(around: Around) -> None:
    laptop, phone = around.device(), around.device()
    words = " ".join(laptop.post.invite("Laptop")["words"])
    phone.post.at, there = NoInternet(), phone.post.at
    with pytest.raises(FieldError, match=UNREACHED):
        phone.post.look(words)
    phone.post.at = there
    assert phone.step.joined() is False
    assert phone.post.look(words) == {"name": "Laptop", "todos": 0, "events": 0}


def test_devices_of_one_name_are_told_apart(around: Around) -> None:
    laptop, *phones = [around.device() for _ in range(4)]
    join(laptop, *phones)
    settled([laptop, *phones])
    named = {"7": "Laptop", "8": "Phone", "9": "Phone 2", "10": "Phone 3"}
    for d in (laptop, *phones):
        assert d.link.names(d.conn) == named


# ---- the postbox between them ----


def test_the_postbox_cant_read_any_of_it(two: list[Device], around: Around) -> None:
    laptop, _ = two
    laptop.do("add", text="Zeppelin essay due tue 17:00 ~2h")
    settled(two)
    keys, secret = laptop.link.keys(laptop.conn), among.get(laptop.conn, among.SECRET)
    assert keys is not None
    kept = b"".join(p.read_bytes() for p in around.folder.glob("postbox.db*"))
    assert len(kept) > 1000
    for known in (keys.key, keys.address, secret):
        assert known.encode() not in kept and bytes.fromhex(known) not in kept
    assert b"Zeppelin" not in kept
    assert any(b"Zeppelin" in zlib.decompress(said or b"") for said in around.letters(laptop))


def test_three_devices_end_the_same(around: Around) -> None:
    devices = [around.device() for _ in range(3)]
    devices[0].do("add", text="essay due tue 17:00 ~2h")
    join(*devices)
    for n, d in enumerate(devices):
        Time.now += 5
        d.do("add", text=f"reading {n} due wed 17:00 ~1h")
    settled(devices)
    Time.now += WAIT_S
    settled(devices)
    assert week(devices[0]) == week(devices[1]) == week(devices[2])
    assert devices[0].shown() == devices[1].shown() == devices[2].shown()
    assert devices[0].blocks() == {"essay", "reading 0", "reading 1", "reading 2"}


def test_many_letters_become_one(two: list[Device], around: Around, monkeypatch: pytest.MonkeyPatch) -> None:
    """So a device that joins later, or was away for a month, doesn't read a thousand."""
    monkeypatch.setattr(link, "MANY", 12)
    laptop, phone = two
    for n in range(30):
        d = two[n % 2]
        Time.now += 5
        d.do("add", text=f"reading {n} due wed 17:00 ~15m")
        share(two)
        assert len(around.letters(laptop)) <= 14
    settled(two)
    assert week(laptop) == week(phone)
    tablet = around.device()
    join(phone, tablet)
    settled([laptop, phone, tablet])
    assert week(tablet) == week(laptop) == week(phone)
    as_it_says(tablet)


@pytest.mark.parametrize("more", [0, 60])
def test_a_box_that_was_lost_is_told_everything_again(two: list[Device], around: Around, more: int) -> None:
    """Nobody opened Friday for a year. `more`: the new box has more letters than the phone had read of the old one,
    which it mustn't take for read."""
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    settled(two)
    around.clock.now += 2 * YEAR
    stranger = around.device()
    stranger.post.invite("Another")
    laptop.do("add", text="lab report due wed 17:00 ~1h")
    for n in range(more):
        laptop.do("add", text=f"reading {n}")
        laptop.post.send()
    phone.do("add", text="milk")
    settled(two)
    assert week(laptop) == week(phone)
    assert {"essay", "lab report", "milk"} <= {i["title"] for i in laptop.ask("items")}
    tablet = around.device()
    join(phone, tablet)
    assert {i["title"] for i in tablet.ask("items")} == {i["title"] for i in laptop.ask("items")}


def test_one_device_left_tells_what_the_other_said_too(two: list[Device], around: Around) -> None:
    """The phone was lost with the box: the laptop's all there is of what was added on it."""
    laptop, phone = two
    phone.do("add", text="milk")
    settled(two)
    around.clock.now += 2 * YEAR
    around.device().post.invite("Another")
    settled([laptop])
    tablet = around.device()
    join(laptop, tablet)
    assert [i["title"] for i in tablet.ask("items")] == ["milk"]


def bad(kind: str, key: str) -> bytes:
    if kind == "sealed by another":
        return seal("ab" * 32, packed({}))
    if kind == "cut short":
        return seal(key, b"hello")[:20]
    return seal(key, b"not a letter" if kind == "no letter" else packed({"v": 1, "device": 99}))


@pytest.mark.parametrize("kind", ["sealed by another", "cut short", "no letter", "says nothing"])
def test_a_letter_that_cant_be_read_doesnt_stop_the_next(two: list[Device], around: Around, kind: str) -> None:
    laptop, phone = two
    keys = laptop.link.keys(laptop.conn)
    assert keys is not None
    around.client.post("/post/letters", content=bad(kind, keys.key), headers={"authorization": keys.address})
    for _ in range(3):
        phone.post.hear(0)
    assert len(kept(phone.conn, 1)) == 1, "read once, though nothing came after it yet"
    laptop.do("add", text="essay due tue 17:00 ~2h")
    settled(two)
    assert week(laptop) == week(phone) and phone.blocks() == {"essay"}
    assert kept(phone.conn, 1)[-1]["what"] == "A letter from another device of yours couldn't be read"


def test_a_newer_fridays_letter_waits_until_this_one_is_updated(
    two: list[Device], monkeypatch: pytest.MonkeyPatch
) -> None:
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    monkeypatch.setattr(link, "VERSION", 2)
    laptop.post.send()
    monkeypatch.setattr(link, "VERSION", 1)
    was = phone.state()["heard"]
    for _ in range(2):
        assert phone.post.hear(0) == UPDATED_S
    assert phone.state()["heard"] == was and phone.ask("items") == []
    monkeypatch.setattr(link, "VERSION", 2)
    settled(two)
    assert week(laptop) == week(phone) and phone.blocks() == {"essay"}


def test_what_a_letter_holds_is_what_its_version_says() -> None:
    """A table or a column told in letters that an older Friday doesn't know would be dropped there without a word: when
    this fails, add one to link.VERSION and put the new shape here."""
    shape = json.dumps({name: [t.key, sorted(t.parts)] for name, t in sorted(TABLES.items())})
    assert (link.VERSION, blake2b(shape.encode(), digest_size=4).hexdigest()) == (1, "33254dee")


@pytest.mark.parametrize("later", [0, 1])
def test_a_to_do_of_a_kind_removed_meanwhile_is_of_another(two: list[Device], later: int) -> None:
    """Added on one device while the other removed its kind: both have it, of a kind there is."""
    remover, adder = two[later], two[1 - later]
    two[0].do("kind_add", name="Checkup", like="Errand")
    settled(two)
    adder.do("add", title="Teeth", duration_min=30, preset="Checkup")
    adder.do("series_add", title="Eyes", duration_min=30, every="week", preset="Checkup")
    remover.do("kind_remove", name="Checkup", move_to="Errand")
    settled(two)
    assert week(two[0]) == week(two[1])
    for d in two:
        kinds = set(d.app.do("settings")["presets"])
        assert "Checkup" not in kinds and {i["preset"] for i in d.app.table("items")} <= kinds
        assert {json.loads(s["template"])["preset"] for s in d.app.table("series")} <= kinds
        d.app.do("edit", id=next(i["id"] for i in d.app.table("items") if i["title"] == "Teeth"), notes="floss")


# ---- backups ----


def test_a_backup_has_no_secret_in_it(two: list[Device], tmp_path: Path) -> None:
    laptop, _ = two
    copy = Path(laptop.page.to_save())
    secret = among.get(laptop.conn, among.SECRET)
    assert secret.encode() in b"".join(p.read_bytes() for p in (tmp_path / "7").glob("friday.db*"))
    assert secret.encode() not in copy.read_bytes()


def test_going_back_to_a_backup_is_a_change_like_any_other(two: list[Device]) -> None:
    """Also to one from before the devices were joined: they stay in step, and the others go back with it."""
    laptop, phone = two
    laptop.do("add", text="essay due tue 17:00 ~2h")
    settled(two)
    target = Path(laptop.page.chosen())
    target.write_bytes(Path(laptop.page.to_save()).read_bytes())
    Time.now += 60
    phone.do("add", text="milk")
    settled(two)
    Time.now += 60
    laptop.do("backup_restore", file=target.name)
    settled(two)
    assert week(laptop) == week(phone)
    assert [i["title"] for i in phone.ask("items")] == ["essay"]


# ---- as Settings → Devices asks for them, in a page (page/devices.py) ----


def asked(device: Device, name: str = "", /, **given: Any) -> tuple[int, Any]:
    status, said = Carrier(device.post.at).run(by_hand(device, name, given))
    return status, json.loads(said)


def by_hand(device: Device, name: str, given: dict[str, Any]) -> Any:
    """As the page's worker does it: each step's kind and what it needs, and its answer as JavaScript has it."""
    going = device.page.devices.asked("POST", f"/api/devices/{name}".rstrip("/"), json.dumps(given))
    kind, *what = going.next()
    while kind != "done":
        came = yield {"fetch": Fetch, "seal": Seal, "open": Open, "pair": Pair, "between": Between}[kind](*what)
        had = [c if isinstance(c, int) else memoryview(c) for c in came] if isinstance(came, tuple) else None
        came = had or (came and memoryview(came))
        kind, *what = going.next(came)
    return what[0]


def test_settings_adds_a_device_and_says_what_goes_wrong(around: Around) -> None:
    laptop, phone = around.device(), around.device()
    alone = {"joined": False, "id": None, "here": None, "others": [], "reached": None}
    assert asked(laptop) == (200, alone) == asked(phone)
    status, said = asked(laptop, "invite", name="Windows computer", at="https://friday.example/")
    assert status == 200 and len(said["words"]) == 9 and said["minutes"] == 15 and said["svg"].startswith("<svg")
    phone.do("add", text="milk")
    said_no = {"field": "words", "message": "words: That's 2 words. There are nine"}
    assert asked(phone, "look", words="able acid") == (422, said_no)
    assert asked(phone, "join", name="iPhone", bring=True)[0] == 422
    assert asked(phone, "look", words=" ".join(said["words"])) == (
        200,
        {"name": "Windows computer", "todos": 1, "events": 0},
    )
    status, said = asked(phone, "join", name="iPhone", bring=True)
    other = {"id": "7", "name": "Windows computer", "ago_s": None, "in_step": False}
    assert (status, said) == (200, {"joined": True, "id": "8", "here": "iPhone", "others": [other], "reached": None})
    laptop.post.hear(0)
    status, said = asked(laptop)
    assert (status, said["here"], [o["name"] for o in said["others"]]) == (200, "Windows computer", ["iPhone"])
    assert [i["title"] for i in laptop.ask("items")] == ["milk"]
    laptop.post.at = NoInternet()
    status, said = asked(laptop, "invite", name="Windows computer", at="https://friday.example/")
    assert status == 422 and said["message"] == f"words: {UNREACHED}"
