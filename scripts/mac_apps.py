"""The copies of Friday macOS knows about (LaunchServices), and forgetting the ones that aren't yours to use.

2 Dec, the user: "the shortcuts and siri doesn't work at all". macOS knew 55 copies of Friday and Friday Test under the
same bundle ids: every build folder, trial installs, the system tests' downloads in temporary folders (34 of them
deleted since), and it took Friday Test's Siri and Shortcuts actions from a stale copy in another checkout. Forgetting
a copy only takes it out of macOS's list of apps; no file is touched. Used by Mac/build.sh and the tests' conftest.

    python3 scripts/mac_apps.py list
    python3 scripts/mac_apps.py keep-only BUNDLE_ID PATH     every other copy of BUNDLE_ID forgotten
    python3 scripts/mac_apps.py forget-under FOLDER          every Friday copy inside FOLDER forgotten
"""

import contextlib
import subprocess
import sys
from pathlib import Path

LSREGISTER = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
FRIDAY_IDS = ("com.rubenhayrapetyan.friday", "com.rubenhayrapetyan.friday.web", "com.rubenhayrapetyan.friday.test")


def parse(dump: str) -> list[tuple[str, str]]:
    """(bundle id, path) of each app record in `lsregister -dump`, in order. A record's `path:` comes before its
    `identifier:`; a path ends at its record number, " (0x…)"."""
    out, path = [], None
    for line in dump.splitlines():
        if line.startswith("path:"):
            path = line[len("path:") :].strip()
            if path.endswith(")") and " (0x" in path:
                path = path[: path.rindex(" (0x")]
        elif line.startswith("identifier:") and path is not None:
            out.append((line[len("identifier:") :].strip(), path))
            path = None
        elif line.startswith("-----"):
            path = None  # a new record: a path left over belonged to one without an identifier
    return out


def fridays(entries: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(i, p) for i, p in entries if i in FRIDAY_IDS]


def others(entries: list[tuple[str, str]], bundle_id: str, keep: str) -> list[str]:
    """The paths of `bundle_id`'s copies other than `keep`."""
    wanted = str(Path(keep))
    return [p for i, p in entries if i == bundle_id and str(Path(p)) != wanted]


def inside(entries: list[tuple[str, str]], folder: str, ids: tuple[str, ...] = FRIDAY_IDS) -> list[str]:
    """The paths of Friday copies (or of `ids`) in `folder` or below it (resolved, as /var is /private/var)."""
    root = Path(folder).resolve()
    found = []
    for _, p in [(i, p) for i, p in entries if i in ids]:
        here = Path(p)
        with contextlib.suppress(OSError):
            here = here.resolve()
        if here == root or root in here.parents:
            found.append(p)
    return found


def registered() -> list[tuple[str, str]]:
    if not Path(LSREGISTER).exists():
        return []  # not a Mac
    done = subprocess.run([LSREGISTER, "-dump"], capture_output=True, text=True, check=False)
    return parse(done.stdout)


def lsregister(*args: str) -> None:
    subprocess.run([LSREGISTER, *args], capture_output=True, check=False)


def forget(paths: list[str], run=lsregister, known=registered) -> int:  # noqa: ANN001 (stand-ins in tests)
    """Forget these copies, then register again the copies of the same apps still known and still there: macOS drops
    an app's Siri and Shortcuts actions when any copy of it goes (2 Dec: Friday's were gone 28 hours after a test's
    copy went on 30 Nov, and again each time a copy was forgotten here), and takes them up again from one registered."""
    if not paths:
        return 0
    gone = {i for i, p in known() if p in paths}
    for p in paths:
        run("-u", p)
    for i, p in known():
        if i in gone and p not in paths and Path(p).exists():
            run("-f", p)
    return len(paths)


def main(argv: list[str]) -> int:
    # macOS's own python3 (3.9) runs this from Mac/build.sh: no `match`
    if argv == ["list"]:
        for i, p in fridays(registered()):
            print(f"{i}\t{p}")
    elif len(argv) == 3 and argv[0] == "keep-only":
        print(f"forgot {forget(others(registered(), argv[1], argv[2]))} other copies of {argv[1]}")
    elif len(argv) == 2 and argv[0] == "forget-under":
        print(f"forgot {forget(inside(registered(), argv[1]))} copies of Friday under {argv[1]}")
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
