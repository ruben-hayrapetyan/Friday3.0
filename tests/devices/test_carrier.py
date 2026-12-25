"""What a computer's own Friday and one in a page both seal letters by: each opens what the other sealed."""

import json
from pathlib import Path

import pytest

from friday.server.carrier import opened, seal

# the same letter for the browser's sealing (web/src/page/post.test.ts), sealed once and kept
KEPT = json.loads((Path(__file__).parent / "sealed.json").read_text())
KEY = KEPT["key"]


def test_what_was_sealed_is_opened() -> None:
    sealed = seal(KEY, b"Essay due Friday")
    assert opened(KEY, sealed) == b"Essay due Friday"
    assert b"Essay" not in sealed and seal(KEY, b"Essay due Friday") != sealed


def test_a_letter_sealed_before_is_opened_still() -> None:
    """In the form it had on 25 Dec: letters wait at the postbox for a year, and another Friday may have sealed them."""
    assert opened(KEY, bytes.fromhex(KEPT["sealed"])) == KEPT["said"].encode()


@pytest.mark.parametrize("change", ["key", "first", "middle", "last", "short", "empty", "form"])
def test_one_changed_on_the_way_isnt(change: str) -> None:
    sealed, key = bytearray.fromhex(KEPT["sealed"]), KEY
    if change == "key":
        key = "00" + KEY[2:]
    elif change == "form":
        sealed[0] = 2
    elif change in ("short", "empty"):
        del sealed[10 if change == "short" else 0 :]
    else:
        sealed[{"first": 1, "middle": 20, "last": -1}[change]] ^= 1
    assert opened(key, bytes(sealed)) is None
