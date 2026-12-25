"""Friday's own code, packed for a page (web/src/page/worker.ts unpacks it): all of src/friday but what only a computer
runs, and segno, which draws the codes to scan and is no more than Python itself. The same files give the same bytes.

    uv run python web/scripts/pack-friday.py OUT.zip
"""

import sys
from importlib.util import find_spec
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

SOURCE = Path(__file__).parents[2] / "src"
NOT_IN_A_PAGE = {"friday/cli", "friday/sim"}


def pack(out: Path) -> None:
    segno = find_spec("segno")
    assert segno and segno.origin, "segno isn't installed: uv run"
    with ZipFile(out, "w", ZIP_DEFLATED) as packed:
        for folder in (SOURCE / "friday", Path(segno.origin).parent):
            for file in sorted(folder.glob("**/*")):
                name = file.relative_to(folder.parent).as_posix()
                if file.suffix in (".py", ".sql", ".md") and not any(name.startswith(f"{n}/") for n in NOT_IN_A_PAGE):
                    packed.writestr(ZipInfo(name), file.read_bytes(), ZIP_DEFLATED)


if __name__ == "__main__":
    pack(Path(sys.argv[1]))
