"""Friday for Linux's updater through a real `fridayd serve` (H251–H254; tests/features.toml: updates): started as
Linux/run.sh starts it (FRIDAY_APP_HOST=linux, its folder, version 9.0.0 and a feed), with a stand-in site serving a
feed whose newer version has a Linux download, a real .tar.gz of a stand-in Friday. It looks, downloads, checks and
unpacks it, and `update_install` leaves it waiting for the next start (Linux/start.sh puts it in: test_linux_start.py
and tests/linux/systemd.sh); right away, the server ends with RESTART, for systemd to start it again. Killed, it ends as
killed, which systemd leaves stopped (7 Dec, the user: "it should be able to be killed and started")."""

import hashlib
import io
import json
import os
import signal
import tarfile
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from friday.core import linux_app
from tests.system.test_beat_plan_system import Friday, free_port


def stand_in(version: str) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as packed:
        top = f"friday-{version}"
        files = {f"{top}/VERSION": f"{version}\n".encode(), f"{top}/run.sh": b"#!/bin/sh\n",
                 f"{top}/friday/python/bin/python3.12": b"#!/bin/sh\n"}  # fmt: skip
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), 0o755
            packed.addfile(info, io.BytesIO(body))
    return out.getvalue()


class Site:
    def __init__(self) -> None:
        self.port = free_port()
        self.address = f"http://127.0.0.1:{self.port}"
        self.tar = stand_in("9.0.1")
        self.agents: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:
                pass

            def do_GET(self) -> None:  # noqa: N802
                site.agents.append(self.headers.get("User-Agent", ""))
                if self.path == "/updates.json":
                    linux = {"url": f"{site.address}/test/Friday-9.0.1-linux-x86_64.tar.gz",
                             "sha256": hashlib.sha256(site.tar).hexdigest(), "bytes": len(site.tar)}  # fmt: skip
                    notes = {"summary": "Friday 9.0.1.", "new": ["New."], "changed": [], "fixed": []}
                    feed = {"current": "9.0.1", "versions": [{"version": "9.0.1", "released": "2026-12-07",
                            "url": f"{site.address}/dl/9.0.1.dmg", "sha256": "0" * 64, "bytes": 1, "notes": notes,
                            "linux": linux}]}  # fmt: skip
                    body = json.dumps(feed).encode()
                elif self.path == "/test/Friday-9.0.1-linux-x86_64.tar.gz":
                    body = site.tar
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def site() -> Iterator[Site]:
    serving = Site()
    yield serving
    serving.server.shutdown()


def linux_friday(folder: Path, site: Site) -> tuple[Friday, Path]:
    root = folder / "friday-app"
    (root / "versions" / "9.0.0").mkdir(parents=True)
    (root / "current").symlink_to("versions/9.0.0")
    with pytest.MonkeyPatch.context() as env:
        env.setenv("FRIDAY_APP_HOST", "linux")
        env.setenv("FRIDAY_APP_PATH", str(root))
        env.setenv("FRIDAY_UPDATE_DIR", str(root / "updates"))
        env.setenv("FRIDAY_APP_VERSION", "9.0.0")
        env.setenv("FRIDAY_UPDATE_FEED", f"{site.address}/updates.json")
        return Friday(folder), root


def downloaded(friday: Friday) -> dict:
    friday.c("update_check")
    friday.until(lambda: [v["version"] for v in friday.q("update_status")["versions"]] == ["9.0.1"])
    friday.c("update_start")
    return friday.until(lambda: (s := friday.q("update_status"))["state"] == "ready" and s)


def test_when_friday_next_starts_it_waits_and_the_server_goes_on(tmp_path: Path, site: Site) -> None:
    friday, root = linux_friday(tmp_path, site)
    try:
        assert friday.q("status")["host"] == "linux"
        friday.c("settings_set", key="updates", value=friday.q("settings")["updates"] | {"restart": "quit"})
        ready = downloaded(friday)
        assert ready["staged"] == str(root / "updates" / "9.0.1" / "friday-9.0.1")
        friday.c("update_install")
        assert (root / "pending").read_text().strip() == str((root / "updates" / "9.0.1" / "friday-9.0.1").resolve())
        assert friday.process.poll() is None and friday.q("status")["host"] == "linux"
        assert set(site.agents) == {"Friday/9.0.0 (Linux)"}
    finally:
        friday.stop()


def test_right_away_it_waits_and_the_server_stops_for_systemd_to_start_it_again(tmp_path: Path, site: Site) -> None:
    friday, root = linux_friday(tmp_path, site)
    try:
        downloaded(friday)
        friday.c("update_install")
        assert (root / "pending").is_file()
        # shut down cleanly, then ended with RESTART, the one end the service starts again (Linux/service.sh)
        assert friday.process.wait(timeout=30) == linux_app.RESTART
        assert "Shutting down" in (tmp_path / "server.out").read_text()
    finally:
        if friday.process.poll() is None:
            friday.stop()


@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGINT, signal.SIGKILL])
def test_killed_it_ends_as_killed_never_as_a_restart(tmp_path: Path, site: Site, how: signal.Signals) -> None:
    """kill, Ctrl-C, kill -9: an end the service leaves stopped, whatever waits (tests/linux/systemd.sh)."""
    friday, root = linux_friday(tmp_path, site)
    try:
        friday.c("settings_set", key="updates", value=friday.q("settings")["updates"] | {"restart": "quit"})
        downloaded(friday)
        friday.c("update_install")  # a version waiting changes nothing about a kill
        friday.process.send_signal(how)
        assert friday.process.wait(timeout=30) in (0, -how) and (root / "pending").is_file()
    finally:
        if friday.process.poll() is None:
            friday.stop()


def test_a_mac_server_refuses_to_install_this_way(tmp_path: Path, site: Site) -> None:
    with pytest.MonkeyPatch.context() as env:
        env.delenv("FRIDAY_APP_HOST", raising=False)
        env.setenv("FRIDAY_APP_VERSION", "9.0.0")
        env.setenv("FRIDAY_UPDATE_FEED", f"{site.address}/updates.json")
        env.setenv("FRIDAY_UPDATE_DIR", str(tmp_path / "staging"))
        friday = Friday(tmp_path)
    try:
        answer = friday.http.post("/api/c/update_install", json={})
        assert answer.status_code == 422 and "Mac app puts a new version in itself" in answer.text
        assert friday.q("status")["host"] is None
        assert not os.path.exists(tmp_path / "pending")
    finally:
        friday.stop()
