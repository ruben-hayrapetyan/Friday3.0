"""The iPhone app's tests read a real snapshot (iPhone/Tests/snapshot.json, made by tests/phone/fixture.py): it must
have the shape the server makes now, every key where the server puts one, or the phone's tests pass on a shape the
Mac no longer sends."""

import json
from pathlib import Path

from tests.phone.fixture import FIXTURE, make


def paths(value: object, at: str = "") -> set[str]:
    """Every key path: lists by their items' keys together."""
    if isinstance(value, dict):
        return {f"{at}.{k}" for k in value} | {p for k, v in value.items() for p in paths(v, f"{at}.{k}")}
    if isinstance(value, list):
        return {p for v in value for p in paths(v, f"{at}[]")}
    return set()


def test_the_phones_fixture_has_the_servers_shape(tmp_path: Path) -> None:
    made, kept = make(tmp_path), json.loads(FIXTURE.read_text())
    missing, extra = paths(made) - paths(kept), paths(kept) - paths(made)
    remake = "PYTHONPATH=src:. uv run python -m tests.phone.fixture"
    assert not missing and not extra, f"remake it: {remake} ({missing=}, {extra=})"


def test_it_has_what_the_phones_tests_need() -> None:
    kept = json.loads(FIXTURE.read_text())
    assert kept["timer"]["title"] == "History essay" and kept["badge"] == len(kept["decisions"]) >= 1
    assert {"Chem lab", "Late show"} <= {f["title"] for f in kept["plan"]["fixed"]}
    assert any(d["kind"] == "late" for d in kept["decisions"]) and kept["clock"] == "12h"
