"""The iPhone app's icon (iPhone/make-icon.sh draws it with the Mac app's own drawing): 1024 pixels square with no
alpha channel, as the home screen and the App Store take it (an icon with one is turned away), and named by the app's
asset catalog."""

import json
import struct
from pathlib import Path

ICONS = Path(__file__).parents[2] / "iPhone" / "Resources" / "Assets.xcassets" / "AppIcon.appiconset"


def test_the_icon_is_square_1024_and_has_no_alpha() -> None:
    data = (ICONS / "Friday.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, _, color = struct.unpack(">IIBB", data[16:26])
    assert (width, height) == (1024, 1024)
    assert color == 2  # RGB: no alpha


def test_the_catalog_names_it_for_the_iphone() -> None:
    contents = json.loads((ICONS / "Contents.json").read_text())
    assert contents["images"] == [
        {"filename": "Friday.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}
    ]
