"""Leaves this Friday's letters at the postbox (devices/postbox.py) and fetches the others': sealed with your devices'
key on the way out, opened with it here. What's in them is server/link.py's. A page does the same with the browser's
own sealing (web/src/page/post.ts), and either can read what the other sealed."""

import base64
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

import httpx

from friday.core.items import FieldError
from friday.server.link import OVER, Keys, Link, keys_said, nine

SEALED = b"\x01"  # how: AES-GCM with 256 bits, a nonce of 12 bytes before what's sealed
WAIT_S = 25
NO_POSTBOX = "Friday can't reach your other devices just now. Check your internet, then try again"


def seal(key: str, said: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = secrets.token_bytes(12)
    return SEALED + nonce + AESGCM(bytes.fromhex(key)).encrypt(nonce, said, SEALED)


def opened(key: str, sealed: bytes) -> bytes | None:
    """None: it isn't sealed with this key, or it isn't as it was."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not sealed.startswith(SEALED):
        return None
    try:
        return AESGCM(bytes.fromhex(key)).decrypt(sealed[1:13], sealed[13:], SEALED)
    except (InvalidTag, ValueError):
        return None


class Post:
    def __init__(self, link: Link, connection: Callable[[], AbstractContextManager[sqlite3.Connection]],
                 at: httpx.Client) -> None:  # fmt: skip
        self.link, self.connection, self.at = link, connection, at

    def ask(self, method: str, path: str, keys: Keys, **how: Any) -> httpx.Response:
        return self.at.request(method, f"/post/{path}", headers={"authorization": keys.address}, **how)

    # ---- letters ----

    def send(self) -> bool:
        """What there is to tell the others; whether there was any."""
        with self.connection() as conn:
            keys = self.link.keys(conn)
            letter = self.link.to_send(conn) if keys else None
        if keys is None or letter is None:
            return False
        said = self.ask("POST", "letters", keys, params={"upto": letter.upto}, content=seal(keys.key, letter.said))
        said.raise_for_status()
        with self.connection() as conn:
            self.link.arrived(conn, **said.json())
        return True

    def hear(self, wait_s: float = WAIT_S) -> None:
        """What the others said since, once there's any or the wait is over."""
        with self.connection() as conn:
            keys, after = self.link.keys(conn), self.link.state(conn)["heard"]
        if keys is None:
            return
        born, letters = self.letters(keys, after, wait_s)
        with self.connection() as conn:
            again = self.link.came(conn, born, letters)
        if again:
            self.hear(0)

    def letters(self, keys: Keys, after: int, wait_s: float) -> tuple[str | None, list[tuple[int, bytes | None]]]:
        said = self.ask("GET", "letters", keys, params={"after": after, "wait": wait_s}, timeout=wait_s + 15)
        found = said.raise_for_status().json()
        return found["born"], [(n, opened(keys.key, base64.b64decode(sealed))) for n, sealed in found["letters"]]

    # ---- inviting and joining ----

    def invite(self, name: str) -> list[str]:
        with self.connection() as conn:
            invitation = self.link.invite(conn, name)
        self.send()  # before the invitation: whoever takes it up reads this
        words, keys, said = invitation
        self.ask("POST", "invitations", keys, content=seal(keys.key, said)).raise_for_status()
        return words

    def look(self, typed: str) -> str:
        """Whose invitation those words are. It's handed out once, so it's kept here until you `join`."""
        keys = keys_said(nine(typed))
        said = self.ask("POST", "invitations/open", keys)
        invitation = opened(keys.key, said.content) if said.status_code == 200 else None
        if invitation is None:
            raise FieldError("words", OVER if said.status_code in (200, 404) else NO_POSTBOX)
        with self.connection() as conn:
            return self.link.look(conn, invitation)

    def join(self, name: str, bring: bool) -> None:
        born, letters = self.letters(self.link.accepted(), 0, 0)
        with self.connection() as conn:
            self.link.join(conn, born or "", [(n, said) for n, said in letters if said is not None], name, bring)
        self.send()
