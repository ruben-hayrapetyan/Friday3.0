"""A stand-in for iCloud, for Friday's iPhone link (C145, 9 Dec): one zone of records, as CloudKit's private database
keeps them, on this Mac, so the Mac app's link (Mac/Sources/PhoneLink.swift) and the iPhone app in the simulator can be
tested end to end before the real iCloud exists, and without it in tests.

What it keeps is what CloudKit's zone does, as far as the link uses it: records by name, each a type and its fields;
saving one replaces it; deleting one leaves a mark; and "what changed since this token" gives each changed record as it
is now, the names deleted, and a new token. Nothing is kept on disk.

    uv run python -m tests.phone.standin --port 8790     (for the simulator: http://127.0.0.1:8790)
"""

import argparse
import threading
from dataclasses import dataclass, field
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route


@dataclass
class Zone:
    """Records by name, each with the change that last touched it; deleted names with theirs."""

    records: dict[str, dict[str, Any]] = field(default_factory=dict)
    deleted: dict[str, int] = field(default_factory=dict)
    change: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def save(self, kind: str, name: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Saved whole, as CloudKit saves a record: what it had before is gone. Its change is the zone's next."""
        if not kind or not name:
            raise ValueError("a record needs a type and a name")
        with self.lock:
            self.change += 1
            record = {"type": kind, "name": name, "fields": dict(fields), "change": self.change}
            self.records[name] = record
            self.deleted.pop(name, None)
            return dict(record)

    def delete(self, name: str) -> bool:
        """Gone, with a mark that it went; False when there was nothing by that name."""
        with self.lock:
            if self.records.pop(name, None) is None:
                return False
            self.change += 1
            self.deleted[name] = self.change
            return True

    def changes(self, since: int = 0) -> dict[str, Any]:
        """Every record changed after `since`, as it is now, oldest change first; the names deleted after it; and the
        token to ask with next time."""
        with self.lock:
            changed = sorted((r for r in self.records.values() if r["change"] > since), key=lambda r: r["change"])
            gone = sorted((n for n, c in self.deleted.items() if c > since), key=lambda n: self.deleted[n])
            return {"records": [dict(r) for r in changed], "deleted": gone, "token": self.change}


def app(zone: Zone | None = None) -> Starlette:
    """The zone over HTTP: POST /records {type, name, fields}, DELETE /records/{name}, GET /changes?since=N."""
    kept = zone or Zone()

    async def save(request: Request) -> JSONResponse:
        body = await request.json()
        kind, name = str(body.get("type") or ""), str(body.get("name") or "")
        try:
            return JSONResponse(kept.save(kind, name, body.get("fields") or {}))
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    async def delete(request: Request) -> JSONResponse:
        found = kept.delete(request.path_params["name"])
        return JSONResponse({"deleted": found}, status_code=200 if found else 404)

    async def changes(request: Request) -> JSONResponse:
        try:
            since = int(request.query_params.get("since", "0"))
        except ValueError:
            return JSONResponse({"error": "since is a token: a whole number"}, status_code=400)
        return JSONResponse(kept.changes(since))

    return Starlette(routes=[
        Route("/records", save, methods=["POST"]),
        Route("/records/{name:path}", delete, methods=["DELETE"]),
        Route("/changes", changes, methods=["GET"]),
    ])  # fmt: skip


def main() -> None:
    import uvicorn  # noqa: PLC0415 (only when run)

    parser = argparse.ArgumentParser(description="A stand-in for iCloud, for Friday's iPhone link")
    parser.add_argument("--port", type=int, default=8790)
    uvicorn.run(app(), host="127.0.0.1", port=parser.parse_args().port, log_level="warning")


if __name__ == "__main__":
    main()
