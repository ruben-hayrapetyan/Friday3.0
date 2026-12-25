"""Mac/needs_macos.py: the app is built for the macOS it says it runs on (25 Dec, the user: "there shouldn't be a
version that doesn't start on a mac"). Made files with the few bytes that matter, so it runs anywhere; on a Mac, files
its own compiler made too."""

import plistlib
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
ARM, INTEL = 0x0100000C, 0x01000007


def compiled(cpu: int, macos: tuple[int, int], command: int = 0x32) -> bytes:
    """A compiled file that says its processor and its oldest macOS, after a command that isn't about that."""
    version = macos[0] << 16 | macos[1] << 8
    other = struct.pack("<2I", 0x1B, 24) + bytes(16)
    says = (
        struct.pack("<6I", 0x32, 24, 1, version, 0, 0) if command == 0x32 else struct.pack("<4I", 0x24, 16, version, 0)
    )
    return struct.pack("<4s7I", b"\xcf\xfa\xed\xfe", cpu, 0, 2, 2, 0, 0, 0) + other + says


def universal(*parts: tuple[int, bytes]) -> bytes:
    head, body, at = struct.pack(">4sI", b"\xca\xfe\xba\xbe", len(parts)), b"", 4096
    for cpu, code in parts:
        head += struct.pack(">5I", cpu, 0, at + len(body), len(code), 12)
        body += code.ljust(4096, b"\0")
    return head.ljust(4096, b"\0") + body


@pytest.fixture
def app(tmp_path: Path) -> Path:
    app = tmp_path / "Friday.app"
    python = app / "Contents" / "Resources" / "friday" / "python"
    for folder in (app / "Contents" / "MacOS", python / "bin", python / "lib"):
        folder.mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"LSMinimumSystemVersion": "14.0"}))
    (app / "Contents" / "MacOS" / "Friday").write_bytes(compiled(ARM, (14, 0)))
    (python / "bin" / "python3.12").write_bytes(compiled(ARM, (11, 0)))
    (python / "lib" / "java.class").write_bytes(b"\xca\xfe\xba\xbe\x00\x00\x00\x41" + bytes(64))
    (python / "lib" / "module.py").write_text("x = 1\n")
    (python / "lib" / "empty.so").write_bytes(b"")
    return app


def asked(app: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(REPO / "Mac" / "needs_macos.py"), str(app)], capture_output=True,
                          text=True)  # fmt: skip


def library(app: Path, code: bytes) -> None:
    (app / "Contents/Resources/friday/python/lib/fast.so").write_bytes(code)


def test_an_app_built_for_its_macos_says_which(app: Path) -> None:
    said = asked(app)
    assert (said.returncode, said.stdout.strip(), said.stderr) == (0, "14.0", "")


@pytest.mark.parametrize("macos", [(14, 1), (15, 0), (26, 0)])
@pytest.mark.parametrize("command", [0x32, 0x24])
def test_a_library_for_a_later_macos_stops_it(app: Path, macos: tuple[int, int], command: int) -> None:
    library(app, compiled(ARM, macos, command))
    said = asked(app)
    assert said.returncode == 1
    assert f"lib/fast.so needs macOS {macos[0]}.{macos[1]}" in said.stderr
    assert "python3.12" not in said.stderr, "only what's wrong"


def test_in_a_file_for_two_processors_its_apple_silicon_part_counts(app: Path) -> None:
    library(app, universal((INTEL, compiled(INTEL, (26, 0))), (ARM, compiled(ARM, (14, 0)))))
    assert asked(app).returncode == 0
    library(app, universal((INTEL, compiled(INTEL, (11, 0))), (ARM, compiled(ARM, (26, 0)))))
    assert "fast.so needs macOS 26.0" in asked(app).stderr


def test_a_library_for_intel_alone_stops_it(app: Path) -> None:
    library(app, compiled(INTEL, (11, 0)))
    assert "fast.so has no code for Apple silicon" in asked(app).stderr


def test_the_build_asks_before_it_signs() -> None:
    build = (REPO / "Mac" / "build.sh").read_text()
    at = {part: build.index(part) for part in ('./bundle.sh "$APP"', 'needs_macos.py "$APP"', "codesign --force")}
    assert sorted(at, key=at.__getitem__) == list(at), "with everything in it, and before the hour of notarizing"


def test_the_widgets_run_where_the_app_does() -> None:
    """Built by Xcode with a minimum of their own (Mac/Glances)."""
    app = re.search(r"<key>LSMinimumSystemVersion</key>\s*<string>([\d.]+)<", (REPO / "Mac" / "build.sh").read_text())
    widgets = re.search(r"macOS:\s*\"?([\d.]+)", (REPO / "Mac" / "Glances" / "project.yml").read_text())
    target = re.search(r"-apple-macos([\d.]+)", (REPO / "Mac" / "build.sh").read_text())
    assert app and widgets and target
    assert app[1] == widgets[1] == target[1]


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("cc"), reason="this Mac's own compiler")
def test_what_this_macs_compiler_makes_is_read_right(app: Path) -> None:
    made = app / "Contents/Resources/friday/python/lib/fast.so"
    for minimum, code in (("14.0", 0), ("15.2", 1)):
        both = ("-arch", "arm64", "-arch", "x86_64", f"-mmacosx-version-min={minimum}")
        subprocess.run(["cc", "-x", "c", "-", "-shared", *both, "-o", str(made)],
                       input="int answer(void) { return 42; }", text=True, check=True)  # fmt: skip
        said = asked(app)
        assert said.returncode == code, said.stderr
    assert "fast.so needs macOS 15.2" in said.stderr
