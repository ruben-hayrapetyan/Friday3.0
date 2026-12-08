"""Friday for Linux the way a test user gets it, end to end (H251–H254), on debian with podman: the hub's
own site (Friday-admin's friday_hub, copied beside this for the run) with a test user and test users' version out
with its Linux download; their link accepted and a pass made as their page does; the install line run in a fresh
Ubuntu 24.04 with systemd, as that person; Friday joining as the test user with the pass; the hub sending test users
a newer version, which Friday finds with its key, downloads from the hub and puts in; then, killed, Friday stays
stopped until it's started (7 Dec). Throughout, nothing public names or serves Linux. The same download under test
numbers stands in for the two versions; given a second, the first is the one installed and the second the one it
updates to (a test user's 0.7.9, then 0.7.10: how a newer version's way of running reaches an install from before).

    uv run --project tests/linux/hub-copy/hub python tests/linux/end_to_end.py \
        Linux/build/Friday-X-linux-x86_64.tar.gz [NEWER-linux-x86_64.tar.gz]

Says OK or FAIL for each step; exits 1 at the first FAIL. The container and its image are removed afterwards."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import uvicorn
from friday_hub import releases, store
from friday_hub.site import create_site

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
NAME = f"friday-e2e-{os.getpid()}"
IMAGE = f"localhost/friday-e2e:{os.getpid()}"
TESTER = ["podman", "exec", "--user", "tester", "-e", "HOME=/home/tester", "-e", "XDG_RUNTIME_DIR=/run/user/1001",
          "-e", "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus", NAME]  # fmt: skip
CONTAINERFILE = """FROM docker.io/library/ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd systemd-sysv \\
      dbus dbus-user-session libpam-systemd xdg-utils ca-certificates wget && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1001 -s /bin/bash tester && mkdir -p /var/lib/systemd/linger && touch /var/lib/systemd/linger/tester
CMD ["/sbin/init"]
"""


def ok(said: str) -> None:
    print(f"OK {said}", flush=True)


def fail(said: str) -> None:
    print(f"FAIL {said}", flush=True)
    journal = subprocess.run([*TESTER, "journalctl", "--user", "-u", "friday", "--no-pager", "-n", "60"],
                             capture_output=True, text=True)  # fmt: skip
    print("== Friday's journal\n" + journal.stdout[-6000:], flush=True)
    raise SystemExit(1)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def renumbered(download: Path, version: str, feed: str, into: Path) -> Path:
    """The download under a test number, looking for updates at the test's hub."""
    work = Path(tempfile.mkdtemp(prefix="renumber-"))
    try:
        with tarfile.open(download, "r:gz") as packed:
            top = packed.getnames()[0].split("/")[0]
            packed.extractall(work, filter="tar")
        moved = work / f"friday-{version}"
        (work / top).rename(moved)
        (moved / "VERSION").write_text(f"{version}\n")
        said = {"FRIDAY_APP_VERSION": version, "FRIDAY_UPDATE_FEED": feed}
        env = [line.split("=", 1) for line in (moved / "app.env").read_text().splitlines()]
        (moved / "app.env").write_text("".join(f"{k}={said.get(k, v)}\n" for k, v in env))
        out = into / releases.linux_name(version)
        subprocess.run(["tar", "-I", "gzip -1", "-cf", out, "-C", work, moved.name], check=True)
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def prepared(places: releases.Places, version: str, linux: Path) -> None:
    """A version as prepare-release.sh leaves it, its notes approved: a stand-in disk image and the Linux download."""
    folder = places.candidates / version
    folder.mkdir(parents=True)
    image = f"disk image {version}".encode()
    (folder / releases.dmg_name(version)).write_bytes(image)
    shutil.move(linux, folder / releases.linux_name(version))
    body = (folder / releases.linux_name(version)).read_bytes()
    notes = {"summary": f"Friday {version}.", "new": [f"Friday {version} for test users."], "changed": [], "fixed": []}
    meta = {"version": version, "prepared": "2026-12-06T10:00:00", "sha256": hashlib.sha256(image).hexdigest(),
            "bytes": len(image), "commit": "", "notes": notes, "approved": True,
            "linux": {"sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}}  # fmt: skip
    (folder / "candidate.json").write_text(json.dumps(meta))


def http(url: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, bytes]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={**({"Content-Type": "application/json"} if data else {}),
                                                              **(headers or {})})  # fmt: skip
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as refused:
        return refused.code, refused.read()


def friday(port: int, path: str, body: dict | None = None) -> dict:
    """Friday's answer inside the container (the host's loopback: it shares the host's network)."""
    code, raw = http(f"http://127.0.0.1:{port}{path}", body if body is not None else None)
    try:
        answer = json.loads(raw)
    except ValueError:
        answer = None
    if code != 200 or not isinstance(answer, dict):
        fail(f"{path} answered {code}: {raw[:400]!r}")
    return answer.get("result", answer) if path.startswith("/api/c/") else answer


def until(seconds: float, check, said: str):  # noqa: ANN001, ANN201
    end = time.time() + seconds
    while time.time() < end:
        try:
            got = check()
            if got:
                return got
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    fail(said)


def public_says_nothing(site: str, versions: list[str]) -> None:
    feed = http(f"{site}/updates.json")[1].decode().lower()
    if "linux" in feed:
        fail("the public update feed names Linux")
    for version in versions:
        for path in (f"/test/{releases.linux_name(version)}", f"/downloads/{releases.linux_name(version)}",
                     f"/get/{releases.linux_name(version)}"):  # fmt: skip
            if http(site + path)[0] != 404:
                fail(f"{path} answers without a key")


def main() -> None:
    download = Path(sys.argv[1]).resolve()
    newer = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else download
    scratch = Path(tempfile.mkdtemp(prefix="friday-e2e-"))
    site_port, friday_port = free_port(), free_port()
    site = f"http://127.0.0.1:{site_port}"
    try:
        # the hub's site, as on the laptop: the public pages, test users' version 9.0.0 out with its Linux download
        root = scratch / "friday-site"
        skip = shutil.ignore_patterns("downloads", ".venv", "__pycache__", "*.dmg")
        for part in ("pages", "release", "releases", "site"):
            shutil.copytree(REPO / part, root / part, ignore=skip)
        for name in ("build_pages.py", "TERMS.md"):
            shutil.copy2(REPO / name, root / name)
        (root / "site" / "downloads").mkdir()
        places = releases.Places(site_root=root, releases=scratch / "friday-releases", address=site)
        feed = f"{site}/updates.json"
        prepared(places, "9.0.0", renumbered(download, "9.0.0", feed, scratch))
        releases.to_test_users(places, "9.0.0", "2026-12-06")
        data = scratch / "site.db"
        code = store.add_test_user(data, "Ana")
        link = store.make_invite(data, code)
        server = uvicorn.Server(uvicorn.Config(create_site(root / "site", data, releases_at=places), host="127.0.0.1",
                                               port=site_port, log_level="warning"))  # fmt: skip
        threading.Thread(target=server.run, daemon=True).start()
        until(30, lambda: http(f"{site}/join")[0] == 200, "the hub's site didn't start")
        ok(f"the hub's site on {site_port}, 9.0.0 with test users")
        public_says_nothing(site, ["9.0.0"])
        ok("nothing public names or serves Linux")

        # their page: Accept, then a pass for this computer
        accepted = json.loads(http(f"{site}/test/accept", {"invite": link})[1])
        if accepted.get("state") != "yours" or accepted["downloads"]["linux"] != "9.0.0":
            fail(f"accepting said {accepted}")
        password = json.loads(http(f"{site}/test/pass", {"invite": link})[1])["pass"]
        ok("their link accepted; a pass made, as their page does")

        # a fresh Ubuntu with systemd, sharing the host's network (the site is on its loopback)
        built = subprocess.run(["podman", "build", "-q", "-t", IMAGE, "-f", "-", str(HERE)], input=CONTAINERFILE,
                               text=True, capture_output=True)  # fmt: skip
        if built.returncode:
            fail(f"the image: {built.stderr[-500:]}")
        subprocess.run(["podman", "run", "-d", "--name", NAME, "--systemd=always", "--network=host", IMAGE],
                       check=True, capture_output=True)  # fmt: skip
        until(60, lambda: subprocess.run(["podman", "exec", NAME, "test", "-S", "/run/user/1001/bus"]).returncode == 0,
              "the person's systemd didn't start")  # fmt: skip
        line = f'wget -qO- --header "X-Friday-Pass: {password}" {site}/test/linux.sh | bash'
        ran = subprocess.run([*TESTER, "bash", "-c", f"export FRIDAY_PORT={friday_port}; {line}"], capture_output=True,
                             text=True, timeout=900)  # fmt: skip
        print(ran.stdout[-1500:], ran.stderr[-1500:], sep="\n")
        if ran.returncode or "Joined: this computer gets test users' versions." not in ran.stdout:
            fail("the install line")
        ok("the install line installed Friday 9.0.0, started it and joined")

        status = friday(friday_port, "/api/q/update_status")
        if status["have"] != "9.0.0" or (status.get("test_user") or {}).get("name") != "Ana":
            fail(f"Friday says {status}")
        devices = store.devices(data, code)
        if len(devices) != 1 or "Ubuntu" not in devices[0]["system"]:
            fail(f"the hub lists {devices}")
        ok(f"Friday is Ana's, a test user; the hub lists {devices[0]['name']} ({devices[0]['system']})")
        again, said = http(f"{site}/test/linux.sh", headers={"X-Friday-Pass": password})
        # used, the line says so where it's run, and holds nothing to install (the hub's site, 7 Dec)
        if again != 200 or b"Nothing was installed" not in said or b"setup.sh" in said or password.encode() in said:
            fail(f"the pass works again after joining ({again}: {said[:200]!r})")
        ok("the pass is used up")

        # test users get 9.0.1: Friday finds it with its key, downloads it from the hub and puts it in
        prepared(places, "9.0.1", renumbered(newer, "9.0.1", feed, scratch))
        releases.to_test_users(places, "9.0.1", "2026-12-07")
        public_says_nothing(site, ["9.0.0", "9.0.1"])
        friday(friday_port, "/api/c/update_check", {})
        until(60, lambda: [v["version"] for v in friday(friday_port, "/api/q/update_status")["versions"]] == ["9.0.1"],
              "9.0.1 wasn't offered")  # fmt: skip
        friday(friday_port, "/api/c/update_start", {})
        until(300, lambda: friday(friday_port, "/api/q/update_status")["state"] == "ready", "9.0.1 didn't download")
        friday(friday_port, "/api/c/update_install", {})
        until(240, lambda: friday(friday_port, "/api/q/update_status").get("have") == "9.0.1",
              "Friday didn't come back as 9.0.1")  # fmt: skip
        if (friday(friday_port, "/api/q/update_status").get("test_user") or {}).get("name") != "Ana":
            fail("Friday isn't Ana's after updating")
        ok("test users' 9.0.1 found with the key, downloaded from the hub and put in; still Ana's")

        # killed, it stays stopped; started, it runs (7 Dec, the user: "every time a user tries to kill the process it
        # regenerates ... it should be able to be killed and started"), with the service as the version now running
        # left it
        def says(prop: str) -> str:
            shown = [*TESTER, "systemctl", "--user", "show", "friday.service", "-p", prop, "--value"]
            return subprocess.run(shown, capture_output=True, text=True).stdout.strip()

        def answering() -> bool:
            try:
                return http(f"http://127.0.0.1:{friday_port}/api/q/status")[0] == 200
            except OSError:
                return False

        until(60, lambda: says("Restart") == "on-failure", f"the service starts Friday again on: {says('Restart')}")
        subprocess.run([*TESTER, "kill", says("MainPID")], check=True)
        time.sleep(8)  # past the service's RestartSec: back by now if it would come back
        if answering() or says("ActiveState") == "active":
            fail(f"killed, Friday came back ({says('ActiveState')})")
        subprocess.run([*TESTER, "systemctl", "--user", "start", "friday.service"], check=True)
        until(240, lambda: friday(friday_port, "/api/q/update_status").get("have") == "9.0.1", "it didn't start again")
        if (friday(friday_port, "/api/q/update_status").get("test_user") or {}).get("name") != "Ana":
            fail("Friday isn't Ana's after being killed and started")
        ok("killed, it stays stopped; started, it runs as 9.0.1, still Ana's")
        public_says_nothing(site, ["9.0.0", "9.0.1"])
        ok("still nothing public names or serves Linux")
        server.should_exit = True
    finally:
        subprocess.run(["podman", "rm", "-f", NAME], capture_output=True)
        subprocess.run(["podman", "rmi", "-f", IMAGE], capture_output=True)
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    main()
