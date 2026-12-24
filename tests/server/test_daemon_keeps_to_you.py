"""What `fridayd` leaves on the computer is yours alone (23 Dec, the audit): its data folder can be read by no other
account there, and the words you type in the add box and the search box aren't written to the system's journal."""

import stat
from pathlib import Path
from typing import Any

import pytest

from friday.server import main as fridayd


def mode(folder: Path) -> int:
    return stat.S_IMODE(folder.stat().st_mode)


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    served: list[Path] = []
    monkeypatch.setattr(fridayd, "serve_forever", lambda db_path, *args: served.append(db_path))
    return served


def test_fridays_own_folder_is_closed_to_other_accounts_one_made_before_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, served: list[Path]
) -> None:
    new, old = tmp_path / "share" / "friday", tmp_path / "old"
    old.mkdir(mode=0o755)
    (old / "friday.db").touch(mode=0o644)
    for folder in (new, old):
        monkeypatch.setattr(fridayd, "DATA_DIR", folder)
        fridayd.main(["serve"])
        assert mode(folder) == 0o700
    assert served == [new / "friday.db", old / "friday.db"]


def test_a_folder_you_name_yourself_keeps_who_may_read_it(tmp_path: Path, served: list[Path]) -> None:
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    fridayd.main(["--data-dir", str(shared), "serve"])
    assert mode(shared) == 0o755


def test_a_folder_whose_access_cant_be_changed_is_still_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, served: list[Path]
) -> None:
    monkeypatch.setattr(fridayd, "DATA_DIR", tmp_path / "friday")

    def refused(self: Path, mode: int) -> None:
        raise PermissionError("a disk that keeps no permissions")

    monkeypatch.setattr(Path, "chmod", refused)
    fridayd.main(["serve"])
    assert served == [tmp_path / "friday" / "friday.db"]


def test_requests_arent_written_out_with_what_you_typed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On Linux what the server prints goes to the system's journal: "GET /api/q/parse?text=therapy%20with…" """
    made: list[dict[str, Any]] = []

    class Config:
        def __init__(self, app: Any, **options: Any) -> None:
            made.append(options)

    class Quick:
        reader = None  # what reads the desktop's calendars on Linux: none was started

        def __init__(self, *args: Any) -> None: ...

        def run(self) -> None: ...

    class Listener:
        def __init__(self, *args: Any, **options: Any) -> None: ...

        def start(self) -> None: ...

    monkeypatch.setattr(fridayd.uvicorn, "Config", Config)
    monkeypatch.setattr(fridayd, "Quick", Quick)
    monkeypatch.setattr(fridayd, "TailnetListener", Listener)
    monkeypatch.setattr(fridayd.planner_cache, "seed", lambda: None)
    monkeypatch.setenv("FRIDAY_SERVING_PORT", "1")
    fridayd.serve_forever(tmp_path / "friday.db", "127.0.0.1", 18901)
    assert made[0]["access_log"] is False
