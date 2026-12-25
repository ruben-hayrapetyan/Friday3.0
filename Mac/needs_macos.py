"""Whether an app runs on the macOS it says it does (25 Dec, the user: "there shouldn't be a version that doesn't start
on a mac unless the mac itself doesn't have up to date software"). Each program and library in it carries the oldest
macOS it was built for, and uv takes the packages that fit the Mac Friday is built on: one made only for a newer macOS
would come along unseen, and stop Friday on every Mac before that. Mac/build.sh stops at one:

    python3 -I Mac/needs_macos.py APP

Prints each file that needs a later macOS than the app's own minimum (LSMinimumSystemVersion), or has no code for Apple
silicon, and exits 1; the minimum, and 0, when there's none. The files are read, not run."""

import plistlib
import struct
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

THIN, FAT = b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"  # a file for one kind of processor; one for several
ARM64 = 0x0100000C
MINIMUM_VERSION, BUILD_VERSION = 0x24, 0x32  # the load commands that say it: before macOS 10.14, and since
Version = tuple[int, int]


def oldest(file: BinaryIO, start: int) -> Version:
    """The oldest macOS the code at `start` runs on, from its load commands; (0, 0) when it doesn't say."""
    file.seek(start + 16)
    count = struct.unpack("<I", file.read(4))[0]
    at = start + 32
    for _ in range(count):
        file.seek(at)
        command, size = struct.unpack("<2I", file.read(8))
        if command in (MINIMUM_VERSION, BUILD_VERSION):
            if command == BUILD_VERSION:
                file.read(4)  # the platform
            packed = struct.unpack("<I", file.read(4))[0]
            return packed >> 16, packed >> 8 & 255
        at += size
    return 0, 0


def code_in(path: Path) -> dict[int, Version] | None:
    """The processors a compiled file has code for, each with its oldest macOS; None for any other file."""
    with path.open("rb") as file:
        kind = file.read(4)
        if kind == THIN:
            return {struct.unpack("<I", file.read(4))[0]: oldest(file, 0)}
        if kind != FAT:
            return None
        parts = struct.unpack(">I", file.read(4))[0]
        if parts > 20:  # a Java class starts with the same four bytes
            return None
        places = [struct.unpack(">5I", file.read(20)) for _ in range(parts)]
        return {cpu: oldest(file, start) for cpu, _, start, _, _ in places}


def problems(app: Path, minimum: Version) -> Iterator[str]:
    for path in sorted(app.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        code = code_in(path)
        if code is None:
            continue
        name = path.relative_to(app)
        if ARM64 not in code:
            yield f"{name} has no code for Apple silicon"
        elif code[ARM64] > minimum:
            yield f"{name} needs macOS {code[ARM64][0]}.{code[ARM64][1]}"


def minimum_of(app: Path) -> Version:
    said = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())["LSMinimumSystemVersion"]
    major, minor = (said.split(".") + ["0"])[:2]
    return int(major), int(minor)


def main(app: Path) -> int:
    minimum = minimum_of(app)
    found = list(problems(app, minimum))
    if found:
        print(f"Friday says it runs on macOS {minimum[0]}.{minimum[1]}, but:", file=sys.stderr)
        for each in found:
            print(f"  {each}", file=sys.stderr)
        return 1
    print(f"{minimum[0]}.{minimum[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
