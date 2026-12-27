"""scripts/prepare-release.sh, run as it is on a Mac: on a throwaway repo, with a small
stand-in app and stand-ins for ssh and scp that write into a pretend laptop, and for Apple's signing and notarizing
tools (C88: codesign, security, notarytool, stapler and spctl write down how they were called). It refuses what can't
be released, commits the version number, signs the app before the disk image is made, has the image notarized and
stapled, and leaves it waiting with its notes, candidate.json last."""

import hashlib
import json
import plistlib
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="hdiutil makes the disk image")
NOTES = {"summary": "Friday updates itself.", "new": ["An update popup."], "changed": [], "fixed": []}

LINUX_OUTPUTS = ("Linux/build/", "tests/linux/results/")  # what remote-run brings back from debian (H254)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def setup(tmp_path: Path) -> dict[str, Path]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(REPO / "scripts" / "prepare-release.sh", repo / "scripts")
    shutil.copy2(REPO / "scripts" / "set_version.py", repo / "scripts")
    shutil.copytree(REPO / "Mac" / "entitlements", repo / "Mac" / "entitlements")
    shutil.copy2(REPO / "Mac" / "sign.sh", repo / "Mac")
    shutil.copy2(REPO / "Mac" / "try.sh", repo / "Mac")
    (repo / "VERSION").write_text("0.1.0\n")
    # every file that names the version (H174), as small as set_version needs them
    for name, package in (("", "friday"),):  # the hub numbers its own, in Friday-admin (C80)
        (repo / name).mkdir(exist_ok=True)
        (repo / f"{name}pyproject.toml").write_text(f'[project]\nname = "{package}"\nversion = "0.1.0"\n')
        (repo / f"{name}uv.lock").write_text(
            f'[[package]]\nname = "{package}"\nversion = "0.1.0"\nsource = {{ editable = "." }}\n'
        )
    (repo / "web").mkdir()
    (repo / "web" / "package.json").write_text('{\n  "name": "friday-web",\n  "version": "0.1.0"\n}\n')
    (repo / "Mac" / "google_client.json").write_text("{}")  # a stand-in: the real one is never read
    (repo / "Mac" / "app_keys.json").write_text('{"trello_client_id": "stand-in"}')  # downloads carry it (11 Nov)
    (repo / "Linux").mkdir()
    (repo / "Linux" / "build.sh").write_text("#!/bin/bash\n")  # what debian runs: a stand-in below
    # as in Friday's repo, git never has the app keys, nor what debian built and said for Friday for Linux
    (repo / ".gitignore").write_text("app_keys.json\n" + "".join(f"{p}\n" for p in LINUX_OUTPUTS))
    git(repo, "init", "-q")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@t")
    app = tmp_path / "Friday.app" / "Contents"
    app.mkdir(parents=True)
    (app / "Info.plist").write_bytes(plistlib.dumps({"LSMinimumSystemVersion": "14.0"}))
    (app / "MacOS").mkdir()
    # its program: it writes down what it was tried on, and starts unless wont-start says otherwise
    (app / "MacOS" / "Friday").write_text(f"""#!/bin/bash
echo "$* ${{FRIDAY_DATA_DIR:-as it opens}} in $(cd "$(dirname "$0")/../.." && pwd)" >> "{tmp_path}/tried.txt"
[ -f "{tmp_path}/wont-start" ] || exit 0
echo "friday: the server stopped: ImportError" >&2; exit "$(cat "{tmp_path}/wont-start")"
""")
    (app / "MacOS" / "Friday").chmod(0o755)
    knows = app / "Resources" / "friday" / "python" / "lib" / "python3.12" / "site-packages" / "friday" / "server"
    knows.mkdir(parents=True)
    (knows / "tryout.py").write_text("")
    laptop = tmp_path / "laptop"
    laptop.mkdir()
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    # a bad connection: a step named in drops-STEP fails that many times before it goes through
    drops = f'''drops() {{
  n="$(cat "{tmp_path}/drops-$1" 2>/dev/null || echo 0)"
  [ "$n" -gt 0 ] && echo $((n - 1)) > "{tmp_path}/drops-$1"
}}
'''
    (bin_ / "ssh").write_text(f'#!/bin/sh\n{drops}drops ssh && exit 255\ncd "{laptop}" && sh -c "$2"\n')
    # one cut off leaves the part of the file that arrived
    (bin_ / "scp").write_text(f'#!/bin/sh\n{drops}shift\nto="{laptop}/${{2#*:}}"\n'
                              'drops scp && { printf half > "$to"; exit 1; }\ncp "$1" "$to"\n')  # fmt: skip
    calls = tmp_path / "apple.txt"  # each call to Apple's tools, one line each, in order
    log = f'echo "$(basename "$0") $*" >> "{calls}"'
    (bin_ / "security").write_text(f'#!/bin/sh\n{log}\n[ -f "{tmp_path}/no-certificate" ] || '
                                   'echo \'  1) ABC123 "Developer ID Application: Ruben (TEAM1)"\'\n')  # fmt: skip
    (bin_ / "codesign").write_text(f"#!/bin/sh\n{log}\n")
    (bin_ / "spctl").write_text(f"#!/bin/sh\n{log}\n")
    # notarytool: a stored profile unless no-profile is there; Apple's verdict is the file verdict (Accepted)
    (bin_ / "xcrun").write_text(f"""#!/bin/sh
{log}
{drops}case "$1 $2" in
  "notarytool history") [ ! -f "{tmp_path}/no-profile" ] ;;
  "stapler staple") drops staple && {{ echo "CloudKit query for the ticket failed: timed out."; exit 68; }}; true ;;
  "notarytool submit") drops submit && {{ echo '{{"message": "The network connection was lost."}}'; exit 1; }}
    v="$(cat "{tmp_path}/verdict" 2>/dev/null || echo Accepted)"
    printf '{{"id": "sub-1", "status": "%s"}}\\n' "$v" ;;
  "notarytool log") echo "The binary is not signed with a valid Developer ID certificate." ;;
esac
""")
    # debian, for Friday for Linux (H251–H254): a stand-in build of this version, unless linux-fails says no
    (bin_ / "remote-run").write_text(f"""#!/bin/sh
echo "remote-run $*" >> "{tmp_path}/debian.txt"
[ -f "{tmp_path}/linux-fails" ] && {{ echo "Ubuntu 24.04: FAIL libraries missing"; exit 1; }}
v="$(tr -d '[:space:]' < VERSION)"
mkdir -p Linux/build tests/linux/results
# as Linux/build.sh packs it: the app keys are in it when they came whole. A link comes over as a link (tar), to a place
# debian doesn't have.
share="friday-$v/friday/python/share/friday"
mkdir -p "$share"
for keys in Linux/app_keys.json Mac/app_keys.json; do
  [ -f "$keys" ] && [ ! -L "$keys" ] && [ ! -f "{tmp_path}/loses-the-keys" ] && cp "$keys" "$share/"
done
case "$*" in *FRIDAY_GOOGLE_CLIENT=0*) client="" ;; *) client=Linux/google_client.json ;; esac
[ ! -f "$client" ] || cp "$client" "$share/"
[ ! -f "{tmp_path}/with-a-client" ] || echo '{{}}' > "$share/google_client.json"
tar -czf "Linux/build/Friday-$v-linux-x86_64.tar.gz" "friday-$v"
rm -r "friday-$v"
case "$*" in *--keep-packages*)
  printf 'the .deb' > "Linux/build/friday_${{v}}_amd64.deb"
  [ -f "{tmp_path}/no-rpm" ] || printf 'the .rpm' > "Linux/build/friday-$v.x86_64.rpm" ;;
esac
for f in Linux/build/*; do (cd Linux/build && shasum -a 256 "$(basename "$f")" > "$(basename "$f").sha256"); done
cut="$(cat "{tmp_path}/cut-short" 2>/dev/null)"  # on its way back, one arrived with its end missing
[ -z "$cut" ] || for f in Linux/build/*."$cut"; do printf 'F' > "$f"; done
[ -f "{tmp_path}/no-sums" ] && rm Linux/build/*.sha256
true
echo "OK every system" > tests/linux/results/fresh.txt
""")
    for tool in ("ssh", "scp", "security", "codesign", "spctl", "xcrun", "remote-run"):
        (bin_ / tool).chmod(0o755)
    notes = tmp_path / "notes.json"
    notes.write_text(json.dumps(NOTES))
    return {"repo": repo, "app": tmp_path / "Friday.app", "laptop": laptop, "bin": bin_, "notes": notes,
            "calls": calls, "tmp": tmp_path}  # fmt: skip


def apple_calls(setup: dict[str, Path]) -> list[str]:
    return setup["calls"].read_text().splitlines() if setup["calls"].exists() else []


def prepare(
    setup: dict[str, Path],
    version: str,
    notes: Path | None = None,
    extra: dict[str, str] | None = None,
    more: tuple[str, ...] = (),
) -> subprocess.CompletedProcess:
    env = {"PATH": f"{setup['bin']}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(setup["laptop"]),
           "FRIDAY_PREPARE_APP": str(setup["app"]), "FRIDAY_RELEASE_HOST": "laptop",
           "FRIDAY_PREPARE_BETWEEN": "0"} | (extra or {})  # fmt: skip
    script = str(setup["repo"] / "scripts" / "prepare-release.sh")
    return subprocess.run([script, version, str(notes or setup["notes"]), *more], env=env, capture_output=True,
                          text=True, timeout=300)  # fmt: skip


def test_a_prepared_version_waits_on_the_laptop_with_its_notes_and_checksum(setup: dict[str, Path]) -> None:
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 0, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.0"
    image = (folder / "Friday-0.2.0.dmg").read_bytes()  # everyone's file has the number they see (16 Dec)
    waiting = json.loads((folder / "candidate.json").read_text())
    assert waiting["sha256"] == hashlib.sha256(image).hexdigest() and waiting["bytes"] == len(image)
    assert waiting["notes"] == NOTES and waiting["approved"] is False and waiting["version"] == "0.2.0.0"
    repo = setup["repo"]
    assert (repo / "VERSION").read_text().strip() == "0.2.0.0" and waiting["commit"] == git(repo, "rev-parse", "HEAD")
    assert git(repo, "log", "-1", "--format=%s") == "Friday 0.2.0.0, prepared for release"
    numbered = ["VERSION", "pyproject.toml", "web/package.json", "uv.lock"]  # the hub numbers its own (C80)
    assert sorted(git(repo, "show", "--name-only", "--format=", "HEAD").splitlines()) == sorted(numbered)
    assert all("0.2.0.0" in (repo / name).read_text() for name in ("VERSION", "pyproject.toml", "uv.lock"))
    assert json.loads((repo / "web" / "package.json").read_text())["version"] == "0.2.0"  # npm takes three numbers
    assert not git(repo, "status", "--porcelain")
    assert image[-512:-508] == b"koly"  # a real disk image (UDIF), not a copy of the folder


def tried(setup: dict[str, Path]) -> list[str]:
    file = setup["tmp"] / "tried.txt"
    return file.read_text().splitlines() if file.exists() else []


def still_attached(setup: dict[str, Path]) -> bool:
    """Whether the disk image it was tried from is attached still, opened or not (another run's may be)."""
    folder = tried(setup)[0].split(" in ")[1].removesuffix("/mounted/Friday.app")
    return folder.removeprefix("/private") in subprocess.run(["hdiutil", "info"], capture_output=True, text=True).stdout


# 25 Dec, the user: "there shouldn't be a version that doesn't start on a mac unless the mac itself doesn't have up to
# date software"
def test_the_app_is_tried_from_its_disk_image_before_apple_or_anyone_gets_it(setup: dict[str, Path]) -> None:
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 0 and "It starts on a new user's data" in done.stdout, done.stdout + done.stderr
    (only,) = tried(setup)
    assert not still_attached(setup)
    assert only.startswith("--try ") and only.endswith("/mounted/Friday.app"), only
    assert "/new in " in only and "this Mac's data" not in done.stdout, "there's no Friday here but the one tried"
    candidate = json.loads((setup["laptop"] / "friday-releases/candidates/0.2.0.0/candidate.json").read_text())
    assert candidate["minimum_macos"] == "14.0"  # the hub tells each Mac, and an older one isn't offered it


@pytest.mark.parametrize("folder", [".local/share/friday", "Library/Application Support/Friday"])
def test_its_tried_on_this_macs_data_too(setup: dict[str, Path], folder: str) -> None:
    (setup["laptop"] / folder).mkdir(parents=True)
    (setup["laptop"] / folder / "friday.db").write_text("yours")
    done = prepare(setup, "0.2.0.0", extra={"FRIDAY_DATA_DIR": "/somewhere", "FRIDAY_CONFIG": "/else"})
    assert done.returncode == 0 and "It starts on a copy of this Mac's data" in done.stdout, done.stderr
    assert [line.split(" in ")[0] for line in tried(setup)][1:] == ["--try as it opens"], "as the app finds it"


@pytest.mark.parametrize(("ends", "said"), [("1", "doesn't start on"), ("3", "couldn't be tried on")])
def test_one_that_doesnt_start_is_never_sent(setup: dict[str, Path], ends: str, said: str) -> None:
    (setup["tmp"] / "wont-start").write_text(ends)
    done = prepare(setup, "0.2.0.0")
    assert done.returncode != 0 and said in done.stderr and "ImportError" in done.stderr, done.stderr
    assert "this Friday doesn't start on this Mac" in done.stderr
    assert not any("notarytool submit" in call for call in apple_calls(setup)), "Apple was never asked"
    assert not (setup["laptop"] / "friday-releases").exists()
    assert not still_attached(setup), "and its disk image let go of"


def test_one_that_cant_be_tried_or_wont_say_its_macos_is_never_sent(setup: dict[str, Path]) -> None:
    knows = next((setup["app"] / "Contents").rglob("tryout.py"))
    knows.unlink()
    done = prepare(setup, "0.2.0.0")
    assert done.returncode != 0 and "nothing to try it with" in done.stderr and not tried(setup), done.stderr
    knows.write_text("")
    (setup["app"] / "Contents" / "Info.plist").write_bytes(plistlib.dumps({}))
    done = prepare(setup, "0.2.0.0")
    assert done.returncode != 0 and "doesn't say which macOS it needs" in done.stderr, done.stderr
    assert not (setup["laptop"] / "friday-releases").exists()


@pytest.mark.parametrize(("version", "notes", "said"), [
    ("2", NOTES, "a number like 0.8.0.0"),
    ("0.2.0", NOTES, "a number like 0.8.0.0"),  # four numbers since 16 Dec: the last says whose line it is
    ("0.2.0.2", NOTES, "a number like 0.8.0.0"),
    ("0.2.0.1", NOTES, "0.2.0.1 is test users' (it ends in .1): main prepares everyone's, ending in .0"),
    ("0.2.0.0", {"summary": "", "new": ["x"]}, "summary sentence"),
    ("0.2.0.0", {"summary": "s", "new": [], "changed": [], "fixed": []}, "at least one line"),
])  # fmt: skip
def test_it_refuses_what_cant_be_released(setup: dict[str, Path], version: str, notes: dict, said: str) -> None:
    setup["notes"].write_text(json.dumps(notes))
    done = prepare(setup, version)
    assert done.returncode != 0 and said in done.stderr
    assert not (setup["laptop"] / "friday-releases").exists()


def test_it_refuses_uncommitted_changes_and_needs_no_google_client(setup: dict[str, Path]) -> None:
    (setup["repo"] / "VERSION").write_text("9.9.9\n")
    assert "commit or set aside" in prepare(setup, "0.2.0.0").stderr
    git(setup["repo"], "checkout", "--", "VERSION")
    git(setup["repo"], "rm", "-q", "Mac/google_client.json")
    git(setup["repo"], "commit", "-qm", "no client")
    assert "Google client" not in prepare(setup, "0.2.0.0").stderr  # downloads leave it out (C77)


def test_where_the_hub_is_comes_from_a_private_file_and_is_said_when_missing(setup: dict[str, Path]) -> None:
    """The laptop's name and the hub's address aren't in the repo (C80): ~/.config/friday/release.env says them."""
    env = {"PATH": f"{setup['bin']}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(setup["laptop"]),
           "FRIDAY_PREPARE_APP": str(setup["app"])}  # fmt: skip
    script = str(setup["repo"] / "scripts" / "prepare-release.sh")
    done = subprocess.run([script, "0.2.0.0", str(setup["notes"])], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and "say where the hub is" in done.stderr
    assert "tailnet" not in (setup["repo"] / "scripts" / "prepare-release.sh").read_text()


# Signed and notarized (C88, your choice: every prepare-release build)


def test_the_app_is_signed_before_the_image_and_the_image_notarized_and_stapled_before_its_checksum(
    setup: dict[str, Path],
) -> None:
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 0, done.stderr
    calls = apple_calls(setup)
    me = "Developer ID Application: Ruben (TEAM1)"
    app_signed = next(i for i, c in enumerate(calls) if c.startswith("codesign") and c.endswith("/stage/Friday.app"))
    assert f"--sign {me} --options runtime --timestamp --entitlements" in calls[app_signed]
    assert "Mac/entitlements/app.plist" in calls[app_signed]
    image = [i for i, c in enumerate(calls) if "Friday-0.2.0.dmg" in c]  # everyone's: the number they see
    assert [calls[i].split()[:2] for i in image] == [
        ["codesign", "--sign"], ["xcrun", "notarytool"], ["xcrun", "stapler"], ["spctl", "--assess"]
    ]  # fmt: skip
    assert app_signed < image[0] and "--keychain-profile friday-notary --wait" in calls[image[1]]
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.0"
    assert json.loads((folder / "candidate.json").read_text())["sha256"]


@pytest.mark.parametrize(("missing", "said"), [
    ("no-certificate", "no Developer ID Application certificate in your keychain: make one in Xcode"),
    ("no-profile", "profile 'friday-notary' that Apple accepts: store one with xcrun notarytool store-credentials"),
])  # fmt: skip
def test_without_a_certificate_or_a_notary_profile_nothing_is_built_numbered_or_sent(
    setup: dict[str, Path], missing: str, said: str
) -> None:
    (setup["tmp"] / missing).touch()
    done = prepare(setup, "0.2.0.0")
    assert done.returncode != 0 and said in done.stderr  # it says how to fix it, not where a note says so
    assert git(setup["repo"], "log", "-1", "--format=%s") == "start"  # the version wasn't committed
    assert not (setup["laptop"] / "friday-releases").exists()
    assert not any(c.startswith("codesign") for c in apple_calls(setup))


def test_a_version_apple_wont_notarize_isnt_sent_and_apple_s_reasons_are_shown(setup: dict[str, Path]) -> None:
    (setup["tmp"] / "verdict").write_text("Invalid")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode != 0 and "didn't notarize it (Invalid, submission sub-1)" in done.stderr
    assert "not signed with a valid Developer ID" in done.stderr  # notarytool's log of why
    assert not any(c.startswith("xcrun stapler") for c in apple_calls(setup))
    # an answer, not a lost connection: asked for once
    assert sum(c.startswith("xcrun notarytool submit") for c in apple_calls(setup)) == 1
    assert not (setup["laptop"] / "friday-releases").exists()


# 27 Dec: 0.9.1.0 was built, had started here and was accepted by Apple when one lost connection, as the ticket was
# fetched, threw all of it away, 25 minutes in.


@pytest.mark.parametrize("step", ["submit", "staple", "ssh", "scp"])
def test_a_step_over_a_bad_connection_is_tried_again(setup: dict[str, Path], step: str) -> None:
    (setup["tmp"] / f"drops-{step}").write_text("2")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 0, done.stderr
    assert done.stderr.count("trying again") == 2, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.0"
    waiting = json.loads((folder / "candidate.json").read_text())
    assert waiting["sha256"] == hashlib.sha256((folder / "Friday-0.2.0.dmg").read_bytes()).hexdigest()
    assert waiting["version"] == "0.2.0.0" and waiting["linux"]["sha256"]


@pytest.mark.parametrize(("step", "said"), [
    ("submit", "notarytool couldn't send it: {\"message\": \"The network connection was lost.\"}"),
    ("staple", "the ticket couldn't be stapled to the disk image: CloudKit query for the ticket failed: timed out."),
    ("ssh", "the laptop couldn't be reached"),
    ("scp", "Friday-0.2.0.dmg couldn't be sent to the laptop"),
])  # fmt: skip
def test_one_that_never_goes_through_stops_it_and_says_why(setup: dict[str, Path], step: str, said: str) -> None:
    (setup["tmp"] / f"drops-{step}").write_text("99")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode != 0 and f"Not prepared: {said}" in done.stderr, done.stderr
    assert (setup["tmp"] / f"drops-{step}").read_text().strip() == "89"  # ten tries
    assert not list(setup["laptop"].rglob("candidate.json")), "the hub shows nothing of it"


def test_a_named_certificate_and_profile_are_used_as_given(setup: dict[str, Path]) -> None:
    env = {"FRIDAY_SIGN_IDENTITY": "Developer ID Application: Other (TEAM2)", "FRIDAY_NOTARY_PROFILE": "mine"}
    done = prepare(setup, "0.2.0.0", extra=env)
    assert done.returncode == 0, done.stderr
    calls = apple_calls(setup)
    assert not any(c.startswith("security") for c in calls)  # named, so not looked up
    assert any("--sign Developer ID Application: Other (TEAM2)" in c for c in calls)
    assert any(c.startswith("xcrun notarytool submit") and "--keychain-profile mine" in c for c in calls)


def test_a_release_without_the_app_keys_stops_before_building(setup: dict[str, Path]) -> None:
    """11 Nov: downloads carry Friday's own app keys, so Trello, Microsoft, TickTick and Slack sign in for anyone; a
    release made where the keys file is missing would quietly have none, so it stops and says so."""
    (setup["repo"] / "Mac" / "app_keys.json").unlink()
    done = prepare(setup, "0.2.0.0")
    assert done.returncode != 0 and "No Mac/app_keys.json" in done.stderr


# Two lines at once (H236, 22 Nov): test users' version of a fix for everyone is prepared on their line with --with,
# once that line has taken in main (the fix): the hub sends it to test users when the fix goes to everyone.
def test_test_users_version_of_a_fix_says_which_fix_it_goes_with(setup: dict[str, Path]) -> None:
    repo = setup["repo"]
    git(repo, "branch", "-M", "main")
    git(repo, "checkout", "-qb", "next")
    (repo / "breaks.txt").write_text("a feature only test users have\n")
    git(repo, "add", "breaks.txt")
    git(repo, "commit", "-qm", "Breaks")
    done = prepare(setup, "0.3.1.1", more=("--with", "0.2.1.0"))
    assert done.returncode == 0, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.3.1.1"
    waiting = json.loads((folder / "candidate.json").read_text())
    assert waiting["with"] == "0.2.1.0" and waiting["version"] == "0.3.1.1"
    assert (folder / "Friday-0.3.1-test.dmg").exists()  # test users' file says it's theirs
    assert "same_as_with" not in waiting  # test users' line has more than everyone's: its notes for everyone are asked


# 1 Dec: 0.7.5, prepared with 0.6.13 from the same code, was still asked in the hub to go to everyone after 0.6.13 had
@pytest.mark.parametrize("numbers", [False, True])
def test_test_users_version_the_same_as_everyones_says_so(setup: dict[str, Path], numbers: bool) -> None:
    """Their line is main merged in and nothing more, or only its own version numbers on top: the same code."""
    repo = setup["repo"]
    git(repo, "branch", "-M", "main")
    git(repo, "checkout", "-qb", "next")
    if numbers:
        (repo / "VERSION").write_text("0.3.0.1\n")
        git(repo, "add", "VERSION")
        git(repo, "commit", "-qm", "test users' number")
    done = prepare(setup, "0.3.1.1", more=("--with", "0.2.1.0"))
    assert done.returncode == 0, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.3.1.1"
    waiting = json.loads((folder / "candidate.json").read_text())
    assert waiting["same_as_with"] is True


def test_only_with_with_is_anything_the_same(setup: dict[str, Path]) -> None:
    done = prepare(setup, "0.2.1.0")
    assert done.returncode == 0, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.1.0"
    waiting = json.loads((folder / "candidate.json").read_text())
    assert "same_as_with" not in waiting


def test_test_users_version_of_a_fix_needs_main_taken_in_first(setup: dict[str, Path]) -> None:
    repo = setup["repo"]
    git(repo, "branch", "-M", "main")
    git(repo, "checkout", "-qb", "next")
    git(repo, "checkout", "-q", "main")
    (repo / "fix.txt").write_text("the fix\n")
    git(repo, "add", "fix.txt")
    git(repo, "commit", "-qm", "The fix")
    git(repo, "checkout", "-q", "next")
    done = prepare(setup, "0.3.1.1", more=("--with", "0.2.1.0"))
    assert done.returncode != 0 and "merge main into this line first" in done.stderr
    assert apple_calls(setup) == [] and not (setup["laptop"] / "friday-releases").exists()
    for more, said in ((("--with", "0.4.0.1"), "--with names everyone's version"),
                       (("--with", "0.2.1"), "--with names"), (("--with",), "--with names"),
                       (("--and",), "unknown option --and")):  # fmt: skip
        done = prepare(setup, "0.3.1.1", more=more)
        assert done.returncode != 0 and said in done.stderr, done.stderr


def test_the_two_lines_numbers_dont_line_up(setup: dict[str, Path]) -> None:
    """16 Dec, the owner: "the test users can be on 0.8.12.1 and the public can be on 0.8.2.0": test users' version of
    a fix can have a lower number than everyone's (nothing says one line's number from the other's); and a line
    prepares only its own numbers."""
    repo = setup["repo"]
    git(repo, "branch", "-M", "main")
    git(repo, "checkout", "-qb", "next")
    done = prepare(setup, "0.8.12.1", more=("--with", "0.9.2.0"))
    assert done.returncode == 0, done.stderr
    done = prepare(setup, "0.8.13.0")
    said = "0.8.13.0 is everyone's (it ends in .0): test users' versions end in .1"
    assert done.returncode != 0 and said in done.stderr


# The train under everyone's own number (24 Nov, #22, your answers: "Ask, then Release", the number typed each time):
# test users' version, merged into main from the commit it was built from, prepared as everyone's next number with the
# notes for everyone approved in the hub.
EVERYONE = {"summary": "Breaks, for everyone.", "new": ["Breaks"], "changed": [], "fixed": []}


def two_lines(setup: dict[str, Path], approved: bool = True, clash: bool = False) -> str:
    """main at 0.2.0.0; test users' line at 0.3.0.1 with a feature, recorded in the hub as out with them."""
    repo = setup["repo"]
    git(repo, "branch", "-M", "main")
    git(repo, "checkout", "-qb", "next")
    (repo / "breaks.txt").write_text("a feature only test users have\n")
    git(repo, "add", "breaks.txt")
    git(repo, "commit", "-qm", "Breaks")
    subprocess.run(["python3", "scripts/set_version.py", "0.3.0.1"], cwd=repo, check=True, capture_output=True)
    git(repo, "commit", "-qam", "Friday 0.3.0.1, prepared for release")
    tested = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "main")
    subprocess.run(["python3", "scripts/set_version.py", "0.2.0.0"], cwd=repo, check=True, capture_output=True)
    git(repo, "commit", "-qam", "Friday 0.2.0.0, prepared for release")  # the version files differ both ways
    if clash:
        (repo / "breaks.txt").write_text("something else on main\n")
        git(repo, "add", "breaks.txt")
        git(repo, "commit", "-qm", "A clash")
    record = setup["laptop"] / "friday-releases" / "testing.json"
    record.parent.mkdir(parents=True)
    out = {"version": "0.3.0.1", "state": "out", "commit": tested}
    out |= {"everyone_notes": EVERYONE, "everyone_approved": approved}
    record.write_text(json.dumps({"versions": [out]}))
    return tested


def train(setup: dict[str, Path], version: str, tested: str, *more: str) -> subprocess.CompletedProcess:
    env = {"PATH": f"{setup['bin']}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(setup["laptop"]),
           "FRIDAY_PREPARE_APP": str(setup["app"]), "FRIDAY_RELEASE_HOST": "laptop"}  # fmt: skip
    script = str(setup["repo"] / "scripts" / "prepare-release.sh")
    return subprocess.run([script, version, "--train", tested, *more], env=env, capture_output=True, text=True,
                          timeout=300)  # fmt: skip


def test_the_train_prepares_test_users_version_under_everyones_number(setup: dict[str, Path]) -> None:
    tested = two_lines(setup)
    done = train(setup, "0.2.1.0", "0.3.0.1")
    assert done.returncode == 0, done.stderr
    repo = setup["repo"]
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.1.0"
    waiting = json.loads((folder / "candidate.json").read_text())
    assert waiting["version"] == "0.2.1.0" and waiting["train"] == "0.3.0.1" and waiting["notes"] == EVERYONE
    assert (folder / "Friday-0.2.1.dmg").exists()
    assert waiting["commit"] == git(repo, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert git(repo, "log", "-1", "--format=%s") == "Friday 0.2.1.0, prepared for release"
    assert git(repo, "log", "-1", "--format=%s", "HEAD~1") == "Test users' 0.3.0.1 for everyone, as 0.2.1.0 (the train)"
    assert git(repo, "merge-base", "--is-ancestor", tested, "HEAD") == ""  # their commit is in main
    assert (repo / "breaks.txt").exists() and (repo / "VERSION").read_text().strip() == "0.2.1.0"
    assert all("0.2.1.0" in (repo / f).read_text() for f in ("pyproject.toml", "uv.lock"))
    assert json.loads((repo / "web" / "package.json").read_text())["version"] == "0.2.1"
    assert not git(repo, "status", "--porcelain")


@pytest.mark.parametrize(("case", "said"), [
    ("unapproved", "approve 0.3.0.1's notes for everyone in the hub first"),
    ("not main", "the train is prepared on main"),
    ("clash", "doesn't merge into main cleanly (breaks.txt)"),
    ("unknown", "test users never had 0.3.9.1"),
    ("test users' number", "0.3.0.1 is test users' (it ends in .1): main prepares everyone's, ending in .0"),
    ("everyone's number", "--train names test users' version, like 0.9.0.1"),
])  # fmt: skip
def test_the_train_refuses_what_it_cant_do(setup: dict[str, Path], case: str, said: str) -> None:
    two_lines(setup, approved=case != "unapproved", clash=case == "clash")
    if case == "not main":
        git(setup["repo"], "checkout", "-q", "next")
    version, tested = {"unknown": ("0.2.1.0", "0.3.9.1"), "test users' number": ("0.3.0.1", "0.3.0.1"),
                       "everyone's number": ("0.2.1.0", "0.2.0.0")}.get(case, ("0.2.1.0", "0.3.0.1"))  # fmt: skip
    before = git(setup["repo"], "rev-parse", "HEAD")
    done = train(setup, version, tested)
    assert done.returncode != 0 and said in done.stderr, done.stderr
    assert git(setup["repo"], "rev-parse", "HEAD") == before and not git(setup["repo"], "status", "--porcelain")
    assert not (setup["laptop"] / "friday-releases" / "candidates").exists()


# Friday for Linux (H251–H254): built and tried on debian beside the Mac app, uploaded beside the disk image


def on_test_users_line(setup: dict[str, Path]) -> None:
    """Friday for Linux is test users' (H252): its versions are prepared on their line, ending in .1 (16 Dec)."""
    git(setup["repo"], "branch", "-M", "main")
    git(setup["repo"], "checkout", "-qb", "next")


def test_friday_for_linux_is_built_on_debian_and_waits_beside_the_disk_image(setup: dict[str, Path]) -> None:
    on_test_users_line(setup)
    done = prepare(setup, "0.2.0.1")
    assert done.returncode == 0, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.1"
    linux = (folder / "Friday-0.2.0-test-linux-x86_64.tar.gz").read_bytes()  # named as the hub names it (16 Dec)
    assert linux == (setup["repo"] / "Linux" / "build" / "Friday-0.2.0.1-linux-x86_64.tar.gz").read_bytes()
    waiting = json.loads((folder / "candidate.json").read_text())
    assert waiting["linux"] == {"sha256": hashlib.sha256(linux).hexdigest(), "bytes": len(linux)}
    ran = (setup["tmp"] / "debian.txt").read_text()
    assert ran.count("remote-run ") == 1
    for step in ("tests/linux/all.sh", "-o Linux/build"):  # what all.sh does: tests/test_linux_release.py
        assert step in ran, step


def test_everyones_version_brings_linux_with_its_packages_and_no_google_sign_in(setup: dict[str, Path]) -> None:
    """22 Dec, the user: "we make the linux app, then poublish the new website and everything with both big chagnes for
    all public users": the hub puts these on the site. Google's client stays out, as in the Mac's download (C77)."""
    git(setup["repo"], "branch", "-M", "main")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 0, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.0"
    built = (setup["repo"] / "Linux" / "build" / "Friday-0.2.0.0-linux-x86_64.tar.gz").read_bytes()
    files = {"tar.gz": built, "deb": b"the .deb", "rpm": b"the .rpm"}
    for kind, body in files.items():  # named as the hub names them
        assert (folder / f"Friday-0.2.0-linux-x86_64.{kind}").read_bytes() == body
    said = {kind: {"sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)} for kind, body in files.items()}
    waiting = json.loads((folder / "candidate.json").read_text())
    assert waiting["linux"] == {**said["tar.gz"], "deb": said["deb"], "rpm": said["rpm"]}
    ran = (setup["tmp"] / "debian.txt").read_text()
    assert "FRIDAY_GOOGLE_CLIENT=0" in ran and "tests/linux/all.sh --keep-packages" in ran


def test_test_users_linux_has_no_packages_and_keeps_google_sign_in(setup: dict[str, Path]) -> None:
    on_test_users_line(setup)
    assert prepare(setup, "0.2.0.1").returncode == 0
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.1"
    assert not [p.name for p in folder.iterdir() if p.suffix in (".deb", ".rpm")]
    ran = (setup["tmp"] / "debian.txt").read_text()
    assert "FRIDAY_GOOGLE_CLIENT=0" not in ran and "--keep-packages" not in ran


def test_test_users_line_whose_keys_are_a_link_still_sends_them(setup: dict[str, Path]) -> None:
    """23 Dec, an audit: their checkout keeps the keys as a link to main's. The Mac's build followed it; debian was sent
    the link itself, so every Linux download since 0.9.0.1 said Trello, Microsoft, TickTick and Slack weren't ready."""
    on_test_users_line(setup)
    keys = setup["repo"] / "Mac" / "app_keys.json"
    elsewhere = setup["tmp"] / "main" / "app_keys.json"
    elsewhere.parent.mkdir()
    keys.rename(elsewhere)
    keys.symlink_to(elsewhere)
    done = prepare(setup, "0.2.0.1")
    assert done.returncode == 0, done.stderr
    download = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.1" / "Friday-0.2.0-test-linux-x86_64.tar.gz"
    with tarfile.open(download) as packed:
        inside = packed.extractfile("friday-0.2.0.1/friday/python/share/friday/app_keys.json")
        assert inside is not None and inside.read() == elsewhere.read_bytes()
    assert keys.is_symlink() and not (setup["repo"] / "Linux" / "app_keys.json").exists()  # its copy is gone after
    assert "FRIDAY_RELEASE=1" in (setup["tmp"] / "debian.txt").read_text()  # Linux/bundle.sh stops without them


@pytest.mark.parametrize("version", ["0.2.0.0", "0.2.0.1"])
def test_a_linux_download_without_the_app_keys_is_never_released(setup: dict[str, Path], version: str) -> None:
    (setup["tmp"] / "loses-the-keys").write_text("")
    if version.endswith(".1"):
        on_test_users_line(setup)
    done = prepare(setup, version)
    assert done.returncode == 1 and "has no app keys" in done.stderr
    assert not (setup["laptop"] / "friday-releases" / "candidates" / version / "candidate.json").exists()


def test_everyones_linux_download_with_googles_client_is_never_released(setup: dict[str, Path]) -> None:
    """Google lets in only the test users listed there (C77): anyone else would meet its refusal."""
    (setup["tmp"] / "with-a-client").write_text("")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 1 and "holds Google's client" in done.stderr
    assert not (setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.0" / "candidate.json").exists()


@pytest.mark.parametrize("has", [True, False])
def test_test_users_linux_says_whether_google_can_be_signed_in_to(setup: dict[str, Path], has: bool) -> None:
    """H253 gives it to them; three versions went out without, unsaid (23 Dec, an audit)."""
    if not has:
        git(setup["repo"], "rm", "-q", "Mac/google_client.json")
        git(setup["repo"], "commit", "-qm", "no client")
    on_test_users_line(setup)
    done = prepare(setup, "0.2.0.1")
    assert done.returncode == 0, done.stderr
    assert ("Google sign-in isn't in test users' Linux download" in done.stdout) is not has


def test_the_keys_copy_for_debian_goes_even_when_the_build_fails(setup: dict[str, Path]) -> None:
    (setup["tmp"] / "linux-fails").write_text("")
    assert prepare(setup, "0.2.0.0").returncode == 1
    assert not (setup["repo"] / "Linux" / "app_keys.json").exists()


def test_a_release_that_stops_here_stops_the_build_on_debian_and_waits_for_it_to_clean_up(
    setup: dict[str, Path],
) -> None:
    """23 Dec, the second look: only the shell around remote-run was told to stop. The build went on for half an hour,
    the app keys' copy with it, and brought its files back into Linux/build, over whatever was built there since."""
    (setup["tmp"] / "verdict").write_text("Invalid")  # Apple says no while debian is still building
    (setup["bin"] / "remote-run").write_text(f"""#!/bin/sh
trap 'kill $!; sleep 1; echo "cleaned up" > "{setup["tmp"]}/ended.txt"; exit 130' TERM
sleep 12 & wait
echo "went on" > "{setup["tmp"]}/ended.txt"
""")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 1 and "didn't notarize it" in done.stderr, done.stderr
    assert (setup["tmp"] / "ended.txt").exists() and (setup["tmp"] / "ended.txt").read_text() == "cleaned up\n"
    assert not (setup["repo"] / "Linux" / "app_keys.json").exists()


def test_a_train_takes_only_what_a_train_can(setup: dict[str, Path]) -> None:
    """What came after --train was dropped unread."""
    two_lines(setup)
    done = train(setup, "0.2.1.0", "0.3.0.1", "--with", "0.2.2.0")
    assert done.returncode == 1 and "--with is for test users' versions" in done.stderr
    done = train(setup, "0.2.1.0", "0.3.0.1", "--nolinux")
    assert done.returncode == 1 and "unknown option --nolinux" in done.stderr


def test_a_train_can_leave_linux_out(setup: dict[str, Path]) -> None:
    """23 Dec, an audit: --no-linux after --train was dropped, and Linux built all the same."""
    two_lines(setup)
    done = train(setup, "0.2.1.0", "0.3.0.1", "--no-linux")
    assert done.returncode == 0, done.stderr
    assert not (setup["tmp"] / "debian.txt").exists()


def test_everyones_version_with_a_package_missing_isnt_prepared(setup: dict[str, Path]) -> None:
    (setup["tmp"] / "no-rpm").write_text("")
    git(setup["repo"], "branch", "-M", "main")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 1 and "debian built no Linux/build/friday-0.2.0.0.x86_64.rpm" in done.stderr
    assert not (setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.0" / "candidate.json").exists()


def test_no_linux_leaves_it_out_and_never_asks_debian(setup: dict[str, Path]) -> None:
    on_test_users_line(setup)
    done = prepare(setup, "0.2.0.1", more=("--no-linux",))
    assert done.returncode == 0, done.stderr
    folder = setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.1"
    assert sorted(p.name for p in folder.iterdir()) == ["Friday-0.2.0-test.dmg", "candidate.json"]
    assert "linux" not in json.loads((folder / "candidate.json").read_text())
    assert not (setup["tmp"] / "debian.txt").exists()


@pytest.mark.parametrize("cut", ["tar.gz", "deb", "rpm"])
def test_a_linux_download_cut_short_on_its_way_back_is_never_released(setup: dict[str, Path], cut: str) -> None:
    """22 Dec, the review: remote-run only warns when what it brings back stops halfway, and the hub was told the short
    one's own sum, so every computer would have found it right and then broken."""
    (setup["tmp"] / "cut-short").write_text(cut)
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 1 and "isn't the file debian made" in done.stderr and cut in done.stderr
    assert not (setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.0" / "candidate.json").exists()


def test_a_linux_download_with_no_sum_from_debian_is_never_released(setup: dict[str, Path]) -> None:
    (setup["tmp"] / "no-sums").write_text("")
    done = prepare(setup, "0.2.0.0")
    assert done.returncode == 1 and "isn't the file debian made" in done.stderr


def test_a_linux_build_that_fails_its_systems_stops_the_release_with_nothing_uploaded(setup: dict[str, Path]) -> None:
    (setup["tmp"] / "linux-fails").write_text("")
    on_test_users_line(setup)
    done = prepare(setup, "0.2.0.1")
    assert done.returncode == 1
    assert "Friday for Linux didn't build or didn't pass on fresh systems" in done.stderr
    assert "--no-linux leaves it out" in done.stderr and "libraries missing" in done.stderr
    assert not (setup["laptop"] / "friday-releases" / "candidates" / "0.2.0.1" / "candidate.json").exists()


def test_without_remote_run_it_says_how_to_go_on(setup: dict[str, Path]) -> None:
    (setup["bin"] / "remote-run").unlink()
    on_test_users_line(setup)
    done = prepare(setup, "0.2.0.1")
    assert done.returncode == 1 and "remote-run, which isn't here: --no-linux leaves it out" in done.stderr


def test_what_debian_brings_back_is_kept_out_of_git_in_fridays_repo() -> None:
    """So preparing leaves the repo as clean as the tests above find it."""
    asked = ["git", "-C", str(REPO), "check-ignore", "--no-index", *LINUX_OUTPUTS]
    ignored = subprocess.run(asked, capture_output=True, text=True).stdout.split()
    assert ignored == list(LINUX_OUTPUTS)
