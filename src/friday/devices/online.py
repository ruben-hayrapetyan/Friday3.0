"""Friday's page, and the postbox beside it (devices/postbox.py), at one address: what runs where all your devices can
reach it (25 Dec, change 1). The page is Friday itself (web's build of it, `vite build --mode page`): files, the same
for everyone. What you put into it stays in your browser; all that comes here is sealed letters.

The files are read once, as it starts: a version put in place of them is served whole from the next start on.

    python -m friday.devices.online --page web/dist-page --data DIR --port N
"""

import argparse
import gzip
import mimetypes
import re
import time
from base64 import b64encode
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple

from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from friday.devices import postbox

KINDS = {".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm",
         ".webmanifest": "application/manifest+json", ".whl": "application/octet-stream",
         ".zip": "application/octet-stream"}  # fmt: skip
SMALLER = ("text/", "application/json", "application/wasm", "application/manifest+json", "image/svg+xml")
# Only what's the page's own is run, and it talks to nothing but this address: a script slipped into a to-do's title
# would find nowhere to send your week. WebAssembly is Python and the planner's search; `own` is the script written in
# the page itself (light or dark, before anything's drawn), by its digest.
ALLOWED = "; ".join((
    "default-src 'none'", "script-src 'self' 'wasm-unsafe-eval' {own}", "worker-src 'self' blob:", "connect-src 'self'",
    "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob:", "font-src 'self' data:", "manifest-src 'self'",
    "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'",
))  # fmt: skip
WRITTEN_IN = re.compile(rb"<script>(.*?)</script>", re.DOTALL)
SAID_OF_ALL = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "strict-transport-security": "max-age=31536000",
    "x-robots-tag": "noindex",  # until it's announced (27 Dec)
}


class File(NamedTuple):
    whole: bytes
    small: bytes | None  # gzipped, where that's worth it
    headers: dict[str, str]


def read(file: Path, name: str) -> File:
    whole = file.read_bytes()
    kind = KINDS.get(file.suffix) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    small = gzip.compress(whole, 9, mtime=0) if kind.startswith(SMALLER) and len(whole) > 1000 else None
    # a file in assets/ has a digest of itself in its name: that name is never anything else
    # and the rest is asked about each time, by the browser itself: what's between here and there may neither keep it (it
    # has browsers do so too, for hours) nor put anything in it (27 Dec: Cloudflare did both)
    kept = ("public, max-age=31536000, immutable" if name.startswith("assets/")
            else "private, no-cache, no-transform")  # fmt: skip
    return File(whole, small, {
        "content-type": f"{kind}; charset=utf-8" if kind.startswith("text/") else kind,
        "cache-control": kept, "etag": f'W/"{sha256(whole).hexdigest()[:32]}"', "vary": "Accept-Encoding",
    })  # fmt: skip


class Page:
    def __init__(self, folder: Path) -> None:
        if not (folder / "index.html").exists():
            raise SystemExit(f"{folder} has no index.html: build the page first (vite build --mode page)")
        names = {file.relative_to(folder).as_posix(): file for file in folder.rglob("*") if file.is_file()}
        self.files = {name: read(file, name) for name, file in names.items()}
        own = (sha256(script).digest() for script in WRITTEN_IN.findall(self.files["index.html"].whole))
        self.allowed = ALLOWED.format(own=" ".join(f"'sha256-{b64encode(digest).decode()}'" for digest in own))

    async def get(self, asked: Request) -> Response:
        file = self.files.get(asked.path_params["name"] or "index.html")
        if file is None:
            raise HTTPException(404)
        if asked.headers.get("if-none-match") == file.headers["etag"]:
            return Response(status_code=304, headers={k: v for k, v in file.headers.items() if k != "content-type"})
        if file.small is not None and "gzip" in asked.headers.get("accept-encoding", ""):
            return Response(file.small, headers=file.headers | {"content-encoding": "gzip"})
        return Response(file.whole, headers=file.headers)


class Said:
    """What's said of every answer, a refusal too; a letter is kept by nothing on its way."""

    def __init__(self, app: ASGIApp, allowed: str) -> None:
        self.app, self.said = app, SAID_OF_ALL | {"content-security-policy": allowed}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def sending(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(self.said)
                headers.setdefault("cache-control", "no-store")
            await send(message)

        await self.app(scope, receive, sending)


def served(page: Path, letters: Path, clock: Callable[[], float] = time.time) -> Starlette:
    files = Page(page)
    letters.mkdir(parents=True, exist_ok=True)
    app = postbox.served(letters / "postbox.db", clock)
    app.router.routes.append(Route("/{name:path}", files.get, methods=["GET"]))
    app.add_middleware(Said, allowed=files.allowed)
    return app


def main() -> None:
    import uvicorn

    said = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    said.add_argument("--page", type=Path, required=True, help="the folder the page was built into")
    said.add_argument("--data", type=Path, required=True, help="the folder its letters are kept in")
    said.add_argument("--port", type=int, required=True)
    given = said.parse_args()
    # No list of who asked for what, nor when. Where one asks from is what the tunnel before this says, if it's on this
    # computer: the postbox counts new boxes by it.
    uvicorn.run(served(given.page, given.data), host="127.0.0.1", port=given.port, access_log=False,
                proxy_headers=True, forwarded_allow_ips="127.0.0.1")  # fmt: skip


if __name__ == "__main__":
    main()
