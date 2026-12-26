"""A device removed, or one that leaves (27 Dec, the user: "if u remove a phone why would u want anythign to be on it"):
the one you removed has nothing of yours left, one that left keeps its week as its own, and the others go on together,
where neither hears them. And what Settings → Devices says of each: its name, and when it was last heard from."""

import json
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from friday.core import among
from friday.core.items import FieldError
from friday.planner.elsewhere import CALENDARS_OF
from friday.planner.store import kv_get, kv_set
from friday.server.carrier import Carrier, opened
from friday.server.link import OVER, unpacked
from friday.server.post import UNREACHED
from tests.devices.devices import as_it_says, week
from tests.devices.test_link import Around, Device, NoInternet, Time, around, asked, join, settled, share, words

__all__ = ["around"]


@pytest.fixture
def three(around: Around) -> list[Device]:
    """A laptop, a phone and a tablet, numbered 7, 8 and 9."""
    laptop, phone, tablet = (around.device() for _ in range(3))
    laptop.do("add", text="essay due tue 17:00 ~2h")
    laptop.do("add", title="Dentist", start="2026-10-20T14:00", end="2026-10-20T15:00")
    join(laptop, phone)
    join(laptop, tablet)
    settled([laptop, phone, tablet])
    return [laptop, phone, tablet]


def listed(device: Device) -> list[str]:
    """What's in its week still, events too."""
    return sorted(i["title"] for i in device.app.table("items") if i["status"] == "todo")


def titles(device: Device) -> set[str]:
    return set(listed(device))


def item(device: Device, title: str) -> dict[str, Any]:
    return next(i for i in device.app.table("items") if i["title"] == title)


def others(device: Device) -> list[str]:
    return [o["name"] for o in device.page.devices.post.devices()["others"]]


def in_step(*devices: Device) -> None:
    """They go on together: what one changes, all have, in one plan."""
    settled([*devices])
    for n, d in enumerate(devices):
        d.do("add", text=f"errand {n} of {d.step.device} due wed 17:00 ~30m")
        settled([*devices])
    for d in devices:
        as_it_says(d)
        assert week(d) == week(devices[0]) and d.shown() == devices[0].shown() != []


def kept_of(device: Device) -> bytes:
    """All that's in this device's files."""
    return b"".join(p.read_bytes() for p in Path(device.page.services.db_path).parent.rglob("*") if p.is_file())


def as_new(device: Device) -> None:
    """Nothing of anyone's week, nor of your devices, is left on it."""
    assert all(device.app.table(t) == [] for t in ("items", "series", "areas", "plans", "in_step"))
    assert {c["command"] for c in device.app.table("command_log")} == {"settings_set"}  # as it was set up
    said = device.page.devices.post.devices()
    assert (said["joined"], said["others"]) == (False, [])
    assert not device.ask("setup")["done"]
    for of in (b"essay", b"Dentist", b"Tablet", b"errand"):
        assert of not in kept_of(device), of
    assert among.get(device.conn, among.SECRET) is None and among.get(device.conn, among.PAIR) is None


# ---- removing ----


def test_a_removed_phone_has_nothing_left_on_it(three: list[Device]) -> None:
    laptop, phone, tablet = three
    before = kept_of(phone)
    assert b"essay" in before and b"Dentist" in before
    laptop.post.remove("8")
    assert others(laptop) == ["Phone 2"]
    phone.post.hear(0)
    as_new(phone)
    assert phone.ask("status")["removed"] == "Laptop"  # said once on its page, till you've seen it
    in_step(laptop, tablet)
    assert others(tablet) == ["Laptop"] and titles(phone) == set()


def test_its_page_is_told_so_nothing_of_it_stays_on_the_screen(three: list[Device]) -> None:
    laptop, phone, _ = three
    laptop.post.remove("8")
    phone.told.clear()
    phone.post.hear(0)
    assert "erased" in [event for event, _ in phone.told]


def test_a_removed_phone_begins_anew_as_any_other(three: list[Device]) -> None:
    """Its first week, or your others' again: a device like any new one."""
    laptop, phone, tablet = three
    laptop.post.remove("8")
    phone.post.hear(0)
    phone.post.begin()
    assert phone.ask("status")["removed"] is None
    phone.do("add", text="milk ~15m")
    phone.makes_its_plan()
    assert phone.blocks() == {"milk"}
    assert among.get(phone.conn, among.NUMBER) not in (7, 8, 9)
    share([laptop, tablet])
    join(laptop, phone)
    phone.step = type(phone.step)(phone.conn)
    in_step(laptop, phone, tablet)
    assert "milk" in titles(tablet) and listed(laptop).count("essay") == 1


def test_a_removed_phone_that_joins_again_goes_on_at_once(three: list[Device]) -> None:
    """With no terms to accept again and nothing to set up: that comes along."""
    laptop, phone, tablet = three
    laptop.do("terms_accept", version=laptop.ask("terms")["version"])
    laptop.post.remove("8")
    phone.post.hear(0)
    assert phone.ask("status")["removed"] and phone.ask("terms")["needed"]
    join(laptop, phone)
    assert phone.ask("status")["removed"] is None and not phone.ask("terms")["needed"]
    in_step(*three)


def test_what_you_change_after_it_cant_be_read_with_what_the_phone_has(three: list[Device], around: Around) -> None:
    """Whoever has the phone has its secret: where that leads there's one letter, which says nothing but goodbye."""
    laptop, phone, tablet = three
    had = laptop.link.keys(laptop.conn)
    assert had is not None
    laptop.do("add", text="surprise party due wed 17:00 ~1h")
    laptop.post.remove("8")
    laptop.do("add", text="another secret due wed 17:00 ~1h")
    settled([laptop, tablet])
    left = [said for _, said in laptop.post.letters(had, 0, 0)[1]]
    assert len(left) == 1 and left[0] is not None
    last = unpacked(left[0])
    assert last["gone"] == 8 and sorted(last["next"]) == ["7", "9"] and last["said"] == []
    now = laptop.link.keys(laptop.conn)
    assert now is not None and now.key != had.key and now.address != had.address
    for sealed in last["next"].values():
        assert opened(had.key, bytes.fromhex(sealed)) is None
    assert now.key not in json.dumps(last) and among.get(laptop.conn, among.SECRET) not in json.dumps(last)
    assert len(around.letters(tablet)) > 0


def test_devices_that_were_off_find_out_once_theyre_back(three: list[Device]) -> None:
    """The phone and the tablet were off when you removed the phone, each with something changed on it since."""
    laptop, phone, tablet = three
    phone.do("add", text="on the phone")
    tablet.do("add", text="on the tablet")
    laptop.post.remove("8")
    laptop.do("add", text="on the laptop")
    settled([laptop])
    Time.now += 5 * 86400
    phone.post.send()  # nobody hears it
    phone.post.hear(0)
    tablet.post.send()
    settled([laptop, tablet])
    as_new(phone)
    assert titles(tablet) == titles(laptop) >= {"on the tablet", "on the laptop", "essay"}
    assert "on the phone" not in titles(laptop)
    in_step(laptop, tablet)


def test_one_written_to_meanwhile_is_read_first(three: list[Device], around: Around) -> None:
    """The tablet writes in the very moment the laptop removes the phone: that's in the week still."""
    laptop, phone, tablet = three

    class Meanwhile:
        def request(self, method: str, path: str, **how: Any) -> httpx.Response:
            if "last=" in path and not titles(laptop) >= {"in between"}:
                tablet.do("add", text="in between")
                tablet.post.send()
            return around.client.request(method, path, **how)

    laptop.post.at = Meanwhile()
    laptop.post.remove("8")
    phone.post.hear(0)
    as_new(phone)
    in_step(laptop, tablet)
    assert "in between" in titles(laptop)


def test_when_the_others_never_stop_writing_it_says_so(three: list[Device], around: Around) -> None:
    laptop, phone, tablet = three

    class Always:
        def request(self, method: str, path: str, **how: Any) -> httpx.Response:
            if "last=" in path:
                tablet.do("add", text="one more")
                tablet.post.send()
            return around.client.request(method, path, **how)

    laptop.post.at = Always()
    with pytest.raises(FieldError, match="can't reach"):
        laptop.post.remove("8")
    laptop.post.at = around.client
    in_step(*three)
    assert others(laptop) == ["Phone", "Phone 2"]


def test_the_answer_lost_its_done_all_the_same(three: list[Device], around: Around) -> None:
    laptop, phone, tablet = three

    class Lost:
        def request(self, method: str, path: str, **how: Any) -> httpx.Response:
            said = around.client.request(method, path, **how)
            if "last=" in path:
                laptop.post.at = NoInternet()
                raise httpx.ReadTimeout("no answer")
            return said

    laptop.post.at = Lost()
    with pytest.raises(FieldError, match="can't reach"):
        laptop.post.remove("8")
    laptop.post.at = around.client
    phone.post.hear(0)
    as_new(phone)
    in_step(laptop, tablet)
    assert others(laptop) == ["Phone 2"]


def test_with_no_internet_nobody_is_removed(three: list[Device], around: Around) -> None:
    laptop, phone, _ = three
    laptop.post.at = NoInternet()
    with pytest.raises(FieldError, match=UNREACHED.split(".")[0]):
        laptop.post.remove("8")
    assert others(laptop) == ["Phone", "Phone 2"]
    laptop.post.at = around.client
    in_step(*three)


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_two_that_remove_each_other_the_first_to_say_so_stays(three: list[Device], order: tuple[int, int]) -> None:
    one, other = (three[n] for n in order)
    one.post.remove(str(other.step.device))
    other.post.remove(str(one.step.device))  # it hears first that it's gone itself
    as_new(other)
    in_step(one, three[2])


def test_two_removed_at_once_by_two_are_both_gone(around: Around) -> None:
    laptop, phone, tablet, desktop = (around.device() for _ in range(4))
    laptop.do("add", text="essay due tue 17:00 ~2h")
    join(laptop, phone)
    join(laptop, tablet)
    join(laptop, desktop)
    settled([laptop, phone, tablet, desktop])
    laptop.post.remove("8")
    desktop.post.remove("9")
    for gone in (phone, tablet):
        gone.post.hear(0)
        as_new(gone)
    in_step(laptop, desktop)
    assert others(laptop) == ["Phone 3"] and others(desktop) == ["Laptop"]


def test_one_removed_already_is_no_mistake(three: list[Device]) -> None:
    """Pressed twice, or on two of your devices."""
    laptop, phone, tablet = three
    laptop.post.remove("8")
    secret = among.get(laptop.conn, among.SECRET)
    laptop.post.remove("8")
    tablet.post.remove("8")
    assert among.get(tablet.conn, among.SECRET) == secret == among.get(laptop.conn, among.SECRET)
    in_step(laptop, tablet)


def test_the_last_other_removed_it_goes_on_alone(two_: list[Device]) -> None:
    laptop, phone = two_
    laptop.post.remove("8")
    phone.post.hear(0)
    as_new(phone)
    settled([laptop])
    assert others(laptop) == [] and titles(laptop) == {"essay"}
    join(laptop, phone)
    phone.step = type(phone.step)(phone.conn)
    in_step(laptop, phone)


@pytest.fixture
def two_(around: Around) -> list[Device]:
    laptop, phone = around.device(), around.device()
    laptop.do("add", text="essay due tue 17:00 ~2h")
    join(laptop, phone)
    settled([laptop, phone])
    return [laptop, phone]


def test_nine_words_from_before_a_removal_are_over(three: list[Device], around: Around) -> None:
    """They lead where the phone's secret does."""
    laptop, _, tablet = three
    nine, desktop = words(tablet), around.device()
    laptop.post.remove("8")
    desktop.do("add", text="milk")
    desktop.post.look(nine)
    with pytest.raises(FieldError, match="15 minutes are over"):
        desktop.post.join("Desktop", True)
    assert OVER and titles(desktop) == {"milk"} and not desktop.page.devices.post.devices()["joined"]
    desktop.post.look(words(laptop))
    desktop.post.join("Desktop", True)
    in_step(laptop, tablet, desktop)


def test_one_that_joined_that_very_second_keeps_its_week(three: list[Device], around: Around) -> None:
    """The desktop has read all there was and not yet said it's there, when the laptop removes the phone: nobody made
    a way on for it, and nobody removed it either."""
    laptop, _, tablet = three
    desktop = around.device()
    desktop.do("add", text="milk")
    desktop.post.look(words(laptop))
    desktop.post.at = Before(around, lambda path: "letters?upto" in path, lambda: laptop.post.remove("8"))
    desktop.post.join("Desktop", True)
    desktop.post.hear(0)
    assert titles(desktop) == {"milk", "essay", "Dentist"} and desktop.page.devices.post.devices()["others"] == []
    assert not desktop.page.devices.post.devices()["joined"]
    desktop.post.look(words(laptop))
    desktop.post.join("Desktop", True)
    in_step(laptop, tablet, desktop)
    assert [t for t in listed(laptop) if not t.startswith("errand")] == [
        "Dentist", "essay", "milk"]  # fmt: skip


class Before:
    """The postbox, with something done just before the first letter of a kind gets there."""

    def __init__(self, around: Around, which: Callable[[str], bool], does: Callable[[], Any]) -> None:
        self.around, self.which, self.does = around, which, does

    def request(self, method: str, path: str, **how: Any) -> httpx.Response:
        if self.does and method == "POST" and self.which(path):
            does, self.does = self.does, lambda: None
            does()
        return self.around.client.request(method, path, **how)


def test_a_letter_heard_twice_or_late_does_nothing_more(three: list[Device], around: Around) -> None:
    """A device listens while you press things: both may read the last letter, and one of them late."""
    laptop, phone, tablet = three
    late = {d: d.page.devices.post.hear(0) for d in three}
    first = {d: next(steps) for d, steps in late.items()}  # each asked, and not yet answered
    laptop.post.remove("8")
    came = [around.client.request("GET", f"/post/{f.path}", headers={"authorization": f.address})
            for f in first.values()]  # fmt: skip
    for d in three:
        d.post.hear(0)
    in_step(laptop, tablet)
    before = [week(d) for d in three]
    for (d, steps), answer in zip(late.items(), came, strict=True):
        Carrier(d.post.at).run(goes_on(steps, (200, answer.content)))
    assert [week(d) for d in three] == before
    as_new(phone)
    in_step(laptop, tablet)


def goes_on(steps: Any, reply: Any) -> Any:
    """Steps under way, from the answer to what they asked last."""
    try:
        while True:
            reply = yield steps.send(reply)
    except StopIteration as done:
        return done.value


def test_you_cant_remove_the_one_in_your_hand(three: list[Device]) -> None:
    laptop, *_ = three
    with pytest.raises(FieldError, match="this device"):
        laptop.post.remove("7")
    assert titles(laptop) >= {"essay"}


# ---- its calendars ----


def on_a_calendar(device: Device, title: str) -> int:
    """That event is on the device's "Home" calendar, as it says so to the others."""
    mine = str(device.step.device)
    kv_set(device.conn, CALENDARS_OF, (kv_get(device.conn, CALENDARS_OF, {}) or {}) | {mine: [HOME]})
    item_id = item(device, title)["id"]
    device.conn.execute("INSERT INTO event_places (user_id, item_id, device, calendar, event_id, also, ours) VALUES "
                        "(1, ?, ?, 'home', 'ev1', '[]', 0)", [item_id, mine])  # fmt: skip
    return item_id


HOME = {"id": "home", "name": "Home", "kind": "mac", "on": True, "hidden": False, "writable": True, "saves": True,
        "color": None, "account": "iCloud", "accounts": [], "type": "caldav"}  # fmt: skip


@pytest.mark.parametrize("how", ["removed", "left"])
def test_its_calendars_go_and_your_events_stay(three: list[Device], monkeypatch: pytest.MonkeyPatch, how: str) -> None:
    """Nobody reads that calendar for you any more, nor sends a change to it: the event is Friday's from now on."""
    from friday.commands import places
    from friday.server import link

    monkeypatch.setattr(link, "tell", lambda *_: None)  # the tablet has no such calendar in this test's database
    laptop, phone, tablet = three
    dentist = on_a_calendar(tablet, "Dentist")
    settled(three)
    assert [c["device"] for c in laptop.ask("calendars_elsewhere")] == ["Phone 2"]
    laptop.do("edit", id=dentist, start="2026-10-20T15:00", end="2026-10-20T16:00")
    phone.do("edit", id=dentist, notes="bring the card")
    waiting = "SELECT device FROM event_writes WHERE done_utc IS NULL"
    assert [r[0] for r in laptop.conn.execute(waiting)] == [9]
    laptop.post.remove("9") if how == "removed" else tablet.post.leave()
    settled([laptop, phone])
    for d in (laptop, phone):
        assert d.ask("calendars_elsewhere") == []
        assert d.conn.execute(waiting).fetchall() == []  # nothing waits for one that's gone
        kept = item(d, "Dentist")
        assert (kept["start_utc"], kept["notes"]) == ("2026-10-20T19:00Z", "bring the card")
    laptop.do("edit", id=dentist, start="2026-10-20T16:00", end="2026-10-20T17:00")
    settled([laptop, phone])
    assert laptop.conn.execute(waiting).fetchall() == [] and places.PLANS
    assert week(laptop) == week(phone)


# ---- leaving ----


def test_one_that_leaves_keeps_its_week_and_the_others_go_on(three: list[Device]) -> None:
    laptop, phone, tablet = three
    before = titles(tablet)
    tablet.post.leave()
    said = tablet.page.devices.post.devices()
    assert (said["joined"], said["others"]) == (False, []) and tablet.ask("status")["removed"] is None
    assert titles(tablet) == before and tablet.shown() == laptop.shown()
    tablet.do("add", text="mine alone ~15m")
    tablet.makes_its_plan()
    tablet.post.send()
    in_step(laptop, phone)
    tablet.post.hear(0)
    assert titles(tablet) == before | {"mine alone"}
    assert "mine alone" not in titles(laptop)
    assert others(laptop) == ["Phone"] and others(phone) == ["Laptop"]
    assert tablet.conn.execute("SELECT count(*) FROM touched").fetchone()[0] == 0  # nothing's noted for anyone


def test_one_that_leaves_with_no_internet_stays(three: list[Device], around: Around) -> None:
    _, _, tablet = three
    tablet.post.at = NoInternet()
    with pytest.raises(FieldError, match="can't reach"):
        tablet.post.leave()
    tablet.post.at = around.client
    in_step(*three)


def test_what_it_changed_just_before_leaving_the_others_have(three: list[Device]) -> None:
    laptop, phone, tablet = three
    tablet.do("add", text="last words")
    tablet.post.leave()
    settled([laptop, phone])
    assert "last words" in titles(laptop) & titles(phone)


@pytest.mark.parametrize("bring", [True, False])
def test_one_that_left_comes_back_and_nothing_is_there_twice(three: list[Device], bring: bool) -> None:
    """ "You can join again any time". It has the others' week already, but for what they changed since; only what's new
    on it is asked about, and brought. What it changed or deleted of theirs meanwhile stays as they have it."""
    laptop, phone, tablet = three
    laptop.do("series_add", title="Gym", duration_min=60, every="day")
    laptop.do("add", text="library books due fri 17:00 ~30m")
    laptop.do("add", text="old thing")
    settled(three)
    tablet.post.leave()
    of = {i["title"]: i["id"] for i in tablet.app.table("items")}
    tablet.do("add", text="milk ~15m")
    tablet.do("edit", id=of["essay"], title="essay (tablet)")
    tablet.do("drop", id=of["library books"])
    laptop.do("add", text="call the bank ~15m")
    laptop.do("drop", id=of["old thing"])
    settled([laptop, phone])
    now = titles(laptop)
    found = tablet.post.look(words(laptop))
    assert (found["todos"], found["events"]) == (1, 0)
    tablet.post.join("Tablet", bring)
    in_step(laptop, phone, tablet)
    have, theirs = ([t for t in listed(d) if not t.startswith("errand")]
                    for d in (tablet, laptop))  # fmt: skip
    assert have == theirs and all(have.count(t) == 1 for t in have if t != "Gym")
    assert {t for t in have if t != "milk"} == now and ("milk" in have) == bring
    assert len(laptop.app.table("series")) == 1 == len(tablet.app.table("series"))


def test_one_that_left_can_have_others_of_its_own(three: list[Device], around: Around) -> None:
    laptop, phone, tablet = three
    tablet.post.leave()
    tablet.do("add", text="milk ~15m")
    desktop = around.device()
    desktop.do("add", text="strings ~15m")
    join(tablet, desktop)
    in_step(tablet, desktop)
    in_step(laptop, phone)
    assert titles(desktop) >= {"essay", "milk", "strings", "Dentist"} and "milk" not in titles(laptop)


def test_one_of_two_that_leaves_and_the_other_joins_it_again(two_: list[Device]) -> None:
    """Either way round: the one that stayed takes the other's words."""
    laptop, phone = two_
    laptop.post.leave()
    laptop.do("add", text="milk ~15m")
    phone.post.hear(0)
    phone.do("add", text="strings ~15m")
    settled([phone])
    assert others(phone) == []
    phone.post.look(words(laptop))
    phone.post.join("Phone", True)
    in_step(laptop, phone)
    have = [t for t in listed(laptop) if not t.startswith("errand")]
    assert have == ["essay", "milk", "strings"]


# ---- names, and when each was last heard from ----


def test_a_name_you_give_a_device_is_its_name_on_all(three: list[Device]) -> None:
    laptop, phone, tablet = three
    laptop.post.rename("8", "  Old   iPhone ")
    phone.post.rename("8", "Old iPhone")
    laptop.post.rename("7", "Work laptop")
    share(three)
    share(three)
    for d in three:
        assert d.link.names(d.conn) == {"7": "Work laptop", "8": "Old iPhone", "9": "Phone 2"}
    assert laptop.page.devices.post.devices()["here"] == "Work laptop"
    laptop.post.rename("9", "Old iPhone")  # another's: they're told apart
    assert others(laptop) == ["Old iPhone", "Old iPhone 2"]
    for not_one in ("", "  "):
        with pytest.raises(FieldError, match="name"):
            laptop.post.rename("8", not_one)
    laptop.post.rename("44", "Nobody")  # one that's gone meanwhile
    assert others(laptop) == ["Old iPhone", "Old iPhone 2"]


def test_a_device_is_named_with_no_internet_too(three: list[Device], around: Around) -> None:
    laptop, phone, _ = three
    laptop.post.at = NoInternet()
    laptop.post.rename("8", "Old iPhone")
    assert others(laptop)[0] == "Old iPhone"
    laptop.post.at = around.client
    share(three)
    assert phone.page.devices.post.devices()["here"] == "Old iPhone"


def last_heard(device: Device) -> dict[str, tuple[int | None, bool]]:
    return {o["name"]: (o["ago_s"], o["in_step"]) for o in device.page.devices.post.devices()["others"]}


def test_it_says_when_each_was_last_heard_from(three: list[Device], around: Around) -> None:
    """So you can tell the phone you lost from the one in your hand."""
    laptop, phone, tablet = three
    for d in three:
        d.post.hear(0)
    around.clock.now += 2 * 86400
    tablet.post.hear(0)
    around.clock.now += 130
    laptop.post.hear(0)
    assert last_heard(laptop) == {"Phone": (2 * 86400 + 130, True), "Phone 2": (130, True)}
    Time.now += 60  # by this device's own clock, from when it heard
    assert last_heard(laptop) == {"Phone": (2 * 86400 + 190, True), "Phone 2": (190, True)}
    laptop.do("add", text="milk")
    laptop.post.send()
    laptop.post.hear(0)  # said this second: nobody is behind for that
    assert all(all_of_it for _, all_of_it in last_heard(laptop).values())
    tablet.post.hear(0)
    tablet.post.hear(0)
    laptop.post.hear(0)
    assert last_heard(laptop) == {"Phone": (2 * 86400 + 130, False), "Phone 2": (0, True)}


def test_one_that_joined_just_now_is_in_step_at_once(three: list[Device], around: Around, tmp_path: Path) -> None:
    laptop, *_ = three
    laptop.post.hear(0)
    new = Device(tmp_path / "new", 6, around.client)
    join(laptop, new)
    new.post.send()  # and has asked for nothing since
    laptop.post.hear(0)
    assert last_heard(laptop)["Phone 3"] == (0, True)


def test_nothing_is_said_of_one_not_heard_from_yet(three: list[Device]) -> None:
    laptop, *_ = three
    laptop.page.devices.post.seen = {}
    assert last_heard(laptop) == {"Phone": (None, False), "Phone 2": (None, False)}


def test_it_asks_who_is_there_without_waiting_the_first_time(three: list[Device]) -> None:
    """Else the page's list would say nothing for half a minute."""
    from friday.server.post import Post

    laptop, *_ = three
    post = Post(laptop.link, laptop.page.services.connection, lambda _: None)
    assert next(post.hear()).wait_s == 0
    post.seen = {"x": (0, 0, True)}
    assert next(post.hear()).wait_s > 0


# ---- as Settings → Devices asks for them ----


def test_settings_renames_removes_and_leaves(three: list[Device]) -> None:
    laptop, phone, tablet = three
    status, said = asked(laptop, "rename", device="8", name="Old iPhone")
    assert status == 200 and [o["name"] for o in said["others"]] == ["Old iPhone", "Phone 2"]
    status, said = asked(laptop, "remove", device="8")
    assert status == 200 and [(o["id"], o["name"]) for o in said["others"]] == [("9", "Phone 2")]
    status, said = asked(tablet, "leave")
    assert status == 200 and (said["joined"], said["others"]) == (False, [])
    phone.post.hear(0)
    as_new(phone)
    assert asked(phone, "begin")[0] == 200 and phone.ask("status")["removed"] is None
    assert asked(laptop, "remove") == (422, {"field": "device", "message": "device: is missing"})


def test_a_backup_has_neither_of_a_devices_secrets(two_: list[Device]) -> None:
    laptop, _ = two_
    private = among.get(laptop.conn, among.PAIR)["private"]
    laptop.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert private.encode() in kept_of(laptop)
    assert private.encode() not in Path(laptop.page.to_save()).read_bytes()


@pytest.mark.parametrize("seed", range(12))
def test_devices_that_come_and_go_in_any_order_end_the_same(around: Around, seed: int) -> None:
    """Whatever each does and whenever it hears: those together have one week, one that was removed nothing of it, and
    nothing is there twice."""
    rng = random.Random(seed)
    there = [around.device() for _ in range(3)]
    join(there[0], *there[1:])
    away: list[Device] = []
    made = 0
    for _ in range(40):
        d = rng.choice(there)
        what = rng.choice(["add", "add", "add", "hear", "send", "remove", "leave", "back", "later"])
        if what == "add":
            made += 1
            d.do("add", title=f"Errand {made}", duration_min=30)
        elif what in ("hear", "send"):
            getattr(d.post, what)(*([0] if what == "hear" else []))
        elif what == "later":
            around.clock.now += 3600
            Time.now += 3600
        elif what == "remove" and len(there) > 1:
            gone = rng.choice([o for o in there if o is not d])
            d.post.remove(str(gone.step.device))
            there.remove(gone) if d.page.devices.post.devices()["joined"] else there.remove(d)
            left = gone if gone not in there else d
            left.post.hear(0)
            assert left.app.table("items") == []
            left.post.begin()
            away.append(left)
        elif what == "leave" and len(there) > 1:
            d.post.leave()
            there.remove(d)
            away.append(d)
        elif what == "back" and away:
            back = away.pop(rng.randrange(len(away)))
            d.post.hear(0)
            back.post.look(words(d))
            back.post.join("Phone", rng.random() < 0.7)
            back.step = type(back.step)(back.conn)
            there.append(back)
    settled(there)
    in_step(*there)
    for d in there:
        errands = [t for t in listed(d) if t.startswith("Errand")]
        assert len(errands) == len(set(errands)), errands
        assert len(others(d)) == len(there) - 1
