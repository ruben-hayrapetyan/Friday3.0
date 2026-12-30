"""A computer's own Friday among your devices (server/in_step.py): the real server and its threads, a page of Friday as
the other device, and a postbox that runs here."""

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient

from friday.commands.registry import run
from friday.core import numbers
from friday.core.db import connect
from friday.devices import where
from friday.server import in_step
from friday.server.app import create_app
from friday.server.post import UNREACHED
from tests.commands.helpers import App, new_app
from tests.devices.test_link import Around, Device

PAGE = "https://friday.example/app/"


class Wire:
    """The way to the postbox, which can be cut."""

    def __init__(self, to: TestClient) -> None:
        self.to, self.cut, self.closed, self.asked = to, False, False, 0
        self.longest = 1  # seconds a letter is waited for: the test ends only once nobody waits any more
        self.under_way: list[str] = []

    def request(self, method: str, url: str, **how: Any) -> httpx.Response:
        self.asked += 1
        if self.closed:
            raise RuntimeError("Cannot send a request, as the client has been closed.")
        if self.cut:
            raise httpx.ConnectError("no internet")
        how.pop("timeout")
        self.under_way.append(url)
        try:
            return self.to.request(method, url.replace("wait=25", f"wait={self.longest}"), **how)
        finally:
            self.under_way.pop()

    def close(self) -> None:
        self.closed = True


class Computer:
    def __init__(self, folder: Path) -> None:
        self.app: App = new_app(folder)
        self.folder = folder

    def open(self) -> TestClient:
        served = create_app(
            self.folder / "friday.db", clock=lambda: self.app.now_utc, background=False, plugin_dir=self.folder
        )
        self.services = served.state.services
        return TestClient(served)


@pytest.fixture
def around(tmp_path: Path) -> Iterator[Around]:
    (tmp_path / "around").mkdir()
    around = Around(tmp_path / "around")
    with around.client:
        yield around


@pytest.fixture
def wire(around: Around, monkeypatch: pytest.MonkeyPatch) -> Iterator[Wire]:
    """Until nobody asks any more: a real postbox's server ends what's asked before it closes, this one doesn't (25 Dec:
    a run of the tests waited for good for a letter's answer that nobody read)."""
    wire = Wire(around.client)

    def way_to(_: str) -> Wire:
        wire.closed = False
        return wire

    monkeypatch.setattr(in_step, "way_to", way_to)
    monkeypatch.setenv(where.PAGE_AT, PAGE)
    yield wire
    until(lambda: not wire.under_way, 30)


@pytest.fixture
def mac(tmp_path: Path, wire: Wire) -> Computer:
    (tmp_path / "mac").mkdir()
    return Computer(tmp_path / "mac")


def until(true: Callable[[], Any], seconds: float = 10) -> Any:
    over = time.perf_counter() + seconds
    while not (found := true()):
        assert time.perf_counter() < over, "it never was"
        time.sleep(0.02)
    return found


def devices(client: TestClient) -> dict[str, Any]:
    """As Settings -> Devices asks for them."""
    said: dict[str, Any] = client.get("/api/devices").json()
    return said


def titles(client: TestClient) -> set[str]:
    return {i["title"] for i in client.get("/api/q/items").json()}


def add(client: TestClient, text: str) -> int:
    said = client.post("/api/c/add", json={"text": text})
    assert said.status_code == 200, said.text
    return int(said.json()["result"]["item"]["id"])


def joined_by_a_page(client: TestClient, around: Around) -> Device:
    said = client.post("/api/devices/invite", json={"name": "Mac", "at": "http://127.0.0.1:8765/"})
    assert said.status_code == 200, said.text
    page = around.device()
    assert page.post.look(" ".join(said.json()["words"]))["name"] == "Mac"
    page.post.join("iPhone", False)
    return page


def test_a_page_joins_a_mac_and_each_has_what_the_other_changes(mac: Computer, around: Around) -> None:
    with mac.open() as client:
        essay = add(client, "Essay ~2h")
        page = joined_by_a_page(client, around)
        assert [i["title"] for i in page.ask("items")] == ["Essay"]
        page.do("add", text="Milk")
        page.post.send()
        until(lambda: "Milk" in titles(client))
        until(lambda: [o["name"] for o in devices(client)["others"]] == ["iPhone"])
        until(lambda: devices(client)["others"][0]["ago_s"] is not None)  # and heard from
        assert client.post("/api/c/done", json={"id": essay}).status_code == 200
        until(lambda: page.post.hear(0) == 0 and "Essay" not in {i["title"] for i in page.ask("items")})


def test_a_code_opens_fridays_page_and_not_this_macs(mac: Computer, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Mac's own page is at 127.0.0.1, which is another place on a phone."""
    drawn = []
    monkeypatch.setattr("friday.server.post.qr_svg", lambda what: drawn.append(what) or "<svg/>")
    with mac.open() as client:
        words = client.post("/api/devices/invite", json={"name": "Mac", "at": "http://127.0.0.1:8765/"}).json()["words"]
    assert drawn == [f"{PAGE}#/join/{'-'.join(words)}"]


def test_a_mac_numbers_as_ever_until_it_has_others(mac: Computer) -> None:
    with mac.open() as client:
        assert add(client, "Essay ~2h") < 1000
        assert devices(client) == {"joined": False, "id": None, "here": None, "others": [], "reached": None}
        assert numbers.device(mac.app.conn) is None  # asked, not begun
        client.post("/api/devices/invite", json={"name": "Mac", "at": PAGE})
        mine = numbers.device(mac.app.conn)
        assert mine is not None and add(client, "Milk") // numbers.EACH == mine


def test_a_mac_joins_a_page(mac: Computer, around: Around) -> None:
    page = around.device()
    page.do("add", text="Essay ~2h")
    with mac.open() as client:
        words = " ".join(page.post.invite("iPhone")["words"])
        assert client.post("/api/devices/look", json={"words": words}).json()["name"] == "iPhone"
        said = client.post("/api/devices/join", json={"name": "Mac", "bring": False}).json()
        assert (said["joined"], said["here"], said["id"]) == (True, "Mac", str(numbers.device(mac.app.conn)))
        assert [(o["name"], o["id"]) for o in said["others"]] == [("iPhone", str(numbers.device(page.conn)))]
        assert titles(client) == {"Essay"}
        page.do("add", text="Milk")
        page.post.send()
        until(lambda: "Milk" in titles(client))


def test_what_goes_wrong_is_said(mac: Computer, wire: Wire) -> None:
    with mac.open() as client:
        no = client.post("/api/devices/look", json={"words": "able acid"})
        assert (no.status_code, no.json()["message"]) == (422, "words: That's 2 words. There are nine")
        wire.cut = True
        no = client.post("/api/devices/invite", json={"name": "Mac", "at": PAGE})
        assert (no.status_code, no.json()["message"]) == (422, f"words: {UNREACHED}")
        assert client.post("/api/devices/anything", json={}).status_code == 404


def test_offline_it_goes_on_and_catches_up(mac: Computer, around: Around, wire: Wire,
                                           monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr("friday.server.post.LONGEST_S", 0.05)
    with mac.open() as client:
        page = joined_by_a_page(client, around)
        until(lambda: devices(client)["reached"] is True and devices(client)["others"])
        wire.cut = True
        until(lambda: devices(client)["reached"] is False)  # None is only "not asked yet"
        add(client, "Essay ~2h")
        page.do("add", text="Milk")
        page.post.send()
        time.sleep(0.2)
        assert "Milk" not in titles(client)
        wire.cut = False
        until(lambda: "Milk" in titles(client))
        until(lambda: page.post.hear(0) == 0 and {"Essay", "Milk"} == {i["title"] for i in page.ask("items")})
        until(lambda: devices(client)["reached"] is True)


def test_opened_again_it_goes_on_by_itself(mac: Computer, around: Around) -> None:
    with mac.open() as client:
        page = joined_by_a_page(client, around)
    page.do("add", text="Milk")
    page.post.send()
    with mac.open() as client:
        until(lambda: "Milk" in titles(client))


def test_a_friday_on_its_own_asks_nothing_of_anything(mac: Computer, wire: Wire) -> None:
    with mac.open() as client:
        add(client, "Essay ~2h")
        client.get("/api/devices")
        time.sleep(0.5)
    assert wire.asked == 0


def test_it_closes_at_once_though_a_letter_is_waited_for(mac: Computer, around: Around, wire: Wire) -> None:
    wire.longest = 6
    with mac.open() as client:
        joined_by_a_page(client, around)
        time.sleep(0.3)
        closing = time.perf_counter()
    assert time.perf_counter() - closing < 2


def test_what_nobody_asked_for_here_goes_too(mac: Computer, around: Around) -> None:
    """A change no page made: the night's, a calendar's or the command line's in another window. The hub is told."""
    with mac.open() as client:
        page = joined_by_a_page(client, around)
        with connect(mac.folder / "friday.db") as conn:
            run(conn, "add", {"text": "Milk"}, now_utc=mac.app.now_utc, provisional=False)
        mac.services.hub.publish("items.changed")
        until(lambda: page.post.hear(0) == 0 and "Milk" in {i["title"] for i in page.ask("items")})


@pytest.mark.parametrize("who", ["phone", "assistant", "another site"])
def test_only_you_at_the_computer_add_or_remove_a_device(mac: Computer, who: str) -> None:
    """What a device that joins gets is all of your week, and what one that's removed loses."""
    with mac.open() as client:
        if who == "phone":
            how: dict[str, Any] = {"headers": {"x-friday-client": "phone"}}
        elif who == "assistant":
            made = client.post("/api/c/token_add", json={"name": "script", "scope": "read-write"}).json()
            token = made["result"]["token"]
            how = {"headers": {"authorization": f"Bearer {token}"}}
        else:
            how = {"headers": {"origin": "https://elsewhere.example"}}
        for name in ("invite", "look", "join", "rename", "remove", "leave", "begin"):
            refused = client.post(f"/api/devices/{name}", json={"name": "x", "at": PAGE, "words": "x"}, **how)
            assert refused.status_code == (403 if who == "another site" else 422), refused.text
            why = "device: Only you can add or remove a device"
            assert who == "another site" or refused.json()["message"].startswith(why)
        assert numbers.device(mac.app.conn) is None


def test_with_no_page_online_none_of_it_is_offered(mac: Computer, monkeypatch: pytest.MonkeyPatch) -> None:
    with mac.open() as client:
        assert client.get("/api/q/status").json()["devices"] is True
    monkeypatch.delenv(where.PAGE_AT)
    with mac.open() as client:
        assert client.get("/api/q/status").json()["devices"] is False
        assert client.get("/api/devices").status_code == 404
        assert client.post("/api/devices/invite", json={"name": "Mac", "at": PAGE}).status_code == 404
