"""Every test runs away from your own files and keys: `friday.toml` points into a temporary folder, no AI service's
key is visible, no AI command (`claude`, `codex`, `agy`, `gemini`) is found, Ollama is looked for where nothing
answers, a mail server where none does, and Google's sign-in page never opens, so nothing reads your config, calls an
AI, downloads a model or reaches Google."""

import os
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

# Every plan in the tests is made with 3 search chains, as on the smallest Mac a download runs on (an M1's four
# performance cores, less one), whatever machine runs them: plans depend on the chain count, which follows the cores
# (C90: on GitHub's 2-CPU machines 1 chain missed Priya's lunch). Servers the system tests start inherit it.
os.environ["FRIDAY_CHAINS"] = "3"
# A mailbox a test writes down is read by the servers too, within the minute: never at a real mail server (23 Dec: with
# "Read my Gmail" no longer holding the others back, a made-up iCloud address was tried at Apple's).
os.environ["FRIDAY_IMAP"] = "127.0.0.1"
# The search for a week with too much in it stops after a set amount of work, not after some seconds, as in the screen
# tests (13 Nov): on a busy computer it found less in its seconds, so a test failed now and then with nothing wrong
# (23 Dec). A test about the seconds themselves takes this away.
os.environ["FRIDAY_FIXED_EFFORT"] = "1"


def no_google_page(*args: Any, **kwargs: Any) -> Any:
    raise RuntimeError("tests don't open Google's sign-in page; fake google_auth.login instead")


@pytest.fixture(autouse=True)
def no_personal_config(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path_factory.mktemp("config")
    monkeypatch.setenv("FRIDAY_CONFIG", str(folder / "friday.toml"))
    monkeypatch.setenv("FRIDAY_UPDATE_DIR", str(folder / "updates"))  # never an update waiting on this computer
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FRIDAY_AI_KEY", "GEMINI_API_KEY", "XAI_API_KEY", "META_API_KEY",
                "FRIDAY_CLAUDE", "FRIDAY_CODEX", "FRIDAY_GEMINI"):  # fmt: skip
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:9")  # a closed port: a real Ollama here is never reached
    # No AI command is found: not claude, codex, agy or gemini (tests that want one hand in a fake).
    for found in ("cli_path", "codex_path", "gemini_path"):
        monkeypatch.setattr(f"friday.ingest.llm.{found}", lambda: None)
    monkeypatch.setattr("google_auth_oauthlib.flow.InstalledAppFlow.run_local_server", no_google_page)
    # the Mac app's own Google client, where a test puts one (an installed fridayd's would otherwise count)
    monkeypatch.setattr("friday.sync.google_auth.SHIPPED_CLIENT", folder / "shipped" / "google_client.json")
    return folder


def made_as_text(sql: str) -> str:
    """The migration, each list or object a subquery makes (`(SELECT json_group_array(…)`) handed on as plain text."""
    out, at = "", 0
    for made in re.finditer(r"\(\s*SELECT\s+(?=json_group_(?:array|object)\()", sql, re.I):
        depth, end, quoted = 0, made.end(), False
        while True:
            quoted ^= sql[end] == "'"
            depth += 0 if quoted else {"(": 1, ")": -1}.get(sql[end], 0)
            end += 1
            if not depth and sql[end - 1] == ")" and not quoted:
                break
        out += sql[at : made.end()] + "plain("
        out, at = out + sql[made.end() : end] + ")", end
    return out + sql[at:]


@pytest.fixture(params=["this SQLite", "a newer one"])
def each_sqlite(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory, monkeypatch: Any) -> None:
    """Migrations here, and as SQLite 3.54 runs them (25 Dec, GitHub's checks): there a list made in a subquery is
    text, no longer known to be a list, once it's out of it. `plain` does that to it here."""
    if request.param == "this SQLite":
        return
    from friday.core import db

    folder = tmp_path_factory.mktemp("newer") / "migrations"
    shutil.copytree(db.MIGRATIONS, folder)
    for path in folder.glob("*.sql"):
        path.write_text(made_as_text(path.read_text()))
    opened = sqlite3.connect

    def connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        conn = opened(*args, **kwargs)
        conn.create_function("plain", 1, lambda made: made)
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)
    monkeypatch.setattr(db, "MIGRATIONS", folder)
