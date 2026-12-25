"""Mac/sign.sh (C88) with the real codesign, signing ad hoc ("-") a small app built here: a program and a library
compiled into its Resources the way the bundled Python's are, beside files that only look compiled. Every compiled
file comes out signed under the hardened runtime, the program with the planner's entitlements, the app with the
calendars' and reminders'; what isn't compiled is left alone; a certificate that isn't there is said and nothing
passes."""

import datetime
import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("cc"), reason="codesign and cc")


def compile_(source: str, out: Path, *flags: str) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cc", "-x", "c", "-", "-o", str(out), *flags], input=source, text=True, check=True)


@pytest.fixture
def app(tmp_path: Path) -> Path:
    app = tmp_path / "Friday.app"
    contents = app / "Contents"
    compile_("int main(void) { return 0; }", contents / "MacOS" / "Friday")
    (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "Friday",
                                                          "CFBundleIdentifier": "test.friday.sign"}))  # fmt: skip
    python = contents / "Resources" / "friday" / "python"
    compile_("int main(void) { return 0; }", python / "bin" / "python3.12")
    compile_("int answer(void) { return 42; }", python / "lib" / "site-packages" / "m.so", "-shared")
    (python / "lib" / "java.class").write_bytes(b"\xca\xfe\xba\xbe\x00\x00\x00\x41" + bytes(64))  # not universal
    (python / "lib" / "module.py").write_text("x = 1\n")
    (python / "bin" / "python3").symlink_to("python3.12")
    return app


def sign(app: Path, identity: str) -> subprocess.CompletedProcess:
    return subprocess.run([str(REPO / "Mac" / "sign.sh"), str(app), identity], capture_output=True, text=True,
                          timeout=120)  # fmt: skip


# the Mac's calendars (CalendarBridge.swift), reminders (RemindersBridge.swift, C100) and Things by AppleScript
# (ThingsBridge.swift, C108): nothing else
APP_ENTITLEMENTS = {"com.apple.security.personal-information.calendars": True,
                    "com.apple.security.personal-information.reminders": True,
                    "com.apple.security.automation.apple-events": True}  # fmt: skip


def entitlements(path: Path) -> dict:
    said = subprocess.run(["codesign", "-d", "--entitlements", "-", "--xml", str(path)], capture_output=True)
    return plistlib.loads(said.stdout) if said.stdout.strip() else {}


def flags(path: Path) -> str:
    said = subprocess.run(["codesign", "-dv", str(path)], capture_output=True, text=True).stderr
    return next((line for line in said.splitlines() if "flags=" in line), "")


def test_every_compiled_file_is_signed_under_the_hardened_runtime_with_its_entitlements(app: Path) -> None:
    done = sign(app, "-")
    assert done.returncode == 0, done.stderr
    assert "1 libraries, 1 programs" in done.stdout and "replacing existing" not in done.stdout + done.stderr
    python = app / "Contents" / "Resources" / "friday" / "python"
    for path in (app, python / "bin" / "python3.12", python / "lib" / "site-packages" / "m.so"):
        assert "runtime" in flags(path), path
    jit = entitlements(python / "bin" / "python3.12")
    assert jit["com.apple.security.cs.allow-jit"] and jit["com.apple.security.cs.allow-unsigned-executable-memory"]
    # ad hoc has no team, so only a try-out lets the program load its libraries; a Developer ID never needs it
    assert jit["com.apple.security.cs.disable-library-validation"]
    assert entitlements(app) == APP_ENTITLEMENTS
    assert entitlements(python / "lib" / "site-packages" / "m.so") == {}
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def test_the_entitlements_a_download_gets_ask_for_no_more_than_the_planner_calendars_and_reminders_need() -> None:
    python = plistlib.loads((REPO / "Mac" / "entitlements" / "python.plist").read_bytes())
    assert python == {"com.apple.security.cs.allow-jit": True,
                      "com.apple.security.cs.allow-unsigned-executable-memory": True}  # fmt: skip
    app = plistlib.loads((REPO / "Mac" / "entitlements" / "app.plist").read_bytes())
    assert app == APP_ENTITLEMENTS


def test_what_isnt_compiled_is_left_as_it_was(app: Path) -> None:
    lib = app / "Contents" / "Resources" / "friday" / "python" / "lib"
    before = {p: p.read_bytes() for p in (lib / "java.class", lib / "module.py")}
    assert sign(app, "-").returncode == 0
    assert all(p.read_bytes() == b for p, b in before.items())


def test_a_certificate_that_isnt_in_the_keychain_is_said_and_the_app_isnt_passed(app: Path) -> None:
    done = sign(app, "Developer ID Application: Nobody (NOTEAM0000)")
    assert done.returncode != 0 and "Not signed:" in done.stderr
    assert "Developer ID Application: Nobody" in done.stderr  # codesign's own words, not swallowed


def test_something_that_isnt_an_app_is_refused(tmp_path: Path) -> None:
    done = sign(tmp_path, "-")
    assert done.returncode != 0 and "no app at" in done.stderr


# a development profile names this Mac's devices and links to your iCloud's test side (build.sh --install, C145):
# never in a download; a Developer ID profile (the release's, at step 5) lists no devices and may go

DEVELOPMENT = b'0\x80\x06\t*<?xml version="1.0"?><plist><dict><key>ProvisionedDevices</key><array/></dict></plist>'
DEVELOPER_ID = b'0\x80\x06\t*<?xml version="1.0"?><plist><dict><key>ProvisionsAllDevices</key><true/></dict></plist>'


def test_an_app_carrying_a_development_profile_is_never_signed_for_download(app: Path) -> None:
    (app / "Contents" / "embedded.provisionprofile").write_bytes(DEVELOPMENT)
    said = sign(app, "-")
    assert said.returncode == 1
    assert "carries a development profile, for this Mac only" in said.stderr
    assert "Mac/build.sh (no --install)" in said.stderr
    assert entitlements(app / "Contents" / "MacOS" / "Friday") == {}  # refused before anything was signed


def test_a_developer_id_profile_or_none_signs_as_before(app: Path, tmp_path: Path) -> None:
    (app / "Contents" / "embedded.provisionprofile").write_bytes(DEVELOPER_ID)
    assert sign(app, "-").returncode == 0, "a profile listing no devices is the release's own"
    bare = tmp_path / "bare"
    shutil.copytree(app, bare / "Friday.app", symlinks=True)
    (bare / "Friday.app" / "Contents" / "embedded.provisionprofile").unlink()
    assert sign(bare / "Friday.app", "-").returncode == 0


def test_build_sh_gives_your_friday_its_profile_only_when_installing_it() -> None:
    """The release signs a plain build (prepare-release.sh: Mac/build.sh), so only --install (deploy.sh) and --test
    embed a development profile."""
    script = (REPO / "Mac" / "build.sh").read_text()
    assert "elif $INSTALL && [ -f profiles/Friday-development.provisionprofile ]; then" in script
    assert "if $TEST && [ -f profiles/FridayTest.provisionprofile ]; then" in script
    assert script.count("embedded.provisionprofile") == 2
    release = (REPO / "scripts" / "prepare-release.sh").read_text()
    assert "Mac/build.sh --install" not in release and "Mac/build.sh --test" not in release


def test_your_friday_is_replaced_only_by_one_that_starts() -> None:
    """25 Dec: `--install` quit yours and put the new one in its place, whether or not it started."""
    script = (REPO / "Mac" / "build.sh").read_text()
    tried = script.index('./try.sh "$APP" ||')
    assert tried < script.index("\" to quit'") and tried < script.index('rm -r "/Applications/$APP_NAME.app"')
    assert "exit 1" in script[tried : script.index("\n", tried)]


# Your iPhone (C145; 14 Dec, the user: "ok lets do that"): your Friday signed with a Developer ID links through iCloud's
# Production side, its Developer ID profile embedded, once Mac/profile_check.py finds it fits

FRIDAY = "com.rubenhayrapetyan.friday.web"
TEAM = "J9SGR27W4A"
CERT = b"a certificate's DER"
ICLOUD = plistlib.loads((REPO / "Mac" / "entitlements" / "friday-icloud.plist").read_bytes())


def profile(**change: object) -> bytes:
    """A Developer ID profile for your Friday as Apple makes it (its plist inside a signature), with `change`."""
    said = {"ProvisionsAllDevices": True, "TeamIdentifier": [TEAM], "DeveloperCertificates": [CERT],
            "ExpirationDate": datetime.datetime(2044, 12, 5, 20, 54, 24),
            "Entitlements": {"com.apple.application-identifier": f"{TEAM}.{FRIDAY}",
                             "com.apple.developer.team-identifier": TEAM,
                             "com.apple.developer.icloud-container-identifiers": ["iCloud.com.rubenhayrapetyan.friday"],
                             "com.apple.developer.icloud-services": "*",
                             "com.apple.developer.icloud-container-environment": "Production",
                             "com.apple.developer.aps-environment": "production"}}  # fmt: skip
    for key, value in change.items():
        if value is None:
            said.pop(key, None)
        elif key == "Entitlements":
            said["Entitlements"] = {**said["Entitlements"], **value}  # type: ignore[dict-item]
        else:
            said[key] = value
    return b"0\x80\x06\t*\x86H" + plistlib.dumps(said) + b"\x00\x00signature"


def check(tmp_path: Path, made: bytes, cert: str = "") -> subprocess.CompletedProcess:
    (tmp_path / "p.provisionprofile").write_bytes(made)
    script, icloud = REPO / "Mac" / "profile_check.py", REPO / "Mac" / "entitlements" / "friday-icloud.plist"
    return subprocess.run([sys.executable, "-I", str(script), str(tmp_path / "p.provisionprofile"), FRIDAY, str(icloud),
                           cert], capture_output=True, text=True)  # fmt: skip


def test_a_developer_id_profile_for_friday_on_production_fits(tmp_path: Path) -> None:
    fits = check(tmp_path, profile(), hashlib.sha1(CERT).hexdigest().upper())  # noqa: S324
    assert fits.returncode == 0 and fits.stdout == ""


@pytest.mark.parametrize(("made", "said"), [
    (profile(ProvisionsAllDevices=None, ProvisionedDevices=["00008150-ABC"]), "it's a development profile"),
    (profile(Entitlements={"com.apple.application-identifier": f"{TEAM}.com.rubenhayrapetyan.friday.test"}),
     f"not {TEAM}.{FRIDAY}"),
    (profile(Entitlements={"com.apple.developer.icloud-container-environment": "Development"}), "isn't Production"),
    (profile(ExpirationDate=datetime.datetime(2026, 1, 1)), "it ran out"),
    (profile(Entitlements={"com.apple.developer.aps-environment": "development"}),
     "doesn't allow com.apple.developer.aps"),
    (profile(Entitlements={"com.apple.developer.icloud-container-identifiers": ["iCloud.other"]}),
     "doesn't allow com.apple.developer.icloud-container-identifiers"),
    (b"not a profile", "isn't a provisioning profile"),
])  # fmt: skip
def test_a_profile_that_wont_do_for_a_download_says_why(tmp_path: Path, made: bytes, said: str) -> None:
    refused = check(tmp_path, made)
    assert refused.returncode == 1 and said in refused.stdout, refused.stdout


def test_a_profile_made_with_another_certificate_wont_do(tmp_path: Path) -> None:
    """A renewed Developer ID certificate signs, but the profile names the old one: every download would be stopped."""
    refused = check(tmp_path, profile(), hashlib.sha1(b"another").hexdigest())  # noqa: S324
    assert refused.returncode == 1 and "wasn't made with the certificate that signs" in refused.stdout


def test_your_fridays_icloud_is_productions_with_the_profiles_own_app_and_team() -> None:
    build = (REPO / "Mac" / "build.sh").read_text()
    assert f'BUNDLE_ID="{FRIDAY}"' in build
    assert ICLOUD["com.apple.application-identifier"] == f"{TEAM}.{FRIDAY}"
    assert ICLOUD["com.apple.developer.icloud-container-environment"] == "Production"
    assert ICLOUD["com.apple.developer.aps-environment"] == "production"
    # your Friday as deploy.sh installs it, on the same Production side as a release and the TestFlight phone (14 Dec);
    # only push differs: the development profile's is development
    installed = plistlib.loads((REPO / "Mac" / "entitlements" / "friday-icloud-dev.plist").read_bytes())
    differs = {k for k in ICLOUD.keys() | installed.keys() if ICLOUD.get(k) != installed.get(k)}
    assert differs == {"com.apple.developer.aps-environment"}
    assert installed["com.apple.developer.icloud-container-environment"] == "Production"


@pytest.mark.skipif(not (REPO / "Mac" / "profiles" / "Friday.provisionprofile").exists(), reason="Mac/provision.sh's")
def test_the_profile_mac_provision_made_fits(tmp_path: Path) -> None:
    fits = check(tmp_path, (REPO / "Mac" / "profiles" / "Friday.provisionprofile").read_bytes())
    assert fits.returncode == 0, fits.stdout


@pytest.fixture
def friday(app: Path) -> Path:
    """The small app as your Friday."""
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "Friday",
                                                                  "CFBundleIdentifier": FRIDAY}))  # fmt: skip
    return app


NOBODY = "Developer ID Application: Nobody (NOTEAM0000)"


def sign_with(app: Path, identity: str, made: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(REPO / "Mac" / "sign.sh"), str(app), identity], capture_output=True, text=True,
                          timeout=120, env={**os.environ, "FRIDAY_PROFILE": str(made)})  # fmt: skip


def test_your_friday_with_a_developer_id_gets_its_profile_before_signing(friday: Path, tmp_path: Path) -> None:
    (tmp_path / "good.provisionprofile").write_bytes(profile())
    done = sign_with(friday, NOBODY, tmp_path / "good.provisionprofile")
    # the profile fits and is in the app; signing then stops on the certificate that isn't in the keychain
    assert "won't do" not in done.stderr and "Not signed:" in done.stderr and NOBODY in done.stderr
    assert (friday / "Contents" / "embedded.provisionprofile").read_bytes() == profile()


def test_a_profile_that_wont_do_stops_your_friday_before_anything_is_signed(friday: Path, tmp_path: Path) -> None:
    (tmp_path / "dev.provisionprofile").write_bytes(profile(Entitlements={
        "com.apple.developer.icloud-container-environment": "Development"}))  # fmt: skip
    done = sign_with(friday, NOBODY, tmp_path / "dev.provisionprofile")
    assert done.returncode == 1 and "won't do for a download: its iCloud isn't Production" in done.stderr
    assert not (friday / "Contents" / "embedded.provisionprofile").exists()
    gone = sign_with(friday, NOBODY, tmp_path / "missing.provisionprofile")
    assert gone.returncode == 1 and "no Developer ID profile at" in gone.stderr and "Mac/provision.sh" in gone.stderr


def test_ad_hoc_or_another_app_gets_no_icloud(friday: Path, app: Path, tmp_path: Path) -> None:
    """Ad hoc has no team (macOS would stop an app asking for iCloud), and only your Friday links in Production."""
    assert sign_with(friday, "-", tmp_path / "missing.provisionprofile").returncode == 0
    assert entitlements(friday) == APP_ENTITLEMENTS and not (friday / "Contents" / "embedded.provisionprofile").exists()
    other_app = {"CFBundleExecutable": "Friday", "CFBundleIdentifier": "test.friday.sign"}
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(other_app))
    other = sign_with(app, NOBODY, tmp_path / "missing.provisionprofile")
    assert "no Developer ID profile" not in other.stderr and "Not signed:" in other.stderr
