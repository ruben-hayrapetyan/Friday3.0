"""The walk through the app in real browsers (tests/walk/): run only when asked, as it takes minutes per person.

    FRIDAY_WALK=1 uv run pytest tests/walk                  a spread of sample people, Chrome and WebKit, 1440, 390
    FRIDAY_WALK=1 FRIDAY_WALK_PROFILES=all uv run pytest tests/walk     every sample person (50)
    FRIDAY_WALK=1 FRIDAY_WALK_PROFILES=alex,kira FRIDAY_WALK_BROWSERS=chrome uv run pytest tests/walk
    FRIDAY_WALK=checks uv run pytest tests/walk             only the walk's own rules, on made-up pages (seconds)
    FRIDAY_WALK=page uv run pytest tests/walk               only Friday in a page, in WebKit (test_page_in_webkit.py)

Both run headless (no window, so they don't take your screen); FRIDAY_WALK_HEADED=1 opens their windows to watch.
FRIDAY_WALK_WIDTHS (1440,390), FRIDAY_WALK_MOST (things pressed per kind on a page, 12), FRIDAY_WALK_OUT (where the
screenshots of problems go; FRIDAY_WALK_SHOTS=1 for every state too). The sample serves web/dist: build it first
(`npx --yes pnpm@10.12.1 build` in web/), or name another in FRIDAY_WEB_DIST.

WebKit (the engine the Mac app draws with, from Playwright; Safari itself can't run hidden and took the screen, 4 Dec)
needs, once: `uv run playwright install webkit`. Without it WebKit's runs are skipped, saying so.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

WALK = os.environ.get("FRIDAY_WALK", "")
ONLY = {"checks": "test_checks", "page": "test_page_in_webkit"}

# One of each kind of person at each end of busy, fresh and lived-in (friday/sim/profiles.py)
SPREAD = ["alex", "riley", "ava", "kira", "leo", "uma", "farah", "gus", "hana"]


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "tests/walk/" not in str(item.fspath):
            continue
        if not WALK:
            item.add_marker(pytest.mark.skip(reason="the walk runs when asked: FRIDAY_WALK=1 (tests/walk/conftest.py)"))
        elif WALK in ONLY and ONLY[WALK] not in str(item.fspath):
            item.add_marker(pytest.mark.skip(reason=f"FRIDAY_WALK={WALK}: only {ONLY[WALK]}.py"))


def chosen_profiles() -> list[str]:
    said = os.environ.get("FRIDAY_WALK_PROFILES", "")
    if said == "all":
        from tests.walk.walk import profiles

        return list(profiles())
    return [p.strip() for p in said.split(",") if p.strip()] or SPREAD


def chosen_browsers() -> list[str]:
    return [b.strip() for b in os.environ.get("FRIDAY_WALK_BROWSERS", "chrome,webkit").split(",") if b.strip()]


def chosen_widths() -> list[int]:
    return [int(w) for w in os.environ.get("FRIDAY_WALK_WIDTHS", "1440,390").split(",") if w.strip()]


@pytest.fixture(scope="session")
def out_dir() -> Path:
    path = Path(os.environ.get("FRIDAY_WALK_OUT") or tempfile.mkdtemp(prefix="friday-walk-out-"))
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture(scope="session")
def browsers():
    """One browser of each kind for the whole run, opened when first wanted."""
    from selenium.common.exceptions import SessionNotCreatedException, WebDriverException

    from tests.walk.walk import open_browser

    opened: dict[str, object] = {}

    def get(name: str):
        if name not in opened:
            try:
                opened[name] = open_browser(name)
            except SessionNotCreatedException as e:
                opened[name] = e
            except WebDriverException as e:
                opened[name] = e
        found = opened[name]
        if isinstance(found, Exception):
            pytest.skip(f"{name} can't be driven here: {str(found).strip().splitlines()[0][:200]}")
        return found

    yield get
    for driver in opened.values():
        if not isinstance(driver, Exception):
            driver.quit()
