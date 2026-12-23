"""Linux/bundle.sh, which makes Friday's server for Linux: the same steps as the Mac app's (Mac/bundle.sh), and never a
release without Friday's own app keys (23 Dec, the second audit: three versions went to Linux test users without them,
said only in a build's output nobody read). Run on a throwaway tree with stand-ins: it stops where the real one would
start building."""

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def steps(script: str) -> list[str]:
    return [line for line in (REPO / script).read_text().splitlines() if line.startswith('echo "==>')]


def test_the_same_steps_as_the_macs() -> None:
    assert steps("Linux/bundle.sh") == steps("Mac/bundle.sh")


def test_both_packages_bring_the_program_that_reads_a_pdf() -> None:
    """24 Dec: without pdftotext, an AI that takes only text can't read a syllabus or a mail's PDF. Apt and dnf put in
    what a package recommends, and leave it out when it can't be had."""
    recommended = [line for line in (REPO / "Linux/packages.sh").read_text().splitlines() if "Recommends:" in line]
    deb, rpm = recommended
    assert "poppler-utils" in deb
    assert "/usr/bin/pdftotext" in rpm  # by its place: Fedora and openSUSE name the package differently


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for folder in ("Linux", "Mac", "web/dist", "bin"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "web/dist/index.html").write_text("the web app")
    script = tmp_path / "Linux" / "bundle.sh"
    script.write_text((REPO / "Linux" / "bundle.sh").read_text())
    script.chmod(0o755)
    (tmp_path / "bin/uname").write_text('#!/bin/sh\n[ "$1" = -m ] && echo x86_64 || echo Linux\n')
    (tmp_path / "bin/uv").write_text("#!/bin/sh\nexit 7\n")  # building began
    for tool in ("uname", "uv"):
        (tmp_path / "bin" / tool).chmod(0o755)
    return tmp_path


def bundle(tree: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([tree / "Linux/bundle.sh", tree / "out"], capture_output=True, text=True, timeout=30,
                          env={"PATH": f"{tree / 'bin'}:/usr/bin:/bin", "HOME": str(tree), **env})  # fmt: skip


@pytest.mark.parametrize("dead_link", [False, True])
def test_a_release_without_the_app_keys_stops_before_building(tree: Path, dead_link: bool) -> None:
    if dead_link:  # as debian had it: a link to a file only the Mac has
        (tree / "Mac/app_keys.json").symlink_to(tree / "not-here.json")
    done = bundle(tree, FRIDAY_RELEASE="1")
    assert done.returncode == 1 and "No app keys here for a release" in done.stderr
    assert bundle(tree).returncode == 7, "a build to try has none, as in anyone's fork"


@pytest.mark.parametrize("where", ["Linux", "Mac"])
def test_a_release_takes_the_copy_sent_along_or_the_checkouts_own(tree: Path, where: str) -> None:
    (tree / where / "app_keys.json").write_text("{}")
    if where == "Linux":
        (tree / "Mac/app_keys.json").symlink_to(tree / "not-here.json")
    assert bundle(tree, FRIDAY_RELEASE="1").returncode == 7
