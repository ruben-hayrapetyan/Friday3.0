"""Does what the steps of server/post.py ask for, on a computer's own Friday: asks the postbox, seals and opens. A page
has the browser do it (web/src/page/post.ts), and either can open what the other sealed: tests/devices/test_carrier.py
and web/src/page/post.test.ts hold both to the same letter."""

import secrets
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

import httpx

from friday.server.post import Between, Fetch, Open, Pair, Seal, Steps

SEALED = b"\x01"  # how: AES-GCM with 256 bits, a nonce of 12 bytes before what's sealed


class Carrier:
    """Does what the steps ask for, on a computer's own Friday."""

    def __init__(self, at: httpx.Client,
                 one_at_a_time: Callable[[], AbstractContextManager[None]] = nullcontext) -> None:  # fmt: skip
        self.at, self.one_at_a_time = at, one_at_a_time

    def run[T](self, steps: Steps[T]) -> T:
        reply = None
        while True:
            try:
                with self.one_at_a_time():
                    asked = steps.send(reply)
            except StopIteration as done:
                return done.value
            reply = self.fetch(asked) if isinstance(asked, Fetch) else CRYPT[type(asked)](*asked)

    def fetch(self, asked: Fetch) -> tuple[int, bytes]:
        try:
            said = self.at.request(asked.method, f"/post/{asked.path}", content=asked.body, timeout=asked.wait_s + 20,
                                   headers={"authorization": asked.address})  # fmt: skip
        except httpx.HTTPError:
            return 0, b""
        return said.status_code, said.content


def seal(key: str, said: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = secrets.token_bytes(12)
    return SEALED + nonce + AESGCM(bytes.fromhex(key)).encrypt(nonce, said, SEALED)


def opened(key: str, sealed: bytes) -> bytes | None:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not sealed.startswith(SEALED):
        return None
    try:
        return AESGCM(bytes.fromhex(key)).decrypt(sealed[1:13], sealed[13:], SEALED)
    except (InvalidTag, ValueError):
        return None


def pair() -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

    mine = ec.generate_private_key(ec.SECP256R1())
    return (mine.private_bytes(Encoding.DER, PrivateFormat.PKCS8, NoEncryption()),
            mine.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))  # fmt: skip


def between(mine: str, theirs: str) -> bytes:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_der_private_key

    half = load_der_private_key(bytes.fromhex(mine), None)
    assert isinstance(half, ec.EllipticCurvePrivateKey)
    return half.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(half.curve, bytes.fromhex(theirs)))


CRYPT: dict[type, Callable[..., Any]] = {Seal: seal, Open: opened, Pair: pair, Between: between}
