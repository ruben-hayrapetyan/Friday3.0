"""scripts/github-release.sh, run as it is, with a stand-in for GitHub's command (`gh`) that writes down how it was
called, on a scratch copy of releases/released.json. 16 Dec, the owner: everyone's versions end in .0 and test users'
in .1, and nobody sees that last number: everyone's 0.8.0.0 is tagged v0.8.0 and titled "Friday 0.8.0"; a test users'
version never goes on GitHub (nothing public changes until it's released to everyone)."""

import json
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
NOTES = {"summary": "Timers side by side.", "new": [], "changed": ["Two timers as equals"], "fixed": []}


@pytest.fixture
def scratch(tmp_path: Path) -> dict[str, Path]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "releases").mkdir()
    script = repo / "scripts" / "github-release.sh"
    script.write_bytes((REPO / "scripts" / "github-release.sh").read_bytes())
    script.chmod(0o755)
    record = {"current": "0.8.0.0", "versions": [{"version": "0.8.0.0", "commit": "abc123", "notes": NOTES}]}
    (repo / "releases" / "released.json").write_text(json.dumps(record))
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    calls = tmp_path / "gh.txt"
    (bin_ / "gh").write_text(f'#!/bin/sh\necho "$*" >> "{calls}"\n[ "$2" != view ]\n')  # nothing there yet
    (bin_ / "gh").chmod(0o755)
    return {"repo": repo, "bin": bin_, "calls": calls}


def publish(scratch: dict[str, Path], version: str) -> subprocess.CompletedProcess:
    env = {"PATH": f"{scratch['bin']}:/usr/bin:/bin", "HOME": str(scratch["repo"])}
    script = str(scratch["repo"] / "scripts" / "github-release.sh")
    return subprocess.run([script, version], env=env, capture_output=True, text=True, timeout=60)


def test_everyones_version_goes_on_github_as_the_number_people_see(scratch: dict[str, Path]) -> None:
    done = publish(scratch, "0.8.0.0")
    assert done.returncode == 0, done.stderr
    made = [line for line in scratch["calls"].read_text().splitlines() if line.startswith("release create")]
    assert len(made) == 1 and made[0].startswith("release create v0.8.0 --target abc123 --title Friday 0.8.0 ")
    assert "On GitHub as v0.8.0." in done.stdout


@pytest.mark.parametrize(("version", "said"), [
    ("0.9.0.1", "0.9.0.1 is test users': only everyone's versions go on GitHub"),
    ("0.8.0", "a number like 0.8.0.0"),
    ("0.8.0.2", "a number like 0.8.0.0"),
])  # fmt: skip
def test_only_everyones_versions_go_on_github(scratch: dict[str, Path], version: str, said: str) -> None:
    done = publish(scratch, version)
    assert done.returncode != 0 and said in done.stderr, done.stderr
    assert not scratch["calls"].exists()
