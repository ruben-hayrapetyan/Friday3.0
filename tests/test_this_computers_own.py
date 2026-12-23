"""What's on this computer is asked directly, never through a network's proxy (23 Dec, an audit): a school or an office
that sets `http_proxy` had Claude's connection to Friday, the `friday` command and an AI model on this computer sent to
its proxy, which can't reach them. Another computer is still asked the way the network says. Real servers, one playing
the proxy."""

import asyncio
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import pytest

import friday.commands.all  # noqa: F401 (the registry, whole)
from friday.api.nearby import on_this_computer
from friday.api.verbs import VERBS
from friday.cli import main as cli
from friday.ingest import llm, local_models
from friday.server import mcp
from friday.sync import google_auth

ANSWERS = {
    "/api/q/status": {"ready": True},
    "/api/q/settings": {"clock": "24h"},
    "/api/tags": {"models": [{"name": "qwen3:8b", "size": 5}]},
    "/v1/models": {"data": [{"id": "qwen3:8b"}]},
    "/v1/chat/completions": {"choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}], "usage": {}},
    "/": {},
}


class Serving:
    def __init__(self) -> None:
        self.asked: list[str] = []
        serving = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self) -> None:
                self.rfile.read(int(self.headers.get("content-length") or 0))
                serving.asked.append(self.path)
                path = self.path.removeprefix("http://plans.example").split("?")[0]
                body = json.dumps(ANSWERS[path]).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = answer

            def log_message(self, *_: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.port = self.http.server_address[1]


@pytest.fixture
def friday_here() -> Iterator[Serving]:
    one = Serving()
    yield one
    one.http.shutdown()


@pytest.fixture
def proxy(monkeypatch: pytest.MonkeyPatch) -> Iterator[Serving]:
    """The network's proxy, said as a school's or an office's is, its exceptions a range httpx doesn't read."""
    one = Serving()
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{one.port}")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.setenv(name, "127.0.0.0/8")
    yield one
    one.http.shutdown()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_nothing_here_is_asked_through_the_proxy(
    friday_here: Serving, proxy: Serving, monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    address = f"http://{host}:{friday_here.port}"
    monkeypatch.setenv("FRIDAY_SERVER", address)
    monkeypatch.setenv("OLLAMA_HOST", address)

    assert cli.call(VERBS["status"], {}) == {"ready": True}
    assert cli.clock_setting() == "24h"
    assert asyncio.run(mcp.forward(address, "token", lambda spec: True)("status", {}, None)) == {"ready": True}
    assert local_models.Ollama().models() == {"qwen3:8b": 5}
    other = SimpleNamespace(provider="compatible", base_url=f"{address}/v1", model="qwen3:8b")
    assert llm.models_of(other) == ["qwen3:8b"]
    said = llm.OpenAIClient(f"{address}/v1", None, "compatible").create(
        model="qwen3:8b", system="", messages=[{"role": "user", "content": "hi"}]
    )
    assert "hello" in str(vars(said) if hasattr(said, "__dict__") else said)
    google_auth.stop(f"https://accounts.google.com/o?redirect_uri=http://{host}:{friday_here.port}/&state=s")

    assert proxy.asked == []
    asked = [path.split("?")[0] for path in friday_here.asked]
    assert set(asked) == set(ANSWERS), "each of them really asked"


def test_a_friday_on_another_computer_is_asked_as_the_network_says(
    proxy: Serving, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRIDAY_SERVER", "http://plans.example")
    assert cli.call(VERBS["status"], {}) == {"ready": True} and cli.clock_setting() == "24h"
    assert asyncio.run(mcp.forward("http://plans.example", "t", lambda spec: True)("status", {}, None))["ready"]
    monkeypatch.setenv("OLLAMA_HOST", "http://plans.example")
    assert local_models.Ollama().models() == {"qwen3:8b": 5}
    assert len(proxy.asked) == 4


@pytest.mark.parametrize(
    ("address", "here"),
    [
        ("http://127.0.0.1:8765", True),
        ("http://127.0.0.53/", True),
        ("http://localhost:11434/v1", True),
        ("http://friday.localhost:1", True),
        ("http://[::1]:8765", True),
        ("http://0.0.0.0:11434", True),  # how OLLAMA_HOST is often set: every address of this computer
        ("https://api.openai.com/v1", False),
        ("http://192.168.1.5:11434", False),
        ("http://127.0.0.1.example.com", False),
        ("http://localhost.example.com", False),
        ("not an address", False),
        ("", False),
    ],
)
def test_which_addresses_are_this_computers(address: str, here: bool) -> None:
    assert on_this_computer(address) is here
