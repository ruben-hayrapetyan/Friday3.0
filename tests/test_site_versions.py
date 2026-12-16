"""The public site names everyone's version as people see it (16 Dec, the owner: everyone's versions end in .0 and test
users' in .1, and nobody sees that last number): the home page's download and version, Help's file name, and What's
new, built from pages/ by build_pages.py as the hub's Release builds them, on a copy with a four-number record."""

import json
from pathlib import Path

import pytest

import build_pages

ROOT = Path(__file__).resolve().parent.parent
NOTES = {"summary": "Timers as equals.", "new": [], "changed": ["Two timers side by side"], "fixed": []}


@pytest.fixture
def built(tmp_path: Path) -> dict[str, str]:
    root = tmp_path / "site"
    for part in ("pages", "releases"):
        (root / part).mkdir(parents=True)
        for f in (ROOT / part).iterdir():
            if f.is_file():
                (root / part / f.name).write_bytes(f.read_bytes())
    (root / build_pages.TERMS).write_text((ROOT / build_pages.TERMS).read_text())
    old = json.loads((ROOT / "releases" / "released.json").read_text())
    new = {"version": "0.8.0.0", "released": "2026-12-16", "sha256": "0" * 64, "bytes": 250_000_000, "commit": "",
           "notes": NOTES}  # fmt: skip
    (root / "releases" / "released.json").write_text(json.dumps({"current": "0.8.0.0",
                                                                 "versions": [new, *old["versions"]]}))  # fmt: skip
    (root / "site").mkdir()
    build_pages.build(root)
    return {f.name: f.read_text() for f in (root / "site").glob("*.html")}


def test_everyones_version_is_shown_without_its_last_number(built: dict[str, str]) -> None:
    home = built["index.html"]
    assert home.count('href="/get/Friday-0.8.0.dmg"') == 2 and "Version 0.8.0 ·" in home
    assert "Friday-0.8.0.dmg" in built["help.html"]
    news = built["whats-new.html"]
    assert "<h2>Friday 0.8.0</h2>" in news and 'href="/get/Friday-0.8.0.dmg"' in news and 'id="0.8.0"' in news
    assert "<h2>Friday 0.6.18</h2>" in news  # from before the lines, as it was
    assert not any("0.8.0.0" in text for text in built.values())
