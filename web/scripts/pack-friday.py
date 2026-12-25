"""Friday's own code, packed for a page (web/src/page/worker.ts unpacks it): all of src/friday but what only a computer
runs. The same files give the same bytes.

    python3 web/scripts/pack-friday.py OUT.zip
"""

import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

SOURCE = Path(__file__).parents[2] / "src"
NOT_IN_A_PAGE = {"friday/cli", "friday/sim"}


def pack(out: Path) -> None:
    with ZipFile(out, "w", ZIP_DEFLATED) as packed:
        for file in sorted(SOURCE.glob("friday/**/*")):
            name = file.relative_to(SOURCE).as_posix()
            if file.suffix in (".py", ".sql", ".md") and not any(name.startswith(f"{n}/") for n in NOT_IN_A_PAGE):
                packed.writestr(ZipInfo(name), file.read_bytes(), ZIP_DEFLATED)


if __name__ == "__main__":
    pack(Path(sys.argv[1]))
