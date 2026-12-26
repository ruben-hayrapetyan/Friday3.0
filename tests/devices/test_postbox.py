"""The postbox (devices/postbox.py), asked as your devices ask it: it keeps sealed letters for them, in order, and can't
say what's in any."""

import base64
import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from friday.devices import postbox
from friday.devices.postbox import DAY, INVITED_S, YEAR, served

MINE, YOURS = "a" * 64, "b" * 64


class Clock:
    now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


class Box:
    def __init__(self, folder: Path) -> None:
        self.folder, self.clock = folder, Clock()
        self.open()

    def open(self) -> None:
        self.client = TestClient(served(self.folder / "postbox.db", self.clock))
        self.client.__enter__()

    def put(self, sealed: bytes, upto: int | None = None, address: str = MINE) -> Any:
        return self.client.post("/post/letters", content=sealed, params={} if upto is None else {"upto": upto},
                                headers={"authorization": address})  # fmt: skip

    def get(self, after: int = 0, wait: float = 0, address: str = MINE) -> dict:
        said = self.client.get(
            "/post/letters", params={"after": after, "wait": wait}, headers={"authorization": address}
        )
        assert said.status_code == 200, said.text
        return said.json()

    def letters(self, after: int = 0, address: str = MINE) -> list[tuple[int, bytes]]:
        return [(n, base64.b64decode(sealed)) for n, sealed in self.get(after, address=address)["letters"]]

    def invite(self, sealed: bytes, address: str = MINE) -> int:
        return self.client.post("/post/invitations", content=sealed, headers={"authorization": address}).status_code

    def invited(self, address: str = MINE) -> bytes | None:
        said = self.client.post("/post/invitations/open", headers={"authorization": address})
        return said.content if said.status_code == 200 else None


@pytest.fixture
def box(tmp_path: Path) -> Iterator[Box]:
    box = Box(tmp_path)
    yield box
    box.client.__exit__(None, None, None)


def test_letters_come_in_order_to_whoever_has_the_address(box: Box) -> None:
    assert [box.put(sealed).json()["n"] for sealed in (b"one", b"two", b"three")] == [1, 2, 3]
    assert box.letters() == [(1, b"one"), (2, b"two"), (3, b"three")]
    assert box.letters(after=2) == [(3, b"three")]
    assert box.letters(after=3) == []
    assert box.letters(address=YOURS) == []


def test_one_waits_until_a_letter_comes(box: Box) -> None:
    box.put(b"one")
    came: list[dict] = []
    waiting = threading.Thread(target=lambda: came.append(box.get(after=1, wait=20)))
    waiting.start()
    time.sleep(0.2)
    assert not came
    box.put(b"another's", address=YOURS)
    time.sleep(0.1)
    assert not came, "another box's letter is nothing to it"
    since = time.monotonic()
    box.put(b"two")
    waiting.join(5)
    assert [n for n, _ in came[0]["letters"]] == [2] and time.monotonic() - since < 2


def test_waiting_ends_with_nothing(box: Box) -> None:
    since = time.monotonic()
    assert box.get(wait=0.3)["letters"] == []
    assert 0.2 < time.monotonic() - since < 3


def test_one_letter_takes_the_place_of_those_before_it(box: Box) -> None:
    """All there is in one, once there are many (server/link.py): whoever comes new reads that and what came after."""
    for sealed in (b"one", b"two", b"three"):
        box.put(sealed)
    assert box.put(b"one and two", upto=2).json()["n"] == 4
    assert box.letters() == [(3, b"three"), (4, b"one and two")]


def test_a_box_that_was_lost_says_so(box: Box) -> None:
    """Its numbers begin again, so a device that had read to 7 would think it had read them: `born` tells it."""
    first = box.put(b"one").json()["born"]
    assert box.get()["born"] == first == box.put(b"two").json()["born"]
    assert box.get(address=YOURS)["born"] != first
    box.clock.now += YEAR + DAY
    box.put(b"any", address=YOURS)  # the day's sweep
    assert box.get()["letters"] == []
    assert box.put(b"again").json()["born"] != first


def test_a_box_somebody_reads_is_kept(box: Box) -> None:
    box.put(b"one")
    for _ in range(4):
        box.clock.now += YEAR / 2
        box.put(b"any", address=YOURS)
        assert box.letters() == [(1, b"one")]


def test_its_all_there_after_it_starts_again(box: Box) -> None:
    born = box.put(b"one").json()["born"]
    box.invite(b"come", YOURS)
    box.client.__exit__(None, None, None)
    box.open()
    assert box.letters() == [(1, b"one")] and box.get()["born"] == born
    assert box.invited(YOURS) == b"come"


def test_an_invitation_is_good_once_for_fifteen_minutes(box: Box) -> None:
    assert INVITED_S == 15 * 60
    assert box.invite(b"come") == 200
    assert box.invited(YOURS) is None
    assert box.invited() == b"come"
    assert box.invited() is None
    box.invite(b"come")
    box.clock.now += INVITED_S - 1
    assert box.invited() == b"come"
    box.invite(b"come")
    box.clock.now += INVITED_S + 1
    assert box.invited() is None


def test_nothing_in_an_invitations_place_takes_it_over(box: Box) -> None:
    box.invite(b"come")
    assert box.invite(b"to me instead") == 409
    assert box.invited() == b"come"


@pytest.mark.parametrize("address", ["", "short", "g" * 64, "A" * 65])
def test_only_an_address_is_answered(box: Box, address: str) -> None:
    assert box.put(b"one", address=address).status_code == 401
    assert box.invite(b"one", address) == 401


def test_it_keeps_no_address(box: Box) -> None:
    """Who has its files still can't ask it for a box, nor add to one."""
    box.put(b"one")
    box.invite(b"come")
    kept = b"".join(p.read_bytes() for p in box.folder.iterdir())
    assert b"one" in kept and MINE.encode() not in kept and bytes.fromhex(MINE) not in kept


def test_too_much_is_refused(box: Box, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(postbox, "LETTER", 100)
    monkeypatch.setattr(postbox, "BOX", 250)
    assert box.put(b"x" * 101).status_code == 413
    assert [box.put(b"x" * 100).status_code for _ in range(3)] == [200, 200, 507]
    assert box.put(b"x" * 100, upto=2).status_code == 200, "one in the place of all of them always fits"
    assert box.invite(b"x" * (postbox.INVITATION + 1), YOURS) == 413


def test_one_sender_cant_fill_it(box: Box, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(postbox, "NEW_BOXES", 3)
    said = [box.put(b"one", address=f"{n:064x}").status_code for n in range(5)]
    assert said == [200, 200, 200, 429, 429]
    assert box.put(b"two", address=f"{0:064x}").status_code == 200, "one it has already goes on"
    box.clock.now += DAY
    assert box.put(b"one", address=f"{9:064x}").status_code == 200


@pytest.mark.parametrize(
    ("places", "said"),
    [
        (["198.51.100.7", "198.51.100.8"], [200, 200]),
        (["2001:db8:1:2::7", "2001:db8:1:2:aaaa::8"], [200, 429]),  # one home's, and it has 2^64 of them
        (["2001:db8:1:2::7", "2001:db8:1:3::7"], [200, 200]),
        (["::ffff:198.51.100.7", "198.51.100.7"], [200, 429]),
    ],
)
def test_one_place_is_one_however_many_addresses_it_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, places: list[str], said: list[int]
) -> None:
    monkeypatch.setattr(postbox, "NEW_BOXES", 1)
    app = served(tmp_path / "postbox.db", Clock())
    got = []
    for n, place in enumerate(places):
        client = TestClient(app, client=(place, 50000))
        got.append(client.post("/post/letters", content=b"x", headers={"authorization": f"{n:064x}"}).status_code)
    assert got == said


def test_the_computer_its_on_keeps_some_room(box: Box, monkeypatch: pytest.MonkeyPatch) -> None:
    """However many send, the disk isn't filled: what else runs there goes on."""
    free = [postbox.ROOM]
    monkeypatch.setattr(postbox, "disk_usage", lambda at: type("Disk", (), {"free": free[0]}))
    assert (box.put(b"one").status_code, box.invite(b"come")) == (200, 200)
    free[0] -= 1
    assert (box.put(b"two").status_code, box.invite(b"come", YOURS)) == (507, 507)
    assert box.letters() == [(1, b"one")] and box.invited() == b"come", "what's there is still handed out"
    free[0] += 1
    assert box.put(b"two").json()["n"] == 2


def test_nothing_is_kept_of_an_address_nobody_writes_to(box: Box) -> None:
    kept = box.client.app.state.box  # type: ignore[attr-defined]
    for n in range(20):
        box.get(address=f"{n:064x}", wait=0.01)
    assert not kept.waiting
    box.put(b"one")
    box.get(after=1, wait=0.01)
    assert not kept.waiting


@pytest.mark.parametrize("asked", [{"after": "x"}, {"after": -1}, {"wait": "long"}, {"wait": "nan"}])
def test_a_question_that_makes_no_sense_is_refused(box: Box, asked: dict) -> None:
    assert box.client.get("/post/letters", params=asked, headers={"authorization": MINE}).status_code == 400


def test_two_at_once_get_places_of_their_own(box: Box) -> None:
    places: list[int] = []
    senders = [threading.Thread(target=lambda: places.append(box.put(b"one").json()["n"])) for _ in range(20)]
    for s in senders:
        s.start()
    for s in senders:
        s.join()
    assert sorted(places) == list(range(1, 21))
    with sqlite3.connect(box.folder / "postbox.db") as conn:
        assert conn.execute("SELECT count(*) FROM letters").fetchone()[0] == 20
