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
from friday.server.link import INVITED_S, OVER, Keys, Link, Newer, keys_said, nine

WAIT_S = 25  # how long to wait for a letter at a time
LONGEST_S = 60  # between two tries, with no internet
UPDATED_S = 3600  # until this Friday may have been updated
ASKED = {"invite": ("name", "at"), "look": ("words",), "join": ("name", "bring")}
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


type Steps[T] = Generator[Fetch | Seal | Open, Any, T]


class Unreached(Exception):
    """No internet, or the postbox isn't well."""


class Post:
    def __init__(self, link: Link, connection: Callable[[], AbstractContextManager[sqlite3.Connection]]) -> None:
        self.link, self.connection = link, connection
        self.failed = 0  # times in a row that the postbox couldn't be reached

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
        if keys is None or letter is None:
            return True
        sealed = yield Seal(keys.key, letter.said)
        try:
            path = f"letters?upto={letter.upto}"
            _, came = yield from self.fetched(Fetch("POST", path, keys.address, sealed))
        except Unreached:
            return False
        with self.connection() as conn:
            self.link.arrived(conn, **json.loads(came))
        return True

    def hear(self, wait_s: int = WAIT_S) -> Steps[float]:
        """What the others said since, once there's any or the wait is over; in how many seconds to ask again."""
        with self.connection() as conn:
            keys, after = self.link.keys(conn), self.link.state(conn)["heard"]
        if keys is None:
            return LONGEST_S
        try:
            born, letters = yield from self.letters(keys, after, wait_s)
            with self.connection() as conn:
                again = self.link.came(conn, born, letters)
        except Unreached:
            self.failed += 1
            return min(LONGEST_S, 2**self.failed)
        except Newer:
            return UPDATED_S
        self.failed = 0
        if again:
            return (yield from self.hear(0))
        return 0

    def letters(self, keys: Keys, after: int, wait_s: int = 0) -> Steps[tuple[str | None, list[Any]]]:
        path = f"letters?after={after}&wait={wait_s}"
        _, came = yield from self.fetched(Fetch("GET", path, keys.address, wait_s=wait_s))
        found, letters = json.loads(came), []
        for n, sealed in found["letters"]:
            letters.append((n, (yield Open(keys.key, base64.b64decode(sealed)))))
        return found["born"], letters

    # ---- what you ask for in Settings → Devices ----

    def asked(self, name: str, given: dict[str, Any]) -> Steps[dict[str, Any]]:
        if missing := next((field for field in ASKED[name] if field not in given), None):
            raise FieldError(missing, "is missing")
        return getattr(self, name)(**{field: given[field] for field in ASKED[name]})

    def devices(self) -> dict[str, Any]:
        with self.connection() as conn:
            return {**self.link.devices(conn), "reached": not self.failed}

    def invite(self, name: str, at: str) -> Steps[dict[str, Any]]:
        """Nine words, and a code to scan that opens Friday (`at`) with them typed."""
        with self.connection() as conn:
            words, keys, said = self.link.invite(conn, name)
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
        with self.connection() as conn:
            self.link.join(conn, born or "", [(n, said) for n, said in letters if said is not None], name, bring)
        yield from self.send()
        return self.devices()
