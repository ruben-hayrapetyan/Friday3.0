"""Friday for Linux on the site (22 Dec, the user: "we make the linux app, then poublish the new website"; approved:
UI/linux-app, "Getting it": a visitor on Linux gets the .deb, the .rpm or a line for the terminal). Glass box: the pages
say it only when the current version has a Linux download (releases/released.json, written by the hub), download.js
turns a Linux visitor's buttons to it, and release/make-install.sh makes linux.sh. Black box: linux.sh run on
stand-ins for the download, the computer and setup.sh."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
from test_site import HARNESS, MAC_CHROME, MAC_SAFARI, ROOT, SITE

sys.path.insert(0, str(ROOT))
import build_pages  # noqa: E402

LINUX = {"sha256": "a" * 64, "bytes": 355_891_325, "deb": {"sha256": "b" * 64, "bytes": 356_014_272},
         "rpm": {"sha256": "c" * 64, "bytes": 356_000_000}}  # fmt: skip


def built(tmp_path: Path, linux: dict | None) -> dict[str, str]:
    """The pages as the hub's Release builds them, the current version with a Linux download or without."""
    root = tmp_path / "site-root"
    shutil.copytree(ROOT / "pages", root / "pages")
    shutil.copy2(ROOT / "TERMS.md", root / "TERMS.md")
    (root / "site").mkdir()
    (root / "releases").mkdir()
    notes = {"summary": "Friday is on Linux.", "new": ["Friday for Linux."], "changed": [], "fixed": []}
    version = {"version": "9.9.9.0", "released": "2026-12-23", "sha256": "d" * 64, "bytes": 240_000_000, "notes": notes}
    (root / "releases" / "released.json").write_text(
        json.dumps({"current": "9.9.9.0", "versions": [version | ({"linux": linux} if linux else {})]})
    )
    build_pages.build(root)
    return {p.name: p.read_text() for p in (root / "site").glob("*.html")}


def test_with_a_linux_download_the_home_page_offers_all_three_ways(tmp_path: Path) -> None:
    home = built(tmp_path, LINUX)["index.html"]
    assert 'href="/get/Friday-9.9.9-linux-x86_64.deb" download' in home
    assert 'href="/get/Friday-9.9.9-linux-x86_64.rpm" download' in home
    assert "curl -fsSL https://friday-scheduler.com/linux.sh | bash" in home
    assert "356 MB" in home and "Linux versions are planned" not in home
    assert "<summary>Is there a Linux version?</summary><p>Yes" in home
    assert "<summary>Is there a Windows or Android version?</summary>" in home


def test_everyone_sees_friday_for_linux_whatever_they_visit_from(tmp_path: Path) -> None:
    """25 Dec, on a Mac: "i don't think the linux version is there". Its downloads were hidden but from Linux, with one
    small line at the bottom of the page in their place."""
    home = built(tmp_path, LINUX)["index.html"]
    section = re.search(r'<div class="for-linux" id="linux"([^>]*)>(.*?)</div>\n  </div></section>', home, re.S)
    assert section and "hidden" not in section[1] and "data-" not in section[1]
    assert "<h3>Friday for Linux</h3>" in section[2] and section[2].count('class="way"') == 3
    assert "hidden" not in section[2]
    # The Mac's in the middle, both downloads filled (25 Dec: "make download for mac still the button in the middle",
    # "make them both white still")
    actions = re.search(r'<div class="actions">(.*?)</div>', home, re.S)[1]
    assert re.findall(r'<a class="(.*?)".*?>(.*?)</a>', actions) == [
        ("button", "Download for Linux"), ("button", "Download for Mac"), ("button ghost", "See how it plans")
    ]  # fmt: skip
    assert '<a class="button" href="#linux" data-mac-only>Download for Linux</a>' in actions
    assert "Apple silicon Mac (macOS 14 or later) or 64-bit Linux · " in home
    assert "On Linux too:" not in home  # said once


def test_a_button_put_away_isnt_seen() -> None:
    """A button's own display wins over `hidden`: on Linux and on a phone the Mac's second button has to go."""
    assert re.search(r"^\.button\[hidden\][^{]*\{ display: none; \}", (SITE / "style.css").read_text(), re.M)


def test_without_one_nothing_says_there_is(tmp_path: Path) -> None:
    pages = built(tmp_path, None)
    for name, text in pages.items():
        assert "linux.sh" not in text and "linux-x86_64" not in text, name
        assert "data-linux" not in text, name
    home = pages["index.html"]
    assert "Download for Linux" not in home and "Friday for Linux" not in home and 'href="#linux"' not in home
    assert "Apple silicon, macOS 14 or later · " in home
    assert "<summary>Is there a Windows, Linux or Android version?</summary><p>Not yet." in pages["index.html"]


def test_help_and_privacy_speak_of_linux_only_once_its_out(tmp_path: Path) -> None:
    pages = built(tmp_path, LINUX)
    assert 'id="linux"' in pages["help.html"] and "~/.local/share/friday-app/uninstall.sh" in pages["help.html"]
    assert "~/.local/share/friday" in pages["privacy.html"]
    (tmp_path / "before").mkdir()
    before = built(tmp_path / "before", None)
    assert all("local/share" not in before[name] and "On Linux" not in before[name] for name in before)


def test_help_says_how_to_remove_each_way_it_was_installed(tmp_path: Path) -> None:
    """23 Dec, the second audit: "remove it where you install apps" isn't enough, as Ubuntu's App Center doesn't list an
    app that came as a .deb. The package's name is Linux/packages.sh's on the line that has Linux."""
    page = " ".join(built(tmp_path, LINUX)["help.html"].split())
    removing = page.split("To remove Friday")[1].split("</p>")[0]
    for way in ("sudo apt remove friday-planner", "sudo dnf remove friday-planner", "friday-app/uninstall.sh"):
        assert way in removing, way


def test_privacy_doesnt_promise_linux_what_needs_a_mac(tmp_path: Path) -> None:
    """23 Dec, the audit: "where this page says your Mac, read your computer" had Linux feeding the iPhone app."""
    page = " ".join(built(tmp_path, LINUX)["privacy.html"].split())
    line = page.split("It's the same on Linux")[1].split("</p>")[0]
    assert "Friday on your iPhone, Apple Reminders and Things need a Mac" in line


def test_what_differs_on_linux_is_said_wherever_the_macs_way_is(tmp_path: Path) -> None:
    """22 Dec, the review: where the data is and where the timer shows were the Mac's alone, and with no icon in the top
    bar the only way said to quit Friday wasn't there."""
    pages = built(tmp_path, LINUX)
    data = pages["index.html"].split("Where is my data?")[1].split("</details>")[0]
    assert "Library/Application Support/Friday" in data and "~/.local/share/friday" in data
    assert "the menu bar (the top bar on Linux) shows what's running" in pages["features.html"]
    assert "Ctrl+Q" in pages["help.html"].split('id="linux"')[1]
    (tmp_path / "before").mkdir()
    before = built(tmp_path / "before", None)
    assert "the menu bar shows what's running" in before["features.html"]


def test_what_ubuntu_asks_about_the_package_is_said_beside_it(tmp_path: Path) -> None:
    """Seen on a real Ubuntu 24.04, 22 Dec: its App Center calls the .deb "Potentially unsafe"."""
    pages = built(tmp_path, LINUX)
    help_ = pages["help.html"].split('id="linux"')[1]
    card = pages["index.html"].split("<h3>Ubuntu, Debian, Mint</h3>")[1].split("</div>")[0]
    for said in (help_, card):
        assert "potentially unsafe" in said and "every app" in said


def test_google_calendar_on_linux_is_said_as_the_app_does_it(tmp_path: Path) -> None:
    """The user, 22 Dec: "why don't the linux ppl js sign into google the same way as mac does": they add Google to the
    computer, in the desktop's own settings; a private link where a desktop has none."""
    pages = built(tmp_path, LINUX)
    question = pages["index.html"].split("Does it work with Google Calendar?")[1].split("</details>")[0]
    for said in (question, pages["help.html"].split('id="linux"')[1]):
        assert "Settings → Online Accounts" in said and "private link" in said
    assert "Internet Accounts" in question  # the Mac's way is still there
    (tmp_path / "before").mkdir()
    assert all("Online Accounts" not in text for text in built(tmp_path / "before", None).values())


@pytest.mark.parametrize("linux", [LINUX, None])
def test_no_page_shows_a_placeholder(tmp_path: Path, linux: dict | None) -> None:
    for name, text in built(tmp_path, linux).items():
        assert "{{" not in text and "}}" not in text, name


def test_every_page_with_the_buttons_code_knows_linux_is_out(tmp_path: Path) -> None:
    for name, text in built(tmp_path, LINUX).items():
        if "/download.js" in text:
            assert '<script src="/download.js" data-linux></script>' in text, name


# The buttons (download.js)


def visit(tmp_path: Path, linux: bool = True, **visitor: object) -> dict:
    if not shutil.which("node"):
        pytest.skip("node isn't installed")
    harness = tmp_path / "harness.cjs"
    shown = HARNESS.replace(
        "global.document = {",
        'const forLinux = [el({ hidden: "" }, "")]; all["[data-for-linux]"] = forLinux;\n'
        f"global.document = {{ currentScript: {{ hasAttribute: (k) => k === 'data-linux' && {json.dumps(linux)} }},",
    ).replace("macOnlyHidden:", "forLinuxHidden: forLinux[0].hidden, macOnlyHidden:")
    harness.write_text(shown)
    script = tmp_path / "download.cjs"
    script.write_text((SITE / "download.js").read_text())
    run = subprocess.run(["node", str(harness), json.dumps(visitor), str(script)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
CHROME = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/142.0 Safari/537.36"
CHROMEBOOK = "Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) AppleWebKit/537.36 Chrome/142.0 Safari/537.36"


@pytest.mark.parametrize("seen_as", [{"agent": FIREFOX}, {"agent": CHROME, "arch": "x86", "uaPlatform": "Linux"}])
def test_a_linux_visitors_buttons_lead_to_the_linux_downloads(tmp_path: Path, seen_as: dict) -> None:
    seen = visit(tmp_path, platform="Linux x86_64", **seen_as)
    assert {(b["text"], b["href"], b["off"]) for b in seen["buttons"]} == {("Download for Linux", "/#linux", None)}
    assert seen["forLinuxHidden"] is False and seen["macOnlyHidden"] is True and seen["note"] is None


def test_an_arm_linux_is_told_friday_needs_intel_or_amd(tmp_path: Path) -> None:
    agent = "Mozilla/5.0 (X11; Linux aarch64; rv:140.0) Gecko/20100101 Firefox/140.0"
    seen = visit(tmp_path, platform="Linux aarch64", agent=agent)
    assert all(b["href"] is None and b["off"] == "true" for b in seen["buttons"])
    assert "Intel or AMD" in seen["note"] and seen["forLinuxHidden"] is True


@pytest.mark.parametrize(
    "visitor",
    [
        {"platform": "MacIntel", "agent": MAC_SAFARI},
        {"platform": "MacIntel", "agent": MAC_CHROME, "arch": "arm"},
    ],
)
def test_a_macs_buttons_stay_the_macs(tmp_path: Path, visitor: dict) -> None:
    seen = visit(tmp_path, **visitor)
    assert all(b["href"] == "/get/Friday-0.4.1.dmg" for b in seen["buttons"]) and seen["forLinuxHidden"] is True


@pytest.mark.parametrize(
    ("platform", "agent", "touch"),
    [
        ("Linux armv8l", "Mozilla/5.0 (Linux; Android 16; Pixel 10) Chrome/142.0 Mobile Safari/537.36", 5),
        ("iPhone", "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)", 5),
        ("Win32", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/142.0", 0),
        ("Linux x86_64", CHROMEBOOK, 0),
    ],
)
def test_a_phone_a_windows_computer_and_a_chromebook_get_no_linux_download(
    tmp_path: Path, platform: str, agent: str, touch: int
) -> None:
    seen = visit(tmp_path, platform=platform, agent=agent, touch=touch)
    assert all(b["href"] is None for b in seen["buttons"]) and seen["forLinuxHidden"] is True
    assert "Linux versions are coming" not in seen["note"]  # it's here


@pytest.mark.parametrize(
    ("agent", "where"),
    [
        ("Mozilla/5.0 (Linux; Android 16; Pixel 10) Chrome/142.0 Mobile Safari/537.36", "on your computer"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)", "on your Mac"),  # Friday for iPhone needs a Mac
    ],
)
def test_a_phone_isnt_told_friday_is_only_for_mac(tmp_path: Path, agent: str, where: str) -> None:
    """25 Dec: "Friday is a Mac app" stood right above "Friday for Linux"."""
    seen = visit(tmp_path, platform="phone", agent=agent, touch=5)
    assert {b["text"] for b in seen["buttons"]} == {"Friday is for Mac and Linux"}
    assert f"Open this page {where} to download it" in seen["note"]


def test_before_there_is_one_a_linux_visitor_is_told_its_coming(tmp_path: Path) -> None:
    seen = visit(tmp_path, linux=False, platform="Linux x86_64", agent=FIREFOX)
    assert "Windows and Linux versions are coming" in seen["note"] and seen["forLinuxHidden"] is True


# linux.sh


def made(tmp_path: Path, with_linux: bool = True) -> Path:
    """make-install.sh run on a copy of release/, with a stand-in download whose setup.sh says what it was given."""
    (tmp_path / "release").mkdir()
    for file in (ROOT / "release").iterdir():
        shutil.copy2(file, tmp_path / "release" / file.name)
    downloads = tmp_path / "site" / "downloads"
    downloads.mkdir(parents=True)
    (downloads / "Friday-9.9.9.dmg").write_bytes(b"a disk image")
    if with_linux:
        inside = tmp_path / "friday-9.9.9.0"
        inside.mkdir()
        (inside / "setup.sh").write_text(
            '#!/bin/bash\necho "setup ran: $#" > "$HOME/ran.txt"\necho "$0" > "$HOME/where.txt"\n'
        )
        (inside / "setup.sh").chmod(0o755)
        with tarfile.open(downloads / "Friday-9.9.9-linux-x86_64.tar.gz", "w:gz") as tar:
            tar.add(inside, "friday-9.9.9.0")
    subprocess.run([str(tmp_path / "release" / "make-install.sh"), "9.9.9"], check=True, capture_output=True)
    return tmp_path / "site" / "linux.sh"


def run(tmp_path: Path, script: str, tool: str = "curl", system: str = "Linux", chip: str = "x86_64",
        changed: bool = False) -> subprocess.CompletedProcess[str]:  # fmt: skip
    """The script piped to bash, as the line does, on a computer that has only `tool` to download with."""
    bin_ = tmp_path / "bin"
    shutil.rmtree(bin_, ignore_errors=True)
    bin_.mkdir()
    download = tmp_path / "site" / "downloads" / "Friday-9.9.9-linux-x86_64.tar.gz"
    for name in ("bash", "sh", "tar", "gzip", "mktemp", "rm", "cut", "cat", "env", "ls", "mkdir"):
        if found := shutil.which(name):
            (bin_ / name).symlink_to(found)
    fetch = f"""#!/bin/bash
echo "{tool} $*" >> "{tmp_path}/asked.txt"
while [ $# -gt 0 ]; do case "$1" in -o|-O) out="$2"; shift 2 ;; *) shift ;; esac; done
cat "{download}" > "$out"{' && echo more >> "$out"' if changed else ""}
"""
    count = "import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], 'rb').read()).hexdigest(), sys.argv[1])"
    sha = f'#!/bin/bash\nexec "{sys.executable}" -c "{count}" "$1"\n'
    files = {"uname": f'#!/bin/bash\n[ "$1" = -s ] && echo {system} || echo {chip}\n',
             "sha256sum": sha}  # fmt: skip
    if tool:
        files[tool] = fetch
    for name, text in files.items():
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {"PATH": str(bin_), "HOME": str(home), "TMPDIR": str(tmp_path / "small")}
    return subprocess.run([str(bin_ / "bash")], input=script, capture_output=True, text=True, env=env, timeout=60)


@pytest.mark.parametrize("tool", ["curl", "wget"])
def test_the_line_downloads_checks_and_sets_it_up(tmp_path: Path, tool: str) -> None:
    script = made(tmp_path).read_text()
    assert "@" not in script.replace('"$@"', "") and 'VERSION="9.9.9"' in script
    done = run(tmp_path, script, tool)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "home" / "ran.txt").read_text() == "setup ran: 0\n"
    asked = (tmp_path / "asked.txt").read_text()
    assert "https://friday-scheduler.com/get/Friday-9.9.9-linux-x86_64.tar.gz?via=terminal" in asked
    unpacked = Path((tmp_path / "home" / "where.txt").read_text().strip()).parent
    assert (tmp_path / "home" / ".cache") in unpacked.parents and not unpacked.exists()  # cleared away after
    assert list((tmp_path / "home" / ".cache").iterdir()) == []
    assert not (tmp_path / "small").exists()


def test_the_download_is_unpacked_in_your_home_folder_not_in_tmp(tmp_path: Path) -> None:
    """23 Dec, the audit: /tmp is in memory on Fedora, Arch and newer Debian, half of it at most: Friday, a gigabyte and
    more, didn't fit on a computer with 4 GB. It goes to your home folder in the end, so there it's also linked, not
    copied."""
    script = made(tmp_path).read_text()
    assert "/tmp" not in script and "TMPDIR" not in script
    done = run(tmp_path, script.replace("set -euo pipefail", "set -euo pipefail\nexport XDG_CACHE_HOME=$HOME/other", 1))
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "home" / "where.txt").read_text().startswith(str(tmp_path / "home" / "other"))


@pytest.mark.parametrize(
    ("how", "said"),
    [
        ({"changed": True}, "isn't the one published"),
        ({"tool": ""}, "neither curl nor wget"),
        ({"system": "Darwin"}, "This line is for Linux"),
        ({"chip": "aarch64"}, "64-bit Intel or AMD"),
    ],
)
def test_what_it_cant_do_is_said_and_nothing_is_set_up(tmp_path: Path, how: dict, said: str) -> None:
    done = run(tmp_path, made(tmp_path).read_text(), **how)
    assert done.returncode == 1 and said in done.stderr, done.stderr
    assert not (tmp_path / "home" / "ran.txt").exists()


def test_a_script_cut_short_runs_nothing(tmp_path: Path) -> None:
    script = made(tmp_path).read_text()
    for upto in range(len(script) // 8, len(script) - 20, len(script) // 8):
        run(tmp_path, script[:upto])
        assert not (tmp_path / "home" / "ran.txt").exists() and not (tmp_path / "asked.txt").exists(), upto


def test_a_version_without_linux_says_its_not_out(tmp_path: Path) -> None:
    script = made(tmp_path, with_linux=False)
    done = subprocess.run(["bash", str(script)], capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
    assert done.returncode == 1 and "isn't out" in done.stderr


def test_its_checksum_is_the_downloads(tmp_path: Path) -> None:
    script = made(tmp_path).read_text()
    download = tmp_path / "site" / "downloads" / "Friday-9.9.9-linux-x86_64.tar.gz"
    assert f'SHA256="{hashlib.sha256(download.read_bytes()).hexdigest()}"' in script
