"""Friday for Linux never says "this Mac" (22 Dec, the review: "Your Mac's calendars" couldn't be read, and a phone was
told to check the Mac was awake). What the server says about the computer goes through `linux_app.computer_words`; the
ones that needn't are here, each with why. The page's own words: web/src/linuxWords.test.ts."""

import ast
import re
from pathlib import Path

import pytest

from friday.commands.fetching import whose
from friday.core import in_page, linux_app
from friday.core.items import FieldError
from friday.server import phone
from friday.sync import tailnet
from tests.commands.helpers import new_app

SOURCE = Path(__file__).parents[1] / "src" / "friday"
A_MAC = re.compile(r"\b(?:this|your|the) Mac\b(?! app)|(?-i:\bmacOS\b)|\bSystem Settings\b", re.I)
# file: the words' beginnings, and why Linux never says them
ONLY_A_MACS = {
    "commands/reminders.py": ("", "Apple Reminders and Things, which Linux doesn't offer"),
    "integrations/reminders.py": ("", "the same"),
    "commands/integrations.py": (" connected: Friday's Mac app reads them", "Apple Reminders"),
    "commands/calendars.py": ("on the Mac (as the Mac app last saw them)", "its Linux words are beside it"),
    "commands/registry.py": ("That's done in Friday on your Mac|Your phone undoes only", "the iPhone app, a Mac's"),
    "commands/updates.py": (
        "this Mac account can't replace|macOS | needs a newer macOS| needs macOS | has macOS |. Update macOS in System",
        "the Mac app's updater, and what a Mac's own system is",
    ),
    "commands/fetching.py": ("Your Mac's calendars", "said through `whose`"),
    "commands/unsent.py": ("Open the Friday app. If it's open, let it use Calendars", "its Linux words are beside it"),
    "server/phone.py": ("<!doctype html>", "said through `pairing_page`"),
    "page/absent.py": ("Friday can't do this in a browser. The Mac and Linux", "names both, to someone in a browser"),
    "ingest/local_models.py": ("Runs on this Mac: ", "commands/ai.py says it, through computer_words"),
    "api/verbs.py": ("", "the command line's help, made from what each command says it does"),
}


def says_mac(path: Path) -> list[str]:
    """The strings in a file, not its docstrings, that name a Mac outside `computer_words(...)`."""
    tree = ast.parse(path.read_text())
    docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    above = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}

    def said_for_either(node: ast.AST | None) -> bool:
        while node is not None:
            if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "computer_words":
                return True
            node = above.get(id(node))
        return False

    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
        and A_MAC.search(n.value) and not said_for_either(n)
    ]  # fmt: skip


def test_the_server_names_no_mac_on_linux() -> None:
    unsaid = []
    for path in sorted(SOURCE.rglob("*.py")):
        name = path.relative_to(SOURCE).as_posix()
        starts = ONLY_A_MACS[name][0].split("|") if name in ONLY_A_MACS else []
        unsaid += [f"{name}: {words[:80]}" for words in says_mac(path) if not any(words.startswith(s) for s in starts)]
    assert unsaid == []


def test_none_is_let_by_that_isnt_there_any_more() -> None:
    for name, (starts, _why) in ONLY_A_MACS.items():
        found = says_mac(SOURCE / name)
        assert all(any(words.startswith(s) for words in found) for s in starts.split("|")), name


@pytest.mark.parametrize("host", ["linux", None])
def test_a_phone_and_a_calendar_that_cant_be_read_name_the_right_computer(
    host: str | None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FRIDAY_APP_HOST", host) if host else monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    computer = "computer" if host else "Mac"
    assert whose("mac") == f"Your {computer}'s calendars" and whose("gcal") == "Google Calendar"
    page = phone.pairing_page()
    assert f"Check that your {computer} is awake and on Tailscale" in page and "Pairing with Friday" in page
    phones_own = {"host_header": "100.64.0.2:8765", "client": "100.64.0.7", "tailnet": {"100.64.0.2"}}
    status, words = phone.refusal("/", **phones_own, paired=lambda: False)
    assert status == 401 and f"On your {computer}, open Friday → Settings → Phone" in words
    status, words = phone.refusal("/mcp", **phones_own, paired=lambda: True)
    assert status == 403 and words == f"Assistants connect to Friday on this {computer}, not over the tailnet."
    app = new_app(tmp_path)
    app.do("phone_set", on=True)
    monkeypatch.setattr(tailnet, "name", lambda: None)
    monkeypatch.setattr(tailnet, "address", lambda: None)
    with pytest.raises(FieldError, match=f"This {computer} isn't on Tailscale right now"):
        app.do("phone_pair")


@pytest.mark.parametrize(
    ("host", "said"),
    [
        (None, "Kept on this Mac. The Mac must be awake. Open the Mac app."),
        ("linux", "Kept on this computer. This computer must be awake. Open the Mac app."),
        (in_page.HOST, "Kept on this device. This device must be awake. Open the Mac app."),
    ],
)
def test_each_names_what_it_runs_on(monkeypatch: pytest.MonkeyPatch, host: str | None, said: str) -> None:
    """A page may be a phone's (change 1, 25 Dec): "this device" there, as its own words say (web/src/host.ts)."""
    monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    if host:
        monkeypatch.setenv("FRIDAY_APP_HOST", host)
    assert linux_app.computer_words("Kept on this Mac. The Mac must be awake. Open the Mac app.") == said
