"""Installing from Terminal (unlinked from the site since 11 Nov, kept for a line someone saved: downloads are
signed and notarized, so there's nothing to skip). Glass box: release/make-install.sh fills in the version, the disk
image's checksum and the site's address, and the script runs nothing until all of it has arrived. Black box over
HTTP: the site serves install.sh for the disk image it offers, and no page shows the line or the steps to allow
Friday. System (on a Mac, FRIDAY_SITE set): the served line really installs Friday, checked, signed and
without the quarantine mark that makes macOS ask."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from test_site import ROOT, SITE, fetch, parsed, site  # noqa: F401  (site is the served-site fixture)

TEMPLATE = ROOT / "release" / "install-template.sh"
ADDRESS = "https://friday-scheduler.com"
LINE = f"curl -fsSL {ADDRESS}/install.sh | sh"


def made(tmp_path: Path, *args: str) -> str:
    """make-install.sh run on a copy of the release folder, with a stand-in disk image."""
    (tmp_path / "release").mkdir()
    for name in ("install-template.sh", "linux-template.sh", "make-install.sh"):
        shutil.copy2(ROOT / "release" / name, tmp_path / "release" / name)
    (tmp_path / "site" / "downloads").mkdir(parents=True)
    (tmp_path / "site" / "downloads" / "Friday-9.9.9.dmg").write_bytes(b"a disk image")
    subprocess.run([str(tmp_path / "release" / "make-install.sh"), "9.9.9", *args], check=True, capture_output=True)
    return (tmp_path / "site" / "install.sh").read_text()


def test_make_install_fills_in_the_version_checksum_and_address(tmp_path: Path) -> None:
    script = made(tmp_path)
    assert "@" not in re.sub(r"\S+@\S+", "", script.replace('"$@"', ""))  # every placeholder filled
    assert 'VERSION="9.9.9"' in script and f'SHA256="{hashlib.sha256(b"a disk image").hexdigest()}"' in script
    assert f'URL="{ADDRESS}/get/Friday-$VERSION.dmg"' in script
    assert subprocess.run(["sh", "-n"], input=script, text=True).returncode == 0


def test_make_install_takes_the_sites_address_once_there_is_a_domain(tmp_path: Path) -> None:
    assert 'URL="https://friday.example/get/' in made(tmp_path, "https://friday.example/")


def test_the_script_runs_nothing_until_it_has_all_arrived() -> None:
    lines = [ln for ln in TEMPLATE.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    assert lines[-1] == "install_friday"
    top_level = [ln for ln in lines if not ln.startswith((" ", "}")) and "()" not in ln]
    assert all(re.match(r"(set -eu|[A-Z0-9_]+=\".*\"|install_friday)$", ln) for ln in top_level), top_level


def test_the_script_checks_the_download_before_installing_and_keeps_the_old_copy_until_then() -> None:
    script = TEMPLATE.read_text()
    assert script.index("shasum -a 256") < script.index("hdiutil attach") < script.index('ditto "$mount')
    assert script.index('"$app.new"') < script.index('rm -r "$app"')  # a failed copy leaves the Friday you have
    assert "pgrep" in script and "Quit it" in script  # never replaces a Friday that's open
    # a Friday.app.new left by a run cut short is cleared, not copied into (audit, 12 Nov: a mix of two versions)
    assert script.index('rm -rf "$app.new"') < script.index('ditto "$mount')


MAC = {  # a Mac with Apple silicon, its downloads and its disk images, wherever the tests run
    "uname": '[ "$1" = -s ] && echo Darwin || echo arm64',
    "sw_vers": "echo 15.1",
    "pgrep": "exit 1",
    "curl": 'touch "$HERE/downloaded"; while [ "$1" != -o ]; do shift; done; echo image > "$2"',
    "shasum": f"echo {hashlib.sha256(b'a disk image').hexdigest()} Friday.dmg",
    "hdiutil": "exit 0",
    "ditto": 'mkdir -p "$2/Contents" && echo new > "$2/Contents/version"',
    "open": 'echo "$1" > "$HERE/opened"',
}


@pytest.fixture
def install(tmp_path: Path) -> Iterator[Callable[[], subprocess.CompletedProcess[str]]]:
    """The script run into a folder of its own, on a stand-in Mac."""
    here = tmp_path / "here"
    (here / "bin").mkdir(parents=True)
    for name, does in MAC.items():
        (here / "bin" / name).write_text(f"#!/bin/sh\n{does}\n")
        (here / "bin" / name).chmod(0o755)
    script = made(tmp_path)
    env = os.environ | {"PATH": f"{here / 'bin'}:{os.environ['PATH']}", "HERE": str(here),
                        "FRIDAY_INSTALL_DIR": str(here / "Applications")}  # fmt: skip
    yield lambda: subprocess.run(["sh"], input=script, env=env, capture_output=True, text=True, timeout=60)
    subprocess.run(["chmod", "-R", "u+w", str(here)], check=False)


def old_friday(tmp_path: Path) -> Path:
    contents = tmp_path / "here" / "Applications" / "Friday.app" / "Contents"
    (contents / "Resources").mkdir(parents=True)
    (contents / "version").write_text("old")
    (contents / "Resources" / "friday").write_text("old")
    return contents


def test_the_script_puts_the_new_version_in_place_of_the_old_one(install, tmp_path: Path) -> None:
    contents = old_friday(tmp_path)
    said = install()
    assert said.returncode == 0, said.stderr
    assert (contents / "version").read_text() == "new\n" and not (contents / "Resources").exists()
    assert (tmp_path / "here" / "opened").exists()


def test_a_friday_of_another_account_is_said_before_the_download(install, tmp_path: Path) -> None:
    """24 Dec, the second audit: after 240 MB, "rm: ...: Permission denied" for every file in it, no sentence, and
    a whole second copy left as Friday.app.new."""
    contents = old_friday(tmp_path)
    contents.chmod(0o555)
    said = install()
    folder = contents.parent.parent
    assert said.returncode == 1 and f"the Friday in {folder} belongs to another account on this Mac" in said.stderr
    assert "FRIDAY_INSTALL_DIR" in said.stderr and "Permission denied" not in said.stderr
    assert not (tmp_path / "here" / "downloaded").exists() and [p.name for p in folder.iterdir()] == ["Friday.app"]


def test_an_old_friday_that_cant_be_taken_away_is_said_and_no_copy_is_left(install, tmp_path: Path) -> None:
    contents = old_friday(tmp_path)
    (contents / "Resources").chmod(0o555)  # only a part of it
    said = install()
    assert said.returncode == 1 and "Friday wasn't installed: couldn't take away the old Friday" in said.stderr
    assert [p.name for p in contents.parent.parent.iterdir()] == ["Friday.app"]
    assert not (tmp_path / "here" / "opened").exists()


def test_the_script_served_is_the_one_the_template_makes() -> None:
    """A change to the template reaches the site with the next version, or with this."""
    served = (SITE / "install.sh").read_text()
    version, digest = re.search(r'VERSION="(.+)"', served)[1], re.search(r'SHA256="(.+)"', served)[1]
    filled = TEMPLATE.read_text().replace("@VERSION@", version).replace("@SHA256@", digest).replace("@SITE@", ADDRESS)
    assert served == filled


def test_the_site_serves_the_script_for_the_disk_image_it_offers(site: str) -> None:  # noqa: F811
    status, body = fetch(site, "/install.sh")
    script = body.decode()
    version = re.search(r'VERSION="([^"]+)"', script)
    assert status == 200 and version
    assert f"/get/Friday-{version[1]}.dmg" in parsed(site, "index.html").links  # the same as the button
    dmg = SITE / "downloads" / f"Friday-{version[1]}.dmg"
    if not dmg.exists():
        pytest.skip("the disk image is kept on the laptop, not in git")
    digest = hashlib.sha256()
    with dmg.open("rb") as image:
        for chunk in iter(lambda: image.read(1 << 20), b""):
            digest.update(chunk)
    assert f'SHA256="{digest.hexdigest()}"' in script


@pytest.mark.parametrize("page", ["index.html", "help.html", "privacy.html"])
def test_signed_downloads_need_no_terminal_line_and_no_steps_to_allow_them(site: str, page: str) -> None:  # noqa: F811
    """Downloads are signed and notarized (PROGRESS C88; HOSTED H178-H180): the pages no longer offer the Terminal
    line nor explain macOS's warning; install.sh stays, unlinked, for a line someone saved."""
    text = fetch(site, "/" + page)[1].decode()
    assert LINE not in text and 'href="/install.sh"' not in text
    assert "Open Anyway" not in text and "isn't signed by Apple" not in text
    assert f'URL="{ADDRESS}/' in fetch(site, "/install.sh")[1].decode()  # still served, for a saved line


@pytest.mark.skipif(sys.platform != "darwin" or not os.environ.get("FRIDAY_SITE"), reason="a Mac, FRIDAY_SITE=URL")
def test_the_served_line_installs_friday_without_the_mark_that_makes_macos_ask(tmp_path: Path) -> None:
    # the real line, from the real site, into a folder of its own; `open` stood in for, so nothing starts
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "open").write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/opened"\n')
    (tmp_path / "bin" / "open").chmod(0o755)
    env = os.environ | {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin",
                        "FRIDAY_INSTALL_DIR": str(tmp_path / "Applications")}  # fmt: skip
    line = f"curl -fsSL {os.environ['FRIDAY_SITE'].rstrip('/')}/install.sh | sh"
    subprocess.run(["sh", "-c", line], env=env, check=True, timeout=900)
    app = tmp_path / "Applications" / "Friday.app"
    assert (tmp_path / "opened").read_text().strip() == str(app)
    assert (app / "Contents/Resources/friday/python/bin/python3.12").exists()
    marks = subprocess.run(["xattr", str(app)], capture_output=True, text=True).stdout
    assert "com.apple.quarantine" not in marks
    assert subprocess.run(["codesign", "--verify", "--strict", str(app)]).returncode == 0
    assert not (tmp_path / "Applications" / "Friday.app.new").exists()
