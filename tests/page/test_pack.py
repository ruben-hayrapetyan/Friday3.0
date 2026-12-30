"""What a page is given of Friday's code (web/scripts/pack-friday.py): enough to begin, plan nothing yet, and answer;
none of what only a computer runs. Black box: the packed files alone, with only a page's libraries."""

import subprocess
import sys
import zipfile
from pathlib import Path

from tests.page.test_absent import AS_IN_A_PAGE

ROOT = Path(__file__).resolve().parents[2]


def pack(out: Path) -> Path:
    subprocess.run([sys.executable, "-I", ROOT / "web" / "scripts" / "pack-friday.py", out], check=True)
    return out


def test_it_begins_and_answers_from_the_packed_files_alone(tmp_path: Path) -> None:
    with zipfile.ZipFile(pack(tmp_path / "friday.zip")) as packed:
        names = packed.namelist()
        packed.extractall(tmp_path / "friday-only")
    assert not [n for n in names if n.startswith(("friday/sim/", "friday/cli/")) or "__pycache__" in n]
    code = f"""import sys; sys.path.insert(0, {str(tmp_path / "friday-only")!r})
{AS_IN_A_PAGE}
from friday.page.start import start
page = start({str(tmp_path / "friday.db")!r}, lambda *told: None)
page.minute()
status, said = page.answer("POST", "/api/c/add", '{{"text": "essay due fri 5pm ~2h"}}', {{}})
import friday; print(friday.__file__, status, "essay" in said, page.answer("GET", "/api/q/terms", None, {{}})[0])
"""
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 0, ran.stderr[-3000:]
    assert ran.stdout.split()[-4:] == [str(tmp_path / "friday-only/friday/__init__.py"), "200", "True", "200"]


def test_the_same_files_make_the_same_pack(tmp_path: Path) -> None:
    """So a browser that has it keeps it."""
    assert pack(tmp_path / "a.zip").read_bytes() == pack(tmp_path / "b.zip").read_bytes()
