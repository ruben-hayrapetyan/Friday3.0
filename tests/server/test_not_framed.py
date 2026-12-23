"""Friday's pages refuse to be shown inside another site's page (23 Dec, the audit: a page anywhere could load Friday in
an invisible frame over something you'd click, and your click ticked off a to-do or changed a setting)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from friday.server.app import create_app
from tests.commands.helpers import new_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = new_app(tmp_path)
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Friday</title>")
    served = create_app(tmp_path / "friday.db", clock=lambda: app.now_utc, background=False, plugin_dir=tmp_path,
                        web_dist=dist)  # fmt: skip
    with TestClient(served, base_url="http://127.0.0.1") as client:
        yield client


@pytest.mark.parametrize(
    "page", ["/", "/settings", "/pair", "/oauth/callback?state=x&error=access_denied", "/missing.js"]
)
def test_every_page_says_it_may_not_be_framed(client: TestClient, page: str) -> None:
    headers = client.get(page, headers={"sec-fetch-dest": "iframe", "sec-fetch-site": "cross-site"}).headers
    assert headers["x-frame-options"] == "DENY"
    assert headers["content-security-policy"] == "frame-ancestors 'none'"


def test_a_page_that_refuses_you_says_so_too(client: TestClient) -> None:
    refused = client.get("/", headers={"host": "evil.example"})
    assert refused.status_code >= 400 and refused.headers["x-frame-options"] == "DENY"


def test_the_pages_own_caching_and_its_api_stay_as_they_were(client: TestClient) -> None:
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert client.get("/api/q/status").status_code == 200
