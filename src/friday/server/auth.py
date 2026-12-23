"""Who a request is from (DESIGN §23 seam 4). The personal build has one user and no login; an assistant or script
carries a token (`token_add`) and acts as `mcp:<name>`, within its scope."""

import sqlite3
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from starlette.requests import Request

from friday.commands.registry import PHONE
from friday.commands.tokens import agent

# The CLI says who it is, and the Mac app's link to your iPhone (C145: what the phone may change is
# registry.PHONE_COMMANDS); anything else without a token is you in the web app.
CLIENT_ACTORS = {"cli": "cli", "phone": "phone"}


def user_of(request: Request) -> int:
    return 1


def bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header.lower().startswith("bearer ") else None


def actor_of(request: Request, conn: sqlite3.Connection, now_utc: int, writes: bool = False) -> str:
    token = bearer(request)
    if token is None:
        return CLIENT_ACTORS.get(request.headers.get("x-friday-client", ""), "you")
    found = agent(conn, user_of(request), token, now_utc)
    if found is None:
        raise HTTPException(401, "unknown token")
    name, scope = found
    if writes and scope != "read-write":
        raise HTTPException(403, f"the token {name} can only read")
    return f"mcp:{name}"


def zone_of(request: Request, actor: str) -> str | None:
    """The time zone the times of a change from the phone are in (`X-Friday-Zone`), as the Mac app's link says it; None
    for anyone else's, or a zone there isn't: Friday's own."""
    name = request.headers.get("x-friday-zone")
    if actor != PHONE or not name:
        return None
    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError):  # none of that name, not a name at all, a folder of them ("America")
        return None
    return name
