"""Libraries that aren't in a page: servers, Google's and the AI services' own, what fetches from the internet (a page
may fetch only from its own site). Friday's files name them as they load, so each is stood in for: there to be named,
caught or built on, refused in plain words once something is really asked of it.

Installed by the page before anything of Friday's (web/src/page/), and only for what isn't there: a real one wins.
"""

import sys
from collections.abc import Sequence
from importlib.abc import Loader, MetaPathFinder
from importlib.machinery import ModuleSpec
from types import ModuleType
from typing import Any

from friday.core.items import FieldError

NOT_HERE = frozenset({
    "anthropic", "anyio", "cryptography", "fastapi", "google", "google_auth_httplib2", "google_auth_oauthlib",
    "googleapiclient", "httpx", "icalendar", "mcp", "mcp_types", "ortools", "pypdf", "rich", "scipy",
    "starlette", "tomli_w", "typer", "uvicorn",
})  # fmt: skip
SAID = "Friday can't do this in a browser. The Mac and Linux apps can."


class NotInAPage(FieldError):
    """Said as it is, about no field."""

    def __init__(self) -> None:
        ValueError.__init__(self, SAID)
        self.field = ""


class Standing(type):
    """What a stood-in name is: a class, since Friday's own may be built on it. Called, it refuses."""

    def __call__(cls, *_given: Any, **_named: Any) -> Any:
        raise NotInAPage

    def __getattr__(cls, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        return stand_in(name)

    def __getitem__(cls, _what: Any) -> Any:
        return cls


def stand_in(name: str) -> type:
    """An exception for a name that reads as one, so it can be caught (nothing ever raises it)."""
    if name.endswith(("Error", "Exception")):
        return type(name, (Exception,), {})
    return Standing(name, (), {})


class StandInModule(ModuleType):
    __path__: Sequence[str] = ()  # a package, whose parts are stood in for too

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        made = stand_in(name)
        setattr(self, name, made)  # the same one each time it's named
        return made


class StandIns(MetaPathFinder, Loader):
    def find_spec(self, name: str, path: Any = None, target: Any = None) -> ModuleSpec | None:
        return ModuleSpec(name, self, is_package=True) if name.partition(".")[0] in NOT_HERE else None

    def create_module(self, spec: ModuleSpec) -> ModuleType:
        return StandInModule(spec.name)

    def exec_module(self, module: ModuleType) -> None:
        """Nothing to run."""


def install(even_if_there: bool = False) -> None:
    """Looked for last, so what the page carries is itself. `even_if_there`: first, for tests."""
    sys.meta_path.insert(0 if even_if_there else len(sys.meta_path), StandIns())
