"""Friday's page and the postbox at one address, as they'd be online (friday/devices/online.py): each file as what it
is, kept by a browser for as long as it's right, and nothing let in from anywhere else."""

import gzip
import socket
import subprocess
import sys
import time
from base64 import b64encode
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from friday.devices.online import served
from friday.devices.postbox import NEW_BOXES

LIGHT_OR_DARK = "\n  document.documentElement.dataset.theme = 'dark'\n"
INDEX = f"""<!doctype html><title>Friday</title><script>{LIGHT_OR_DARK}</script>
<script type="module" crossorigin src="./assets/index-Ab12.js"></script>"""
SCRIPT = b"console.log('friday')\n" * 200


@pytest.fixture
def page(tmp_path: Path) -> Path:
    there = tmp_path / "page"
    (there / "assets").mkdir(parents=True)
    (there / "pyodide").mkdir()
    (there / "index.html").write_bytes(INDEX.encode())
    (there / "sw.js").write_bytes(SCRIPT)
    (there / "manifest.webmanifest").write_bytes(b"{}")
    (there / "assets/index-Ab12.js").write_bytes(SCRIPT)
    (there / "pyodide/pyodide.asm.wasm").write_bytes(b"\0asm" + bytes(4000))
    (there / "pyodide/six-1.17.0-py2.py3-none-any.whl").write_bytes(b"PK" + bytes(4000))
    (tmp_path / "secret.txt").write_bytes(b"not the page's")
    return there


@pytest.fixture
def online(page: Path, tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(served(page, tmp_path / "letters"), base_url="https://app.example") as client:
        yield client


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("/", "text/html; charset=utf-8"),
        ("/index.html", "text/html; charset=utf-8"),
        ("/sw.js", "text/javascript; charset=utf-8"),
        ("/assets/index-Ab12.js", "text/javascript; charset=utf-8"),
        ("/manifest.webmanifest", "application/manifest+json"),
        ("/pyodide/pyodide.asm.wasm", "application/wasm"),
        ("/pyodide/six-1.17.0-py2.py3-none-any.whl", "application/octet-stream"),
    ],
)
def test_each_file_is_what_it_is(online: TestClient, page: Path, path: str, kind: str) -> None:
    """A script or a WebAssembly file said to be anything else isn't run."""
    said = online.get(path)
    assert (said.status_code, said.headers["content-type"]) == (200, kind)
    assert said.content == (page / (path[1:] or "index.html")).read_bytes()
    assert said.headers["x-content-type-options"] == "nosniff"


def test_whats_named_by_what_is_in_it_is_kept_and_the_rest_asked_about_again(online: TestClient) -> None:
    assert online.get("/assets/index-Ab12.js").headers["cache-control"] == "public, max-age=31536000, immutable"
    for path in ("/", "/sw.js", "/pyodide/pyodide.asm.wasm"):
        said = online.get(path)
        # 27 Dec, online for the first time: Cloudflare, between here and there, put its own script in the page and told
        # browsers to keep the rest for 4 hours. It may do neither to what's private and not to be changed.
        assert said.headers["cache-control"] == "private, no-cache, no-transform"
        again = online.get(path, headers={"if-none-match": said.headers["etag"]})
        assert (again.status_code, again.content) == (304, b"")
        assert again.headers["etag"] == said.headers["etag"]
        assert online.get(path, headers={"if-none-match": '"another"'}).status_code == 200


def test_a_new_version_is_another_to_a_browser(page: Path, tmp_path: Path) -> None:
    tags = []
    for version in (b"one", b"two"):
        (page / "sw.js").write_bytes(version)
        with TestClient(served(page, tmp_path / "letters")) as client:
            tags.append(client.get("/sw.js").headers["etag"])
    assert tags[0] != tags[1]


def test_its_sent_small_to_one_that_can_read_that(online: TestClient) -> None:
    for path, small in (
        ("/sw.js", True),
        ("/pyodide/pyodide.asm.wasm", True),
        ("/pyodide/six-1.17.0-py2.py3-none-any.whl", False),
    ):
        with online.stream("GET", path, headers={"accept-encoding": "gzip, br"}) as said:
            sent = b"".join(said.iter_raw())
        assert said.headers.get("content-encoding") == ("gzip" if small else None), path
        assert "accept-encoding" in said.headers["vary"].lower()
        if small:
            assert len(sent) < 500 and gzip.decompress(sent)
        with online.stream("GET", path, headers={"accept-encoding": "identity"}) as said:
            assert "content-encoding" not in said.headers


def test_only_whats_its_own_is_run_or_asked(online: TestClient) -> None:
    """Nothing another site has is loaded, nothing is sent to one, and no other site can show Friday inside its own."""
    rules = dict(r.split(" ", 1) for r in online.get("/").headers["content-security-policy"].split("; "))
    assert rules["default-src"] == "'none'"
    mine = b64encode(sha256(LIGHT_OR_DARK.encode()).digest()).decode()
    assert rules["script-src"] == f"'self' 'wasm-unsafe-eval' 'sha256-{mine}'", "its own, and no other"
    assert rules["connect-src"] == "'self'" and rules["frame-ancestors"] == "'none'"
    assert not any("http" in to or "*" in to for to in rules.values())
    assert online.get("/").headers["referrer-policy"] == "no-referrer"


def test_no_search_lists_it_until_its_announced(online: TestClient) -> None:
    """27 Dec: it's online, and nobody is told of it yet."""
    for path in ("/", "/sw.js", "/assets/index-Ab12.js"):
        assert online.get(path).headers["x-robots-tag"] == "noindex"


@pytest.mark.parametrize(
    "path", ["/nothing.js", "/assets/", "/assets", "/../secret.txt", "/%2e%2e/secret.txt",
             "/assets/..%2f..%2fsecret.txt", "/api/q/plan", "/friday.db"])  # fmt: skip
def test_what_it_hasnt_got_isnt_there(online: TestClient, path: str) -> None:
    said = online.get(path)
    assert said.status_code == 404 and b"not the page's" not in said.content
    assert said.headers["content-security-policy"], "said of every answer"


def test_the_page_is_only_read(online: TestClient) -> None:
    assert online.post("/", content=b"x").status_code == 405
    assert online.head("/").status_code == 200


def test_the_postbox_is_beside_it(online: TestClient, tmp_path: Path) -> None:
    assert online.get("/post/letters").status_code in (400, 401), "it asks whose box"
    assert (tmp_path / "letters" / "postbox.db").exists()
    assert "no-store" in online.get("/post/letters").headers["cache-control"]


def test_as_its_run_it_counts_by_who_asked_and_not_by_the_tunnel(page: Path, tmp_path: Path) -> None:
    """All come through a tunnel on the same computer: counted by that, one person's new boxes would be everyone's."""
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    run = [
        sys.executable,
        "-m",
        "friday.devices.online",
        "--page",
        page,
        "--data",
        tmp_path / "letters",
        "--port",
        str(port),
    ]
    running = subprocess.Popen(list(map(str, run)), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
            until = time.monotonic() + 30
            while True:
                try:
                    client.get("/")
                    break
                except httpx.TransportError:
                    assert time.monotonic() < until and running.poll() is None, "it didn't start"
                    time.sleep(0.05)
            sent = 0

            def begins(said_from: str) -> int:
                nonlocal sent
                sent += 1
                headers = {"authorization": f"{sent:064x}", "x-forwarded-for": said_from}
                return client.post("/post/letters", content=b"x", headers=headers).status_code

            assert [begins("198.51.100.7") for _ in range(NEW_BOXES + 1)] == [200] * NEW_BOXES + [429]
            assert begins("198.51.100.8") == 200, "another person's"
            assert begins("192.0.2.1, 198.51.100.7") == 429, "what one says of itself comes before what the tunnel adds"
    finally:
        running.terminate()
        said, _ = running.communicate(timeout=20)
    assert b"198.51" not in said and b"/post/" not in said, "no list of who asked"


def test_a_page_not_built_isnt_served(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="index.html"):
        served(tmp_path, tmp_path / "letters")
