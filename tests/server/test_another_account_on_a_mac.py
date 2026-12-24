"""Two people logged in to one Mac (24 Dec, the user's answer to the audit's question: with Fast User Switching the
second opened http://127.0.0.1:8765 in their own browser and read, and could change, the first one's week, as on Linux
until 23 Dec). A Mac lists every connection on it with the account it's from, to anyone who asks: only the account
Friday runs in opens it. The list here is made up, in the shape the Mac's own headers give it (netinet/tcp_var.h,
xtcpcb64); `test_the_macs_own_list` reads the real one, on a Mac."""

import os
import socket
import struct
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from friday.server import mac_connections
from friday.server import phone as phone_server
from tests.commands.helpers import App, new_app

ME, OTHER = 501, 502
V4 = bytes(12) + bytes([127, 0, 0, 1])
V6 = bytes(15) + bytes([1])
ELSEWHERE = bytes(12) + bytes([192, 168, 1, 20])


def row(here: int, there: int, uid: int, address: bytes = V4, length: int = 472, inner: int = 108) -> bytes:
    """One connection as a Mac lists it: its ports at 20 and 22, its own address at 116, its socket at 148."""
    out = bytearray(472)
    struct.pack_into("<I", out, 0, length)
    struct.pack_into("!HH", out, 20, there, here)
    out[116:132] = address
    struct.pack_into("<I", out, 148, inner)
    struct.pack_into("<I", out, 252, uid)
    return bytes(out)


def listing(*rows: bytes) -> bytes:
    return struct.pack("<IIQQ", 24, len(rows), 1, 1) + b"".join(rows) + struct.pack("<IIQQ", 24, len(rows), 1, 1)


def ours(there: int = 50000, address: bytes = V4) -> bytes:
    """The server's end of a connection, which the Mac lists too."""
    return row(8765, there, ME, address)


@pytest.fixture
def a_mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    """What a Mac lists as its connections, as a test says; Friday runs in the account 501."""
    monkeypatch.setattr(phone_server, "PROC", tmp_path / "none")
    monkeypatch.setattr(os, "getuid", lambda: ME)

    def say(*rows: bytes) -> None:
        monkeypatch.setattr(mac_connections, "listed", lambda: listing(*rows))

    return say


@pytest.fixture
def mac(tmp_path: Path) -> Iterator[TestClient]:
    from friday.server.app import create_app

    app: App = new_app(tmp_path)
    served = create_app(tmp_path / "friday.db", clock=lambda: app.now_utc, background=False, plugin_dir=tmp_path)
    with TestClient(served, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as client:
        yield client


@pytest.mark.parametrize(("rows", "refused"), [
    ([ours(), row(50000, 8765, OTHER)], True),
    ([row(50000, 8765, OTHER), ours()], True),  # in either order
    ([ours(), row(50000, 8765, 1234567890)], True),  # an account a school or a company gave out
    ([ours(), row(50000, 8765, ME)], False),
    ([ours(), row(50000, 8765, 0)], False),  # the Mac's own services
    ([ours(), row(50000, 8765, 70)], False),  # and one with an account of its own: a web server you put before Friday
    ([ours(), row(50000, 8765, 4294967294)], False),  # nobody, which such servers run as too
    ([ours(), row(50001, 8765, OTHER), row(50000, 8765, ME)], False),  # someone else's, beside yours
    ([ours(), row(50000, 8765, OTHER, ELSEWHERE), row(50000, 8765, ME)], False),  # theirs, to another computer
    ([ours(), row(50000, 9999, OTHER)], False),  # to something else of theirs
    ([row(8765, 0, ME)], True),  # over before it was looked at: whoever sent it hears nothing, but could change things
])  # fmt: skip
def test_only_the_account_friday_runs_in_opens_it(  # noqa: ANN001
    mac: TestClient, a_mac, rows: list[bytes], refused: bool
) -> None:
    a_mac(*rows)
    answer = mac.get("/api/q/status")
    assert answer.status_code == (403 if refused else 200)
    if refused:
        assert "another account on this computer" in answer.json()["message"]
        page = mac.get("/")
        assert page.status_code == 403 and "another account on this computer" in page.text
        assert mac.post("/api/c/add", json={"text": "Theirs"}).status_code == 403
        assert mac.post("/mcp", json={}).status_code == 403


def test_one_that_came_over_ipv6_too(a_mac) -> None:  # noqa: ANN001
    ends = ("::1", 50000), ("::1", 8765)
    a_mac(ours(address=V6), row(50000, 8765, OTHER, V6))
    assert phone_server.another_accounts(*ends)
    a_mac(ours(address=V6), row(50000, 8765, ME, V6))
    assert not phone_server.another_accounts(*ends)


@pytest.mark.parametrize("said", [
    None,  # it wouldn't say
    b"",
    listing(),  # nothing at all on it, not even this
    listing(ours(), row(50000, 8765, OTHER, length=480)),  # another shape than the one read here: a macOS to come
    listing(ours(), row(50000, 8765, OTHER, inner=112)),
    listing(row(8765, 50000, 88), row(50000, 8765, OTHER)),  # Friday's own end as someone else's: it's read wrong
    listing(ours(), row(50000, 8765, OTHER))[:700],  # cut short
])  # fmt: skip
def test_a_list_that_cant_be_trusted_locks_nobody_out(  # noqa: ANN001
    mac: TestClient, a_mac, monkeypatch: pytest.MonkeyPatch, said: bytes | None
) -> None:
    monkeypatch.setattr(mac_connections, "listed", lambda: said)
    assert mac.get("/api/q/status").status_code == 200


def test_a_friday_the_computer_runs_itself_is_open_as_before(  # noqa: ANN001
    mac: TestClient, a_mac, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One started for the whole Mac (root, a service's account) is nobody's in particular: its person's browser is
    another account to it, and would be locked out by the update."""
    a_mac(row(8765, 50000, 0), row(50000, 8765, ME))
    monkeypatch.setattr(os, "getuid", lambda: 0)
    assert mac.get("/api/q/status").status_code == 200


# On a Mac: its own list, and Friday served on a free port of it to real connections. There's one account to run in, so
# another person's is this one's with the account changed in what the Mac listed.

a_real_mac = pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's own list")


@a_real_mac
def test_the_macs_own_list() -> None:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        with socket.create_connection(("127.0.0.1", port)) as asking:
            end = asking.getsockname()
            with listener.accept()[0]:
                rows = mac_connections.read(mac_connections.listed() or b"")
                both = {(r.here, r.there, r.uid) for r in rows if {r.here, r.there} == {end[1], port}}
                assert both == {(end[1], port, os.getuid()), (port, end[1], os.getuid())}


@pytest.fixture
def served(tmp_path: Path) -> Iterator[int]:
    from friday.server.app import create_app

    app: App = new_app(tmp_path)
    friday = create_app(tmp_path / "friday.db", clock=lambda: app.now_utc, background=False, plugin_dir=tmp_path)
    with socket.create_server(("127.0.0.1", 0)) as listener:
        server = uvicorn.Server(uvicorn.Config(friday, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        yield listener.getsockname()[1]
        server.should_exit = True
        thread.join(10)


@a_real_mac
def test_yours_is_answered_every_time_and_another_persons_never(served: int, monkeypatch: pytest.MonkeyPatch) -> None:
    here = f"http://127.0.0.1:{served}"
    with httpx.Client(base_url=here) as kept:  # one connection used again and again, as a browser's
        assert {kept.get("/api/q/status").status_code for _ in range(50)} == {200}
    assert {httpx.get(f"{here}/api/q/status").status_code for _ in range(50)} == {200}  # and a new one each time
    real = mac_connections.listed

    def theirs() -> bytes:
        data = bytearray(real() or b"")
        for n, r in enumerate(mac_connections.read(bytes(data))):
            if r.there == served:
                struct.pack_into("<I", data, 24 + n * 472 + 252, os.getuid() + 1)
        return bytes(data)

    monkeypatch.setattr(mac_connections, "listed", theirs)
    refused = httpx.get(f"{here}/api/q/status")
    assert refused.status_code == 403 and "another account on this computer" in refused.json()["message"]


@a_real_mac
def test_a_change_sent_and_hung_up_on_isnt_made(served: int, tmp_path: Path) -> None:
    """A connection reset the moment it had asked is off the Mac's list before Friday looks, and what it asked is still
    read: someone else could have changed your week blind."""
    body = b'{"title": "Theirs"}'
    asked = (f"POST /api/c/add HTTP/1.1\r\nHost: 127.0.0.1:{served}\r\nContent-Type: application/json\r\n"
             f"Content-Length: {len(body)}\r\n\r\n").encode() + body  # fmt: skip
    for _ in range(20):
        hung = socket.create_connection(("127.0.0.1", served))
        hung.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        hung.sendall(asked)
        hung.close()
    time.sleep(0.5)
    items = httpx.get(f"http://127.0.0.1:{served}/api/q/items").json()
    assert "Theirs" not in str(items)
