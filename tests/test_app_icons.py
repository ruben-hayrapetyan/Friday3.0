"""Friday's icon wherever an app is made of it. 22 Dec: the web app's icons were still October's placeholder, a white
bar in a blue circle: a phone's Home Screen showed it, and Friday for Linux put it in the app menu."""

import re
import struct
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ICONS = {192: ROOT / "web/public/icon-192.png", 512: ROOT / "web/public/icon-512.png"}
NAVY = (27, 57, 94)  # about the icon's own, top to bottom


def pixels(png: bytes) -> tuple[int, int, list[bytes], int]:
    """A PNG's width, height, rows and bytes a pixel (8 bits a channel, not interlaced), read with nothing installed."""
    width, height, depth, kind, _, _, interlaced = struct.unpack(">IIBBBBB", png[16:29])
    assert depth == 8 and not interlaced and kind in (2, 6), (depth, kind, interlaced)
    each = 3 if kind == 2 else 4
    data, at = b"", 8
    while at < len(png):
        (length,) = struct.unpack(">I", png[at : at + 4])
        if png[at + 4 : at + 8] == b"IDAT":
            data += png[at + 8 : at + 8 + length]
        at += length + 12
    raw, rows, before = zlib.decompress(data), [], bytearray(width * each)
    for y in range(height):
        start = y * (width * each + 1)
        how, row = raw[start], bytearray(raw[start + 1 : start + 1 + width * each])
        for i in range(len(row)):
            left, up = row[i - each] if i >= each else 0, before[i]
            corner = before[i - each] if i >= each else 0
            guess = left + up - corner
            nearest = min((abs(guess - left), 0, left), (abs(guess - up), 1, up), (abs(guess - corner), 2, corner))[2]
            row[i] = (row[i] + (0, left, up, (left + up) // 2, nearest)[how]) & 255
        rows.append(bytes(row))
        before = row
    return width, height, rows, each


@pytest.mark.parametrize("size", ICONS)
def test_the_web_apps_icons_are_fridays_navy_f_to_the_edges(size: int) -> None:
    """To the edges: a phone cuts its own shape out of it (the manifest says "maskable")."""
    width, height, rows, each = pixels(ICONS[size].read_bytes())
    assert (width, height) == (size, size)

    def at(x: float, y: float) -> tuple[int, ...]:
        i = int(x * (size - 1)) * each
        return tuple(rows[int(y * (size - 1))][i : i + each])

    for corner in ((0, 0), (1, 0), (0, 1), (1, 1)):
        color = at(*corner)
        assert color[3:] in ((), (255,)) and all(abs(a - b) < 60 for a, b in zip(color, NAVY, strict=False)), color
    assert min(at(0.43, 0.5)[:3]) > 230  # the F's stem
    assert max(at(0.62, 0.62)[:3]) < 160  # and beside it, where the placeholder's bar was


def test_the_web_apps_large_icon_is_the_sites() -> None:
    """One icon, made once (scripts/make_favicons.py): the web app's can't be left behind again."""
    assert ICONS[512].read_bytes() == (ROOT / "site/images/icon-512.png").read_bytes()


def test_the_manifest_names_the_icons_that_are_there() -> None:
    named = re.findall(r'src: "([^"]+)", sizes: "(\d+)x\2"', (ROOT / "web/vite.config.ts").read_text())
    assert {(ROOT / "web/public" / name, int(size)) for name, size in named} == {(p, s) for s, p in ICONS.items()}
