"""Leaves this Friday's letters at the postbox (devices/postbox.py) and fetches the others': sealed with your devices'
key on the way out, opened with it here. What's in them is server/link.py's.

What's done in which order is written once, as steps that ask for what they need: something fetched, sealed or opened.
On a computer's own Friday that's server/carrier.py; in a page, the browser (web/src/page/post.ts)."""

import base64
import json
import sqlite3
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager
from typing import Any, NamedTuple

from friday.commands.phones import qr_svg
from friday.core.items import FieldError
from friday.server.link import INVITED_S, OVER, VERSION, Keys, Link, Newer, keys_said, next_key, nine, packed

WAIT_S = 25  # how long to wait for a letter at a time
LONGEST_S = 60  # between two tries, with no internet
UPDATED_S = 3600  # until this Friday may have been updated
TRIES = 10  # to be the one that writes a box's last letter, with others writing to it
ASKED = {"invite": ("name", "at"), "look": ("words",), "join": ("name", "bring"), "rename": ("device", "name"),
         "remove": ("device",), "leave": (), "begin": ()}  # fmt: skip
UNREACHED = "Friday can't reach your other devices just now. Check your internet, then try again"


class Fetch(NamedTuple):
    """Answered with the status and what came; status 0 when nothing did."""

    method: str
    path: str
    address: str
    body: bytes | None = None
    wait_s: int = 0


class Seal(NamedTuple):
    key: str
    said: bytes


class Open(NamedTuple):
    """Answered with None when it isn't sealed with this key, or isn't as it was."""

    key: str
    sealed: bytes


class Pair(NamedTuple):
    """Answered with the two halves of a new key: the private one, which never leaves this device, and the public."""


class Between(NamedTuple):
    """Answered with 32 bytes that this device, by its private half, and another, by its own, work out alike from each
    other's public one, and nobody else can."""

    mine: str
    theirs: str


type Steps[T] = Generator[Fetch | Seal | Open | Pair | Between, Any, T]


class Unreached(Exception):
    """No internet, or the postbox isn't well."""


class Post:
    def __init__(self, link: Link, connection: Callable[[], AbstractContextManager[sqlite3.Connection]],
                 erase: Callable[[str], None]) -> None:  # fmt: skip
        """`erase`: has all this Friday keeps erased, since you removed it on the device by that name."""
        self.link, self.connection, self.erase = link, connection, erase
        self.failed = 0  # times in a row that the postbox couldn't be reached
        # by what the postbox knows each device by, once it said: when it did, how long ago the device had asked it then
        # (ms, seconds), and whether it had read all that this one had
        self.seen: dict[str, tuple[int, int, bool]] | None = None
        self.before = 0  # what this one had when it asked the time before: a device that listens has read that by now

    def fetched(self, asked: Fetch, *fine: int) -> Steps[tuple[int, bytes]]:
        status, came = yield asked
        if status not in (200, *fine):
            raise Unreached(f"{asked.method} {asked.path}: {status}")
        return status, came

    # ---- letters ----

    def send(self) -> Steps[bool]:
        """Tells the others what there is to tell; whether that's done. When it isn't, it's told after the next `hear`:
        one at a time, never two of these at once."""
        with self.connection() as conn:
            keys = self.link.keys(conn)
            letter = self.link.to_send(conn) if keys else None
            after, who = self.link.state(conn)["heard"], self.who(conn)
        if keys is None or letter is None:
            return True
        sealed = yield Seal(keys.key, letter.said)
        try:
            path = f"letters?upto={letter.upto}&after={after}&who={who}"
            _, came = yield from self.fetched(Fetch("POST", path, keys.address, sealed))
        except Unreached:
            return False
        with self.connection() as conn:
            if self.link.keys(conn) == keys:  # else the box was closed since
                self.link.arrived(conn, **json.loads(came))
        return True

    def who(self, conn: sqlite3.Connection) -> str:
        """What the postbox knows this device by."""
        return self.link.who(conn, str(self.link.device(conn))) if self.link.keys(conn) else ""

    def hear(self, wait_s: int = WAIT_S) -> Steps[float]:
        """What the others said since, once there's any or the wait is over; in how many seconds to ask again."""
        with self.connection() as conn:
            keys, after, who = self.link.keys(conn), self.link.state(conn)["heard"], self.who(conn)
        if keys is None:
            return LONGEST_S
        try:
            # the first time only to know who's there: a page shows it
            born, letters = yield from self.letters(keys, after, wait_s if self.seen is not None else 0, who)
            with self.connection() as conn:
                again, last = self.link.came(conn, keys, born, letters)
            if last is not None:
                yield from self.ended(keys, last)
        except Unreached:
            self.failed += 1
            return min(LONGEST_S, 2**self.failed)
        except Newer:
            return UPDATED_S
        self.failed = 0
        if again:
            return (yield from self.hear(0))
        return 0

    def letters(self, keys: Keys, after: int, wait_s: int = 0, who: str = "") -> Steps[tuple[str | None, list[Any]]]:
        path = f"letters?after={after}&wait={wait_s}" + (f"&who={who}" if who else "")
        _, came = yield from self.fetched(Fetch("GET", path, keys.address, wait_s=wait_s))
        found, letters = json.loads(came), []
        if who:
            had, self.before = min(self.before, after), after
            self.seen = {one: (self.link.clock_ms(), ago, read >= had) for one, (ago, read) in found["seen"].items()}
        for n, sealed in found["letters"]:
            letters.append((n, (yield Open(keys.key, base64.b64decode(sealed)))))
        return found["born"], letters

    # ---- one that's gone ----

    def without(self, device: str, erase: bool) -> Steps[None]:
        """Your devices without this one: the last letter of the box they have, and where to go on for each of the rest.
        Written by a device that has read all there is, or one that joined just now would be left out."""
        for _ in range(TRIES):
            yield from self.hear(0)
            told = yield from self.send()
            with self.connection() as conn:
                bye = self.link.goodbye(conn, device, erase)
            if bye is None:
                return
            sealed = {}
            for number, public in bye.rest.items():
                between = yield Between(bye.private, public)
                sealed[number] = (yield Seal(next_key(between), bye.secret.encode())).hex()
            letter = yield Seal(bye.keys.key, packed(bye.letter | {"next": sealed}))
            try:
                if not told:
                    raise Unreached
                path = f"letters?last={bye.after}"
                status, _ = yield from self.fetched(Fetch("POST", path, bye.keys.address, letter), 409, 410)
            except Unreached:
                raise FieldError("device", UNREACHED) from None
            if status == 200:
                break
        else:
            raise FieldError("device", UNREACHED)
        yield from self.hear(0)  # and so it goes on as they do
        yield from self.send()

    def ended(self, keys: Keys, last: dict[str, Any]) -> Steps[None]:
        """What this device does once it has read the last letter of a box."""
        self.seen = None
        with self.connection() as conn:
            if self.link.keys(conn) != keys:  # another that listens here did it
                return
            mine, pair, names = self.link.device(conn), self.link.pair(conn), self.link.names(conn)
        if last["gone"] == mine and last["erase"]:  # whatever Friday wrote it, also a newer one than this
            self.erase(names.get(str(last["device"]), "other device"))
            return
        if last["v"] > VERSION:
            raise Newer
        secret = None
        if last["gone"] != mine and (sealed := last["next"].get(str(mine))):
            between = yield Between(pair["private"], last["by"])
            secret = yield Open(next_key(between), bytes.fromhex(sealed))
        with self.connection() as conn:
            if secret is None:  # it left; or it joined that very second, and nobody knew
                self.link.left(conn, keys)
            else:
                self.link.moved(conn, keys, secret, last)

    # ---- what you ask for in Settings → Devices ----

    def asked(self, name: str, given: dict[str, Any]) -> Steps[dict[str, Any]]:
        if missing := next((field for field in ASKED[name] if field not in given), None):
            raise FieldError(missing, "is missing")
        return getattr(self, name)(**{field: given[field] for field in ASKED[name]})

    def devices(self) -> dict[str, Any]:
        """And when each was last heard from: how many seconds ago, and whether it had read all there is by then."""
        with self.connection() as conn:
            known = self.link.devices(conn)
            for other in known["others"]:
                at, ago, all_of_it = (self.seen or {}).get(self.link.who(conn, other["id"]), (None, 0, False))
                other["ago_s"] = None if at is None else ago + max(0, self.link.clock_ms() - at) // 1000
                other["in_step"] = all_of_it
        # None until it has asked: nothing's known of the others by then
        return {**known, "reached": False if self.failed else None if self.seen is None else True}

    def rename(self, device: str, name: str) -> Steps[dict[str, Any]]:
        with self.connection() as conn:
            self.link.rename(conn, device, name)
        yield from self.send()
        return self.devices()

    def remove(self, device: str) -> Steps[dict[str, Any]]:
        """All Friday has on that device is erased, once it hears of it; the others go on without it."""
        with self.connection() as conn:
            if device == str(self.link.device(conn)):
                raise FieldError("device", "That's this device: leave the others from here, or remove it on another")
        yield from self.without(device, erase=True)
        return self.devices()

    def leave(self) -> Steps[dict[str, Any]]:
        """This device goes on by itself, with the week it has."""
        with self.connection() as conn:
            mine = str(self.link.device(conn))
        yield from self.without(mine, erase=False)
        return self.devices()

    def begin(self) -> Steps[dict[str, Any]]:
        """You've read that this device was removed."""
        with self.connection() as conn:
            self.link.begin(conn)
        yield from ()
        return self.devices()

    def invite(self, name: str, at: str) -> Steps[dict[str, Any]]:
        """Nine words, and a code to scan that opens Friday (`at`) with them typed."""
        with self.connection() as conn:
            first = self.link.keys(conn) is None
        pair = (yield Pair()) if first else None
        with self.connection() as conn:
            words, keys, said = self.link.invite(conn, name, pair)
        sealed = yield Seal(keys.key, said)
        try:
            if not (yield from self.send()):  # before the invitation: whoever takes it up reads this
                raise Unreached
            yield from self.fetched(Fetch("POST", "invitations", keys.address, sealed))
        except Unreached:
            raise FieldError("words", UNREACHED) from None
        # the words after the #: a browser never sends that part to any server
        return {"words": words, "svg": qr_svg(f"{at}#/join/{'-'.join(words)}"), "minutes": INVITED_S // 60}

    def look(self, words: str) -> Steps[dict[str, Any]]:
        """Whose invitation those words are. It's handed out once, so it's kept here until you `join`."""
        keys = keys_said(nine(words))
        try:
            status, came = yield from self.fetched(Fetch("POST", "invitations/open", keys.address), 404)
        except Unreached:
            raise FieldError("words", UNREACHED) from None
        invitation = (yield Open(keys.key, came)) if status == 200 else None
        if invitation is None:
            raise FieldError("words", OVER)
        with self.connection() as conn:
            return self.link.look(conn, invitation)

    def join(self, name: str, bring: bool) -> Steps[dict[str, Any]]:
        try:
            born, letters = yield from self.letters(self.link.accepted(), 0)
        except Unreached:
            raise FieldError("words", UNREACHED) from None
        pair = yield Pair()
        with self.connection() as conn:
            self.link.join(conn, born or "", [(n, said) for n, said in letters if said is not None], name, bring, pair)
        yield from self.send()
        return self.devices()
