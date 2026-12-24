"""What Friday for Linux's scripts ask Friday's server (setup.sh, run.sh, friday-open), with Friday's own Python: a
fresh Ubuntu has no curl. Only ever your own Friday: another person's on this computer isn't asked, or told, anything.

    ask.py port ROOT          prints the port your Friday has, and keeps it in ROOT/port: 8765, or the next free one
                              where another person's Friday or another program has that; once moved, it stays
    ask.py status PORT        prints the server's pid when your Friday answers on PORT; nothing otherwise
    ask.py ready PORT         exits 0 when Friday is set up (a time zone and sleep: its first start's init done), 4 when
                              it says it isn't; with anything else (1), it didn't say, and nothing is to be set up
    ask.py taken PORT         exits 0 when something that isn't your Friday answers on PORT
    ask.py join PORT PASS     joins as a test user with a pass from their page; prints "joined" or what was said
    ask.py link PORT LINK     does what a friday:// link asks (Linux/window/link.js), for a Linux that can't show the
                              window; prints the page to open, "-" for none, or why it couldn't
"""

import contextlib
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import unquote

FIRST = 8765
WAITS = 3.0  # seconds for a Friday just stopped to let go of its port
PATIENT = 10.0  # seconds for one that has just started, and is planning, to say whether it's set up
PAGES = {"plan": "/", **{p: f"/{p}" for p in ("todo", "projects", "inbox", "insights", "rules", "settings")}}
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # this computer's: never through a proxy
INVITE = re.compile(r"[A-Za-z0-9_-]{16,}")


def mine(port: int) -> bool:
    """Nobody but you listens on that port, as Linux lists it (server.js reads the same). Where it doesn't say, yes."""
    for table in ("tcp", "tcp6"):
        with contextlib.suppress(OSError, ValueError, IndexError):
            rows = Path(os.environ.get("FRIDAY_PROC", "/proc"), "net", table).read_text().splitlines()[1:]
            for row in rows:
                _, local, _, state, _, _, _, uid, *_ = row.split()
                if state == "0A" and int(local.rsplit(":", 1)[1], 16) == port and int(uid) != os.getuid():
                    return False
    return True


def free(port: int) -> bool:
    with socket.socket() as trying:
        trying.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the server does: one just closed is free
        try:
            trying.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def choose(root: Path) -> int:
    kept = root / "port"
    port = FIRST
    with contextlib.suppress(OSError, ValueError):
        said = int(kept.read_text())
        port = said if 1024 <= said <= 65535 else FIRST
    until = time.monotonic() + WAITS
    while not (there := free(port)) and mine(port) and time.monotonic() < until:
        if status(str(port)):
            there = True  # your own Friday, on its way out: its port stays yours
            break
        time.sleep(0.1)
    if not there:
        port = next((p for p in range(FIRST, min(FIRST + 200, 65536)) if free(p)), port)
    with contextlib.suppress(OSError):  # a full disk: this start still has a port
        new = root / f".port.{os.getpid()}"
        new.write_text(f"{port}\n")
        new.replace(kept)
    return port


def status(port: str) -> str:
    if mine(int(port)):
        with contextlib.suppress(OSError, ValueError):
            return str(ask(port, "/api/q/status").get("server_pid") or "")
    return ""


def link(port: str, asked: str) -> tuple[int, str]:
    found = re.fullmatch(r"friday://([a-z]+)/?(?:\?(.*))?", asked, re.IGNORECASE | re.DOTALL)
    what, query = (found[1].lower(), found[2] or "") if found else ("", "")
    given = {k: unquote(v) for k, _, v in (part.partition("=") for part in reversed(query.split("#")[0].split("&")))}
    if what == "add":
        text = unquote(re.sub(r"^.*?(?:^|&)text=|^(?!.*(?:^|&)text=).*$", "", query, count=1, flags=re.DOTALL)).strip()
        if not text:
            return 0, "-"
        named = f"“{text if len(text) <= 60 else text[:59] + '…'}”"  # a long one by how it begins
        once = str(uuid.uuid4())  # both tries' key: Friday adds it once, though its first answer was lost
        for _ in range(2):
            try:
                ask(port, "/api/c/add", {"text": text}, timeout=30, once=once)
            except urllib.error.HTTPError as refused:
                # 24 Dec, the audit: "due fri" has no title, as Friday said, and this said it didn't answer
                return 1, f"{named} wasn't added. {why(refused)}"
            except (OSError, ValueError):
                continue
            return 0, "-"
        return 1, f"{named} wasn't added: Friday didn't answer."
    if what == "open":
        return 0, PAGES.get((given.get("page") or "plan").lower(), "-")
    if what == "new":
        return 0, "/" if given.get("what", "").lower() == "event" else "/todo"
    if what == "join" and INVITE.fullmatch(given.get("invite", "")):
        code, said = join(port, given["invite"])
        return (0, "/settings/updates") if code == 0 else (code, f"Friday couldn't join: {said}")
    return 0, "-"


def join(port: str, invite: str) -> tuple[int, str]:
    if not mine(int(port)):
        return 1, "your Friday isn't running"
    try:
        said = ask(port, "/api/c/update_test_invite", {"invite": invite}, timeout=60)
    except urllib.error.HTTPError as refused:
        try:
            return 1, str(json.loads(refused.read()).get("message") or refused)
        except ValueError:
            return 1, str(refused)
    except OSError as wrong:
        return 1, str(wrong)
    said = said.get("result", said)  # a command's answer comes as {"result": …}
    joined = (said.get("test_user") or {}).get("device")
    return (0, "joined") if joined else (1, "not joined")


def why(refused: urllib.error.HTTPError) -> str:
    """What Friday said to a command it won't do, as its pages show it (Linux/window/link.js, the same)."""
    try:
        said = json.loads(refused.read())
    except ValueError:
        said = {}
    message = str(said.get("message") or "Friday couldn't do that").removeprefix(f"{said.get('field')}: ")
    return message[:1].upper() + message[1:]


def ask(port: str, path: str, body: dict | None = None, timeout: float = 2, once: str | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    if once:
        headers["Idempotency-Key"] = once
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers)
    with OPEN(request, timeout=timeout) as answer:
        return json.loads(answer.read())


def main(what: str, *rest: str) -> int:
    if what == "port":
        print(choose(Path(rest[0])))
        return 0
    port = rest[0] if rest else ""
    if what == "status":
        if pid := status(port):
            print(pid)
        return 0
    if what == "ready":
        # only its own no is a no (23 Dec, the audit: no answer in two seconds was one too, and what you had chosen was
        # set up afresh); 4, since a Python that falls over ends with 1
        try:
            said = ask(port, "/api/q/status", timeout=PATIENT).get("ready") if mine(int(port)) else None
        except (OSError, ValueError):
            said = None
        return 0 if said is True else 4 if said is False else 1
    if what == "taken":
        if not mine(int(port)):
            return 0
        try:
            with OPEN(f"http://127.0.0.1:{port}/", timeout=2) as page:
                if b"<title>Friday</title>" in page.read(4096):
                    return 1  # your own, slow to say more
        except urllib.error.HTTPError:
            return 0  # something answers, if not with a page
        except OSError:
            return 1
        return 1 if status(port) else 0
    if what in ("join", "link"):
        code, said = (join if what == "join" else link)(port, rest[1])
        print(said)
        return code
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
