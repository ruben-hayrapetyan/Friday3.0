"""What the laptop brought in, known on the phone too (change 1): how much work an assignment is by its instructions
("problems 1–20"; 26 Dec: "Friday decides" pressed there made five hours two, and its page said so), and which to-dos
came from your classes and mail, to go over again."""

from pathlib import Path
from typing import Any

import pytest

from friday.integrations import sync
from friday.planner.store import kv_get, load_settings
from friday.server.events import Hub
from friday.server.jobs import sync_integrations
from tests.devices.test_link import Around, Device, around, join, settled, two  # noqa: F401 (fixtures)
from tests.integrations.contract import World
from tests.integrations.fake_canvas import HARNESS as CANVAS

TWENTY = "<p>Do problems 1–20.</p>"


class Course:
    """Canvas on some computers, with an assignment that says how much it is and one that doesn't."""

    def __init__(self, patch: pytest.MonkeyPatch, devices: list[Device], *computers: Device) -> None:
        self.devices, self.fake = devices, CANVAS.fake(CANVAS.token)
        patch.setitem(sync.TRANSPORTS, CANVAS.kind, self.fake.transport)
        self.there = self.fake.add("PSET 8", "2026-10-29", instructions=TWENTY)
        self.fake.add("Essay", "2026-10-29", instructions="<p>As discussed in class.</p>")
        self.has = [World(CANVAS, d.app, self.fake) for d in computers]
        for w in self.has:
            w.connect()
        self.read()

    def read(self) -> None:
        for d in self.devices:
            d.app.now_utc += 70  # instructions are asked for again after an hour
        for _ in range(2):  # its to-dos, then what's decided again by their instructions
            for w in self.has:
                sync.read_soon(w.app.conn, 1)
                sync_integrations(w.app.conn, w.app.now_utc, load_settings(w.app.conn), Hub(), None, Path(), 1)
            settled(self.devices)

    def guesses(self, title: str = "PSET 8") -> list[tuple[int, Any]]:
        """What each device would say it takes, and the size it goes by."""
        out = []
        for d in self.devices:
            (n,) = [i["id"] for i in d.app.table("items") if i["title"] == title]
            guess = d.app.do("item", id=n)["guess"]
            out.append((guess["minutes"], guess["detail"].get("size")))
        return out


def test_the_phone_guesses_by_the_size_too(two: list[Device], monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    laptop, phone = two
    c = Course(monkeypatch, two, laptop)
    assert c.guesses() == [(300, {"problems": 20})] * 2
    essay = c.guesses("Essay")
    assert essay[0] == essay[1] and essay[0][1] is None
    pset = next(i for i in phone.app.table("items") if i["title"] == "PSET 8")
    assert pset["duration_units"] == 20
    phone.do("edit", id=pset["id"], duration_min=90)
    phone.do("edit", id=pset["id"], duration_min=None)
    settled(two)
    assert {i["duration_units"] for d in two for i in d.app.table("items") if i["title"] == "PSET 8"} == {20}


def test_the_phone_learns_from_what_you_finish_by_its_size(
    two: list[Device], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    """Five problems took an hour and a quarter, four times: twenty take about five hours, on every device."""
    laptop, phone = two
    c = Course(monkeypatch, two, laptop)
    for n in range(1, 5):
        c.fake.add(f"PSET {n}", "2026-10-22", instructions="<p>Do problems 1–5.</p>")
    c.read()
    for n in range(1, 5):
        for d in two:
            d.app.now_utc += 60
        (done,) = [i["id"] for i in phone.app.table("items") if i["title"] == f"PSET {n}"]
        phone.do("done", id=done, actual_min=75)
    settled(two)
    (here, _), (there, _) = c.guesses()
    assert here == there >= 240


def test_another_size_there_is_told_too_and_one_no_longer_said(
    two: list[Device], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    c = Course(monkeypatch, two, two[0])
    c.fake.rewrite(c.there, "<p>Do problems 1–5.</p>")
    c.read()
    assert [size for _, size in c.guesses()] == [{"problems": 5}] * 2
    c.fake.rewrite(c.there, "<p>As discussed in class.</p>")
    c.read()
    here, there = c.guesses()
    assert here == there and here[1] is None


def test_two_computers_that_read_it_at_different_times_dont_argue(
    around: Around, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    """Each says what it read itself: the first still has the size before, and neither writes over the other's."""
    first, second, phone = devices = [around.device() for _ in range(3)]
    join(*devices)
    c = Course(monkeypatch, devices, first, second)
    c.fake.rewrite(c.there, "<p>Do problems 1–5.</p>")
    c.has = [World(CANVAS, second.app, c.fake, c.has[1].source_id)]
    c.read()
    settled(devices)
    said = [d.state()["sent"] for d in devices]
    settled(devices)
    assert said == [d.state()["sent"] for d in devices]
    sizes = [size for _, size in c.guesses()]
    assert sizes[:2] == [{"problems": 20}, {"problems": 5}] and sizes[2] in sizes[:2]


def test_on_its_own_nothing_is_written_down(around: Around, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    alone = around.device()
    c = Course(monkeypatch, [alone], alone)
    assert c.guesses() == [(300, {"problems": 20})] and kv_get(alone.conn, "brought_in", None) is None
    phone = around.device()
    c.devices = [alone, phone]
    join(alone, phone)
    settled(c.devices)
    assert c.guesses() == [(300, {"problems": 20})] * 2


def test_deleted_or_disconnected_nothing_is_left_of_it(
    two: list[Device], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    laptop, phone = two
    c = Course(monkeypatch, two, laptop)
    assert [len(of) for d in two for of in kv_get(d.conn, "brought_in", {}).values()] == [2, 2]
    laptop.do("integration_disconnect", id=c.has[0].source_id, keep=True)
    settled(two)
    here, there = c.guesses()
    assert here == there


@pytest.mark.parametrize("on", [0, 1])
def test_going_over_what_was_brought_in_is_the_same_on_each(
    two: list[Device], monkeypatch: pytest.MonkeyPatch, on: int  # noqa: F811
) -> None:  # fmt: skip
    """Pressed on the phone there was nothing to go over, and pressed on the laptop the phone had nothing left."""
    c = Course(monkeypatch, two, two[0])
    two[1].do("add", title="Laundry", due="2026-10-22T17:00")
    settled(two)
    assert "2 tasks" in two[on].do("review_again")["result"]["message"]
    settled(two)
    here, there = (d.app.do("to_review") for d in two)
    assert here == there and {i["title"] for i in here["items"]} == {"PSET 8", "Essay"}
    assert set(here["sources"].values()) == {"Canvas"}
    (essay,) = [i["id"] for i in here["items"] if i["title"] == "Essay"]
    two[1 - on].do("reviewed", ids=[essay], keep=False)
    c.read()
    for d in two:
        assert [i["title"] for i in d.app.do("to_review")["items"]] == ["PSET 8"]


def test_of_two_alike_the_one_from_your_classes_is_kept_on_each(
    two: list[Device], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    Course(monkeypatch, two, two[0])
    two[1].do("add", title="PSET 8", due="2026-10-29T12:00")
    settled(two)
    here, there = (d.app.do("duplicates") for d in two)
    assert here == there and here["groups"]


def test_ticking_one_off_says_nothing_more_of_the_rest(
    two: list[Device], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    laptop, phone = two
    c = Course(monkeypatch, two, laptop)
    before = kv_get(laptop.conn, "brought_in", {})
    (essay,) = [i["id"] for i in phone.app.table("items") if i["title"] == "Essay"]
    phone.do("done", id=essay)
    settled(two)
    assert kv_get(laptop.conn, "brought_in", {}) == before
    c.fake.add("Reading", "2026-10-29")
    c.read()
    (of,) = kv_get(phone.conn, "brought_in", {}).values()
    assert str(essay) not in of and len(of) == 2
