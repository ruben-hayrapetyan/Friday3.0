"""Siri and Shortcuts can run Friday's actions on this Mac (2 Dec, the user: "the shortcuts and siri doesn't work at
all. why don't the tests catch this"). The Swift tests checked what Siri says and the build checked that it wrote the
actions' metadata; nothing looked at what macOS needs to run them: an app signed with a Team ID (ad hoc, linkd says
"Unable to get teamId" and runs nothing) and one copy of Friday known to macOS (it had 55). On a Mac only: what
Mac/build.sh built, and your installed Friday (scripts/siri-check.sh, all but the shortcut, which deploy.sh runs)."""

import subprocess
import sys
from pathlib import Path

import pytest

from tests.system.test_beat_plan_system import REPO

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS runs Siri and Shortcuts")
BUILD = REPO / "Mac" / "build"


def has_apple_development() -> bool:
    found = subprocess.run(["security", "find-identity", "-v", "-p", "codesigning"], capture_output=True, text=True)
    return "Apple Development:" in found.stdout


def team_of(app: Path) -> str | None:
    shown = subprocess.run(["codesign", "-dv", str(app)], capture_output=True, text=True).stderr
    team = next((line.split("=", 1)[1] for line in shown.splitlines() if line.startswith("TeamIdentifier=")), None)
    return None if team in (None, "not set") else team


@pytest.mark.parametrize("name", ["Friday.app", "Friday Test.app"])
def test_what_build_sh_built_is_signed_with_a_team_id(name: str) -> None:
    app = BUILD / name
    if not app.exists() or not has_apple_development():
        pytest.skip(f"Mac/build.sh hasn't built {name} here, or there's no Apple Development certificate")
    if app.stat().st_mtime < (REPO / "scripts" / "mac_apps.py").stat().st_mtime:
        pytest.skip(f"{name} was built before builds were signed with a Team ID (2 Dec): build it again")
    assert team_of(app), f"{name} is signed ad hoc: Siri and Shortcuts won't run its actions"


def test_build_sh_signs_with_your_apple_development_certificate_not_ad_hoc() -> None:
    """Read, so it holds on any machine: ad hoc only when there's no certificate (or FRIDAY_LOCAL_IDENTITY says "-")."""
    build = (REPO / "Mac" / "build.sh").read_text()
    assert "Apple Development:" in build and 'codesign --force --sign "$LOCAL_IDENTITY"' in build
    assert "mac_apps.py keep-only" in build, "one copy of each app known to macOS"


@pytest.mark.skipif(not Path("/Applications/Friday.app").exists(), reason="no Friday installed here")
def test_your_installed_friday_can_have_its_actions_run() -> None:
    done = subprocess.run([str(REPO / "scripts" / "siri-check.sh"), "--no-shortcut"], capture_output=True, text=True,
                          timeout=300)  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
