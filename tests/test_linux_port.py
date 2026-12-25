"""Whose Friday answers, and on which port (Linux/ask.py; 22 Dec, the review): the port was always 8765, and any Friday
answering there was taken for yours. A second person on the computer opened the first one's week, and could change it;
beside another program on that port (Anki's AnkiConnect) Friday never started. Linux says who listens on a port
(/proc/net/tcp), so yours is known before anything is sent, and yours moves to a free port, once, and stays there."""

import http.server
import importlib.util
import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

ASK = Path(__file__).resolve().parents[1] / "Linux" / "ask.py"
LONG = "read the chapter and " * 60 + "send notes"
spec = importlib.util.spec_from_file_location("friday_ask", ASK)
assert spec and spec.loader


class Friday(http.server.BaseHTTPRequestHandler):
    sent: list[tuple[str, dict]]
    slow = 0.0  # seconds before it answers a question; its page comes at once
    refuses: dict | None = None  # what it says to a command it won't do
    lost = 0  # how many commands it does and then never answers; with some, each's Idempotency-Key is kept too
    status: object = {"server_pid": 7, "ready": True}  # what it says of itself; None: only that something broke

    def answer(self, what: object) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(what).encode())

    def do_GET(self) -> None:
        if self.path == "/":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<!doctype html><html><head><title>Friday</title></head></html>")
            return
        time.sleep(self.slow)
        if self.status is None:
            self.send_error(500)
            return
        self.answer(self.status)

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).sent.append((self.path, body))
        if self.lost:
            body["key"] = self.headers["Idempotency-Key"]
        if self.refuses is not None:
            said = json.dumps(self.refuses).encode()
            self.send_response(422)
            self.end_headers()
            self.wfile.write(said)
            return
        if len(self.sent) <= self.lost:
            return
        self.answer({"result": {"test_user": {"device": "x"}}})

    def log_message(self, *_: object) -> None:
        pass


class Computer:
    """Ports as Linux lists them: each with the person listening on it."""

    def __init__(self, folder: Path) -> None:
        self.proc = folder / "proc"
        (self.proc / "net").mkdir(parents=True)
        self.root = folder / "friday-app"
        self.root.mkdir()
        self.held: list[socket.socket] = []
        self.rows: list[str] = []
        self.write()

    def write(self) -> None:
        head = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        (self.proc / "net" / "tcp").write_text(head + "".join(self.rows))

    def listens(self, port: int, uid: int, address: str = "0100007F", state: str = "0A") -> None:
        n = len(self.rows)
        self.rows.append(f"  {n:2}: {address}:{port:04X} 00000000:0000 {state} 00000000:00000000 00:00000000 00000000"
                         f"  {uid:4}        0 {1000 + n} 1 0000000000000000 100 0 0 10 0\n")  # fmt: skip
        self.write()

    def takes(self, port: int, uid: int) -> None:
        """A program of that person's on the port, for real."""
        held = socket.socket()
        held.bind(("127.0.0.1", port))
        held.listen()
        self.held.append(held)
        self.listens(port, uid)

    def leaves(self, port: int) -> None:
        self.held = [h for h in self.held if h.getsockname()[1] != port or h.close()]
        self.rows = [r for r in self.rows if f":{port:04X} " not in r]
        self.write()


ME, OTHER = os.getuid(), os.getuid() + 1


@pytest.fixture
def computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Computer]:
    made = Computer(tmp_path)
    monkeypatch.setenv("FRIDAY_PROC", str(made.proc))
    yield made
    for held in made.held:
        held.close()


@pytest.fixture
def ask(monkeypatch: pytest.MonkeyPatch, computer: Computer):
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with socket.socket() as free:  # never 8765 itself here: that's the Friday of whoever runs this
        free.bind(("127.0.0.1", 0))
        first = free.getsockname()[1]
    monkeypatch.setattr(module, "FIRST", min(first, 65000))
    monkeypatch.setattr(module, "WAITS", 0.2)
    return module


@pytest.fixture
def friday() -> Iterator[tuple[int, list]]:
    kind = type("Its", (Friday,), {"sent": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), kind)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], kind.sent
    server.shutdown()


def said(ask, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code = ask.main(*args)
    return code, capsys.readouterr().out.strip()


def test_your_own_friday_slow_to_answer_isnt_another_program(ask, computer: Computer, friday, capsys) -> None:
    """22 Dec, the review: on a busy computer opening Friday said "Another program is using Friday's port"."""
    port, _ = friday
    computer.listens(port, ME)
    Friday.slow = 2.5
    try:
        assert said(ask, capsys, "status", str(port)) == (0, "")
        assert said(ask, capsys, "taken", str(port))[0] == 1
    finally:
        Friday.slow = 0


# what `ready` ends with, for the scripts that make Friday's first start (friday-open, setup.sh)
SET_UP, NOT_SET_UP = 0, 4


def ready(port: int) -> int:
    """How the real program ends, as the scripts run it: a Python that falls over ends with 1 by itself."""
    return subprocess.run([sys.executable, ASK, "ready", str(port)], capture_output=True, timeout=30).returncode


@pytest.mark.parametrize(
    ("status", "code"),
    [
        ({"server_pid": 7, "ready": True}, SET_UP),
        ({"server_pid": 7, "ready": False}, NOT_SET_UP),
        (None, 1),  # it answers with an error
        ({"server_pid": 7}, 1),  # it doesn't say
        (["another program of yours"], 1),
        ("?", 1),
    ],
)
def test_only_fridays_own_no_says_it_isnt_set_up(friday, computer: Computer, monkeypatch, status, code) -> None:
    """23 Dec, the audit: no answer, or an error, ended as "not set up" did, and the scripts then wrote the first
    start's sleep times and this computer's time zone over the person's own."""
    monkeypatch.setattr(Friday, "status", status)
    assert ready(friday[0]) == code


def test_no_answer_at_all_isnt_a_no(ask, friday, computer: Computer, monkeypatch) -> None:
    port, _ = friday
    monkeypatch.setattr(Friday, "status", {"server_pid": 7, "ready": False})
    monkeypatch.setattr(ask, "PATIENT", 0.3)
    monkeypatch.setattr(Friday, "slow", 1.0)
    assert ask.main("ready", str(port)) not in (SET_UP, NOT_SET_UP), "still planning"
    monkeypatch.setattr(Friday, "slow", 0.0)
    computer.listens(port, OTHER)
    assert ask.main("ready", str(port)) not in (SET_UP, NOT_SET_UP), "another person's Friday"
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        assert ask.main("ready", str(free.getsockname()[1])) not in (SET_UP, NOT_SET_UP), "nobody there"


def test_a_friday_busy_planning_is_waited_for(ask, friday, computer: Computer, monkeypatch) -> None:
    """It has just answered `status`: a real first start gets its sleep times though the next answer takes a while."""
    monkeypatch.setattr(Friday, "slow", 2.5)
    for said, code in ((True, SET_UP), (False, NOT_SET_UP)):
        monkeypatch.setattr(Friday, "status", {"server_pid": 7, "ready": said})
        assert ask.main("ready", str(friday[0])) == code


def test_friday_is_never_asked_through_a_proxy(ask, friday, capsys, monkeypatch) -> None:
    """A school's or an office's proxy, set in the terminal the install line runs in, was asked for this computer's own
    Friday (23 Dec): the installer said it never answered."""
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")  # nobody there
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("urllib.request._opener", None)  # each of the scripts' questions is a Python of its own
    port = str(friday[0])
    assert said(ask, capsys, "status", port)[1] != ""
    assert ask.main("ready", port) == 0 and ask.main("taken", port) == 1


def test_only_your_own_friday_is_yours(ask, computer: Computer, friday, capsys) -> None:
    port, sent = friday
    computer.listens(port, OTHER)
    assert said(ask, capsys, "status", str(port)) == (0, ""), "someone else's Friday isn't yours answering"
    assert said(ask, capsys, "ready", str(port))[0] == 1
    assert said(ask, capsys, "taken", str(port))[0] == 0, "and the port is taken"
    assert said(ask, capsys, "join", str(port), "a" * 20)[0] == 1 and sent == [], "your invite isn't sent to them"
    computer.rows.clear()
    computer.listens(port, ME)
    assert said(ask, capsys, "status", str(port)) == (0, "7")
    assert said(ask, capsys, "ready", str(port))[0] == 0 and said(ask, capsys, "taken", str(port))[0] == 1
    assert said(ask, capsys, "join", str(port), "a" * 20) == (0, "joined") and len(sent) == 1


def test_a_connection_isnt_a_listener_and_every_address_counts(ask, computer: Computer) -> None:
    computer.listens(4000, OTHER, state="01")  # a connection through that port, not a program waiting on it
    assert ask.mine(4000)
    computer.listens(4001, OTHER, address="00000000")  # one listening on every address
    assert not ask.mine(4001)
    head = (computer.proc / "net" / "tcp").read_text().splitlines()[0]
    (computer.proc / "net" / "tcp6").write_text(
        f"{head}\n   0: {'0' * 32}:{4002:04X} {'0' * 32}:0000 0A 0:0 00:0 0  {OTHER}  0 9 1\n"
    )
    assert not ask.mine(4002)


def test_where_linux_doesnt_say_who_listens_friday_goes_on_as_before(ask, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FRIDAY_PROC", str(tmp_path / "none"))
    assert ask.mine(4000)


def test_friday_has_the_usual_port_and_keeps_it(ask, computer: Computer, capsys) -> None:
    first = str(ask.FIRST)
    assert said(ask, capsys, "port", str(computer.root)) == (0, first)
    assert (computer.root / "port").read_text().strip() == first
    assert said(ask, capsys, "port", str(computer.root)) == (0, first)


@pytest.mark.parametrize("whose", [OTHER, ME], ids=["another person's Friday", "another program of yours"])
def test_beside_another_on_that_port_friday_moves_once_and_stays(ask, computer: Computer, capsys, whose: int) -> None:
    computer.takes(ask.FIRST, whose)
    code, moved = said(ask, capsys, "port", str(computer.root))
    assert code == 0 and int(moved) > ask.FIRST
    assert (computer.root / "port").read_text().strip() == moved
    computer.leaves(ask.FIRST)  # what the window keeps goes with the address: it doesn't move back
    assert said(ask, capsys, "port", str(computer.root)) == (0, moved)


def test_your_own_friday_still_answering_keeps_its_port(ask, computer: Computer, friday, capsys, monkeypatch) -> None:
    """One about to end as another starts: it isn't moved away from itself."""
    port, _ = friday
    monkeypatch.setattr(ask, "FIRST", port)
    computer.listens(port, ME)
    assert said(ask, capsys, "port", str(computer.root)) == (0, str(port))


def test_a_port_file_cut_short_or_changed_by_hand_is_the_usual_port(ask, computer: Computer, capsys) -> None:
    for bad in ("", "x", "0", "99999", "80 81"):
        (computer.root / "port").write_text(bad)
        assert said(ask, capsys, "port", str(computer.root)) == (0, str(ask.FIRST)), bad


# ---- friday:// links where the window can't show: the browser opens, and the link was lost (22 Dec, the review)


@pytest.mark.parametrize(
    ("link", "sent", "page"),
    [
        ("friday://add?text=essay 3h & notes", [("/api/c/add", {"text": "essay 3h & notes"})], "-"),
        ("friday://add?text=100%25 C%2B%2B+x", [("/api/c/add", {"text": "100% C+++x"})], "-"),
        ("friday://add?text=", [], "-"),
        # 24 Dec, the audit: over 500 letters, a pasted paragraph, it was left without a word
        (f"friday://add?text={LONG}", [("/api/c/add", {"text": LONG})], "-"),
        ("friday://open?page=inbox", [], "/inbox"),
        ("friday://open", [], "/"),
        ("friday://open?page=nowhere", [], "-"),
        ("friday://new?what=event", [], "/"),
        ("friday://new", [], "/todo"),
        ("friday://join?invite=Inv1te-abcdefghijklmnop",
         [("/api/c/update_test_invite", {"invite": "Inv1te-abcdefghijklmnop"})], "/settings/updates"),
        ("friday://join?invite=short", [], "-"),
        ("friday://nonsense", [], "-"),
    ],
)  # fmt: skip
def test_a_link_does_in_the_browser_what_it_does_in_the_window(ask, friday, capsys, link, sent, page) -> None:
    port, got = friday
    assert said(ask, capsys, "link", str(port), link) == (0, page)
    assert got == sent


def test_a_link_that_couldnt_be_done_says_so(ask, computer: Computer, capsys) -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = str(free.getsockname()[1])
    code, words = said(ask, capsys, "link", port, "friday://add?text=essay 3h")
    assert code == 1 and "essay 3h" in words and "wasn't added" in words


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ({"field": "title", "message": "give it a title: what is it?"}, "Give it a title: what is it?"),
        ({"field": "due", "message": "due: friday the 40th isn't a day"}, "Friday the 40th isn't a day"),
        ({"field": None, "message": "A number given is too large"}, "A number given is too large"),
        ({"detail": "no"}, "Friday couldn't do that"),
    ],
)
def test_a_to_do_friday_refused_is_said_with_its_reason(ask, friday, capsys, monkeypatch, answer, why) -> None:
    """24 Dec, the audit: "due fri" has no title, and Friday said so; what was shown was "Friday didn't answer"."""
    monkeypatch.setattr(Friday, "refuses", answer)
    port, sent = friday
    assert said(ask, capsys, "link", str(port), "friday://add?text=due%20fri") == (1, f"“due fri” wasn't added. {why}")
    assert len(sent) == 1, "asked again, it would say the same"


def test_a_long_to_do_is_said_by_how_it_begins(ask, friday, capsys, monkeypatch) -> None:
    monkeypatch.setattr(Friday, "refuses", {"field": None, "message": "No"})
    answer = said(ask, capsys, "link", str(friday[0]), f"friday://add?text={LONG}")
    assert answer == (1, f"“{LONG[:59]}…” wasn't added. No")


def test_a_to_do_whose_answer_was_lost_is_asked_again_as_the_same_one(ask, friday, capsys, monkeypatch) -> None:
    """Said to have failed, it was typed again, and there were two: Friday does one key's command once."""
    monkeypatch.setattr(Friday, "lost", 1)
    port, sent = friday
    assert said(ask, capsys, "link", str(port), "friday://add?text=essay 3h") == (0, "-")
    assert said(ask, capsys, "link", str(port), "friday://add?text=essay 3h") == (0, "-")
    (_, first), (_, again), (_, another) = sent
    assert first["key"] and first == again and first["key"] != another["key"], "typed again, it's another"
