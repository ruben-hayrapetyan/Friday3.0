"""web/get-pyodide.sh, the one download Friday in a page needs (25 Dec, the user: "yes but give me the command"): every
part is held against the sum the release's own list gives it, and nothing is left where Friday looks unless all of it
is right.
Black box: the script itself, from a made-up release on this disk."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "web" / "get-pyodide.sh"
CORE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip"]
PACKAGES = ["numpy", "pydantic", "pydantic-core", "annotated-types", "typing-extensions", "typing-inspection",
            "python-dateutil", "tzdata", "six", "scipy"]  # fmt: skip


def release(at: Path, wrong: str = "", missing: str = "") -> Path:
    at.mkdir()
    packages = {}
    for name in PACKAGES:
        file = f"{name}-1.whl"
        (at / file).write_bytes(name.encode())
        said = hashlib.sha256(b"another" if name == wrong else name.encode()).hexdigest()
        packages[name] = {"file_name": file, "sha256": said}
    (at / "pyodide-lock.json").write_text(json.dumps({"packages": packages}))
    for file in CORE:
        (at / file).write_text(file)
    if missing:
        (at / missing).unlink()
    return at


def get(base: Path, out: Path) -> subprocess.CompletedProcess[str]:
    env = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "PYODIDE_BASE": base.as_uri(), "PYODIDE_OUT": str(out)}
    return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)


def test_it_brings_every_part_and_says_where(tmp_path: Path) -> None:
    out = tmp_path / "pyodide"
    ran = get(release(tmp_path / "release"), out)
    assert ran.returncode == 0, ran.stderr
    assert sorted(p.name for p in out.iterdir()) == sorted(
        [*CORE, "pyodide-lock.json", *(f"{n}-1.whl" for n in PACKAGES)]
    )
    assert str(out) in ran.stdout
    assert get(tmp_path / "release", out).returncode == 0  # run again: the same


@pytest.mark.parametrize(
    "fault", [{"wrong": "numpy"}, {"wrong": "six"}, {"missing": "pyodide.asm.wasm"}, {"missing": "tzdata-1.whl"}]
)
def test_a_part_that_isnt_right_leaves_nothing(tmp_path: Path, fault: dict[str, str]) -> None:
    out = tmp_path / "pyodide"
    ran = get(release(tmp_path / "release", **fault), out)
    assert ran.returncode != 0 and not out.exists()
    assert "Nothing was kept" in ran.stderr
