"""The postbox: a small server that keeps sealed letters for your devices until each has read them (25 Dec, change 1).
It isn't part of Friday on your computer; it runs somewhere all of them can reach.

It can't read a letter, nor say whose it is. A box's address is a number of 256 bits that only your devices have, made
from the same secret as the key they seal with (server/link.py), and all that's kept of the address is its digest: who
takes the server's files can neither open a letter nor ask for more. It knows how much is in a box, and when each of
its devices last asked, by a number that means nothing to it; and forgets a box nobody has read for a year.

A box can be closed, for good, by its last letter, which takes the place of all the others: your devices go on in
another then, and one you removed can't follow them (server/post.py, `without`).

    python -m friday.devices.postbox --data DIR --port N
"""

import argparse
import asyncio
import base64
import math
import re
import secrets
import sqlite3
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from hashlib import sha256
from ipaddress import IPv6Address, ip_address
from pathlib import Path
from shutil import disk_usage

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

DAY, YEAR = 86400, 365 * 86400
INVITED_S = 15 * 60
DEVICES = 50  # of one box, when each last asked: a person has a few
MB, GB = 2**20, 2**30
LETTER, BOX, INVITATION = 16 * MB, 64 * MB, 4096  # bytes
NEW_BOXES = 40  # a day from one place: a school's whole network is one
ROOM = 5 * GB  # left free on the disk whoever sends what: it isn't the postbox's alone
WAIT_S = 50.0  # the longest one asks to wait: under what's between here and there gives up at
TABLES = """
CREATE TABLE IF NOT EXISTS boxes (
  box BLOB PRIMARY KEY, born TEXT NOT NULL, last INTEGER NOT NULL, read_at INTEGER NOT NULL,
  closed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS seen (
  box BLOB NOT NULL REFERENCES boxes ON DELETE CASCADE, who TEXT NOT NULL, at INTEGER NOT NULL, read INTEGER NOT NULL,
  PRIMARY KEY (box, who));
CREATE TABLE IF NOT EXISTS letters (
  box BLOB NOT NULL REFERENCES boxes ON DELETE CASCADE, n INTEGER NOT NULL, sealed BLOB NOT NULL, PRIMARY KEY (box, n));
CREATE TABLE IF NOT EXISTS invitations (box BLOB PRIMARY KEY, sealed BLOB NOT NULL, until INTEGER NOT NULL);
"""


class Postbox:
    def __init__(self, kept: Path, clock: Callable[[], float]) -> None:
        self.clock = clock
        # one connection, used on the server's one thread
        self.conn = sqlite3.connect(kept, isolation_level=None, check_same_thread=False)
        for how in ("journal_mode = WAL", "foreign_keys = ON", "secure_delete = ON"):
            self.conn.execute(f"PRAGMA {how}")
        self.conn.executescript(TABLES)
        self.folder = kept.parent
        self.waiting: dict[bytes, set[asyncio.Event]] = {}  # by box, one for each that waits
        self.day, self.begun = 0, Counter[str]()  # boxes begun today, by where they're asked from

    def sweep(self) -> None:
        """Once a day: the boxes nobody has read for a year."""
        today = int(self.clock() // DAY)
        if today != self.day:
            self.day = today
            self.begun.clear()
            self.conn.execute("DELETE FROM boxes WHERE read_at < ?", [self.clock() - YEAR])
        self.conn.execute("DELETE FROM invitations WHERE until < ?", [self.clock()])

    def room(self) -> None:
        if disk_usage(self.folder).free < ROOM:
            raise HTTPException(507, "The postbox has no room just now.")

    # ---- letters ----

    async def put(self, asked: Request) -> Response:
        """A letter, in place of those up to `upto`; or, with `last`, the box's last one, in place of all of them, from
        a device that has read as far as that and so all there is. Whoever writes is there, as whoever asks is."""
        box, upto, closes = address(asked), number(asked, "upto"), "last" in asked.query_params
        after, who = number(asked, "after"), named(asked)
        sealed = await body(asked, LETTER)
        self.sweep()
        self.room()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            there = self.conn.execute("SELECT born, last, closed FROM boxes WHERE box = ?", [box]).fetchone()
            if there is not None and there[2]:
                raise HTTPException(410, "This box is closed.")
            if closes:
                upto = number(asked, "last")
                if there is None or upto != there[1]:
                    raise HTTPException(409, "There's more in this box than you've read.")
            if there is None:
                there = (self.begin(box, place(asked)), 0)
            born, n = there[0], there[1] + 1
            self.conn.execute("DELETE FROM letters WHERE box = ? AND n <= ?", [box, upto])
            held = self.conn.execute("SELECT total(length(sealed)) FROM letters WHERE box = ?", [box]).fetchone()[0]
            if held and held + len(sealed) > BOX:
                raise HTTPException(507, "This box is full.")
            self.conn.execute("INSERT INTO letters VALUES (?, ?, ?)", [box, n, sealed])
            self.conn.execute("UPDATE boxes SET last = ?, read_at = ?, closed = ? WHERE box = ?",
                              [n, self.clock(), closes, box])  # fmt: skip
            self.is_there(box, who, n if after == n - 1 else after)  # its own it knows
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")
        for one in self.waiting.get(box, ()):
            one.set()
        return JSONResponse({"n": n, "born": born})

    def begin(self, box: bytes, place: str) -> str:
        if self.begun[place] >= NEW_BOXES:
            raise HTTPException(429, "Too many new boxes today.")
        self.begun[place] += 1
        born = secrets.token_hex(8)
        self.conn.execute("INSERT INTO boxes (box, born, last, read_at) VALUES (?, ?, 0, ?)",
                          [box, born, self.clock()])  # fmt: skip
        return born

    async def get(self, asked: Request) -> Response:
        """The letters after the last one read, once there's one or the wait is over; and when each of the box's devices
        last asked or wrote, how many seconds ago, and how far it had read."""
        box, after, who = address(asked), number(asked, "after"), named(asked)
        until = time.monotonic() + min(WAIT_S, seconds(asked, "wait"))
        self.is_there(box, who, after)
        came = asyncio.Event()
        self.waiting.setdefault(box, set()).add(came)
        try:
            while not (found := self.letters(box, after)) and (left := until - time.monotonic()) > 0:
                came.clear()
                try:
                    await asyncio.wait_for(came.wait(), left)
                except TimeoutError:
                    break
        finally:
            self.waiting[box].discard(came)
            if not self.waiting[box]:
                del self.waiting[box]
        there = self.conn.execute("UPDATE boxes SET read_at = ? WHERE box = ? RETURNING born",
                                  [self.clock(), box]).fetchall()  # fmt: skip
        self.is_there(box, who, after)
        seen = self.conn.execute("SELECT who, ? - at, read FROM seen WHERE box = ?", [int(self.clock()), box])
        return JSONResponse({"born": there[0][0] if there else None, "letters": found,
                             "seen": {one: [max(0, ago), read] for one, ago, read in seen}})  # fmt: skip

    def is_there(self, box: bytes, who: str, read: int) -> None:
        if not who:
            return
        self.conn.execute("INSERT INTO seen SELECT box, ?, ?, ? FROM boxes WHERE box = ? ON CONFLICT (box, who) DO "
                          "UPDATE SET at = excluded.at, read = excluded.read",
                          [who, int(self.clock()), read, box])  # fmt: skip
        self.conn.execute("DELETE FROM seen WHERE box = ? AND who NOT IN (SELECT who FROM seen WHERE box = ? ORDER BY "
                          "at DESC LIMIT ?)", [box, box, DEVICES])  # fmt: skip

    def letters(self, box: bytes, after: int) -> list[tuple[int, str]]:
        found = self.conn.execute("SELECT n, sealed FROM letters WHERE box = ? AND n > ? ORDER BY n", [box, after])
        return [(n, base64.b64encode(sealed).decode()) for n, sealed in found]

    # ---- invitations ----

    async def invite(self, asked: Request) -> Response:
        box, sealed = address(asked), await body(asked, INVITATION)
        self.sweep()
        self.room()
        kept = self.conn.execute("INSERT OR IGNORE INTO invitations VALUES (?, ?, ?)",
                                 [box, sealed, self.clock() + INVITED_S]).rowcount  # fmt: skip
        return JSONResponse({}, 200 if kept else 409)

    async def invited(self, asked: Request) -> Response:
        """Handed out once."""
        self.sweep()
        found = self.conn.execute("DELETE FROM invitations WHERE box = ? RETURNING sealed", [address(asked)]).fetchall()
        if not found:
            raise HTTPException(404, "No such invitation, or it was used or is over.")
        return Response(found[0][0], media_type="application/octet-stream")


def address(asked: Request) -> bytes:
    """What's kept of the address one asks with."""
    said = asked.headers.get("authorization", "")
    if not re.fullmatch("[0-9a-f]{64}", said):
        raise HTTPException(401, "No address.")
    return sha256(bytes.fromhex(said)).digest()


def place(asked: Request) -> str:
    """Where one asks from: a home or a school has 2^64 IPv6 addresses of its own to ask from, and is one place."""
    said = asked.client.host if asked.client else ""
    try:
        found = ip_address(said)
    except ValueError:
        return said
    if not isinstance(found, IPv6Address):
        return said
    return str(found.ipv4_mapped or IPv6Address(int(found) >> 64 << 64))


async def body(asked: Request, most: int) -> bytes:
    """What's sent, read no further than there's room for."""
    said = bytearray()
    async for part in asked.stream():
        said += part
        if len(said) > most:
            raise HTTPException(413, "Too long.")
    return bytes(said)


def number(asked: Request, name: str) -> int:
    said = asked.query_params.get(name, "0")
    if not re.fullmatch(r"\d{1,15}", said, re.ASCII):
        raise HTTPException(400, f"{name}: a number")
    return int(said)


def named(asked: Request) -> str:
    """Which of its box's devices one is, by a number that only they can tell it by (server/link.py); "" unsaid."""
    said = asked.query_params.get("who", "")
    if said and not re.fullmatch("[0-9a-f]{16}", said):
        raise HTTPException(400, "who: 16 letters of a number")
    return said


def seconds(asked: Request, name: str) -> float:
    try:
        said = float(asked.query_params.get(name, "0"))
    except ValueError:
        said = math.nan
    if not 0 <= said < math.inf:
        raise HTTPException(400, f"{name}: seconds")
    return said


def served(kept: Path, clock: Callable[[], float] = time.time) -> Starlette:
    box = Postbox(kept, clock)

    @asynccontextmanager
    async def life(_: Starlette) -> AsyncIterator[None]:
        yield
        box.conn.close()

    app = Starlette(lifespan=life, routes=[
        Route("/post/letters", box.get, methods=["GET"]),
        Route("/post/letters", box.put, methods=["POST"]),
        Route("/post/invitations", box.invite, methods=["POST"]),
        Route("/post/invitations/open", box.invited, methods=["POST"]),
    ])  # fmt: skip
    app.state.box = box
    return app


def main() -> None:
    import uvicorn

    said = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    said.add_argument("--data", type=Path, required=True, help="the folder its letters are kept in")
    said.add_argument("--port", type=int, required=True)
    given = said.parse_args()
    given.data.mkdir(parents=True, exist_ok=True)
    # no list of who asked for what, nor when
    uvicorn.run(served(given.data / "postbox.db"), host="127.0.0.1", port=given.port, access_log=False)


if __name__ == "__main__":
    main()
