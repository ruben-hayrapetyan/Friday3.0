"""Your devices in step, in a page (change 1): the steps of server/post.py, handed one at a time to the page's worker,
which fetches, seals and opens as the browser can (web/src/page/post.ts)."""

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from friday.server.app import failed, refused
from friday.server.post import Post, Steps


class Going:
    """Steps under way: `next` is given the answer to what was asked last."""

    def __init__(self, steps: Steps[Any], wrong: Callable[[Exception], Any] | None = None) -> None:
        self.steps, self.wrong = steps, wrong

    def next(self, reply: Any = None) -> tuple[Any, ...]:
        """What's asked for next, by its kind; or "done", and what came of it."""
        try:
            asked = self.steps.send(plain(reply))
        except StopIteration as done:
            return "done", done.value
        except Exception as error:
            if self.wrong is None:
                raise
            return "done", self.wrong(error)
        return type(asked).__name__.lower(), *asked


def plain(reply: Any) -> Any:
    """What JavaScript hands over, as Python has it."""
    if isinstance(reply, list | tuple):
        return tuple(plain(r) for r in reply)
    if reply is None or isinstance(reply, int):
        return reply
    return reply.to_bytes() if hasattr(reply, "to_bytes") else bytes(reply)


class Devices:
    """What the page's worker asks of it: `send` and `hear`, over and over, and what you ask for in Settings."""

    def __init__(self, post: Post, services: Any) -> None:
        self.post, self.services = post, services

    def joined(self) -> bool:
        with self.post.connection() as conn:
            return self.post.link.keys(conn) is not None

    def send(self) -> Going:
        return Going(self.post.send())

    def hear(self) -> Going:
        return Going(self.post.hear())

    def asked(self, method: str, url: str, body: str | None) -> Going:
        """Ends with the status and the JSON."""

        def wrong(error: Exception) -> tuple[int, str]:
            status, said = refused(error) or failed(self.services, method, urlsplit(url).path, 1, error)
            return status, json.dumps(said)

        return Going(self.answer(url, json.loads(body or "{}")), wrong)

    def answer(self, url: str, given: dict[str, Any]) -> Steps[tuple[int, str]]:
        name = urlsplit(url).path.removeprefix("/api/devices").strip("/")
        if name:
            said = yield from getattr(self.post, DOES[name])(**given)
        else:
            said = self.post.devices()
        return 200, json.dumps(said)


DOES = {"invite": "invite", "look": "look", "join": "join"}
