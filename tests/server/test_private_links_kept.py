"""A private link stays out of what you paste in a bug report and of the log (23 Dec, the audit: a calendar link's
address is its key, and Diagnose's "Copy for a bug report" and fridayd.log held it whole when it was short; a webhook's
address too, each time it failed)."""

import logging
from pathlib import Path

import httpx
import pytest

from friday.core.plain import without_links
from friday.notify import webhooks
from tests.commands.helpers import App, new_app

FEED = "https://cal.example.com/u/9f8e7d6c5b4a.ics"
HOOK = "https://ntfy.sh/my-secret-topic-81"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_a_bug_report_names_the_link_without_its_address(app: App) -> None:
    app.do("source_add", kind="ics", name="Work", url=FEED)
    app.do("settings_set", key="webhooks", value=[{"url": HOOK, "events": ["item.done"]}])
    said = [h["summary"] for h in app.do("diagnose", hours=24)]
    assert not [s for s in said if "9f8e7d" in s or "my-secret" in s]
    added = next(s for s in said if "source_add" in s)
    assert 'kind="ics" name="Work" url="(link)" trusted=false' in added
    assert any('"url": "(link)", "events": ["item.done"]' in s for s in said)


def test_a_long_link_leaves_nothing_of_its_key_either(app: App) -> None:
    # cut to length after the link is out: cut first, half a key was left, with no "://" to find it by
    app.do(
        "source_add", kind="ics", name="Work", url="https://calendar.google.com/calendar/ical/me/private-" + "a1" * 60
    )
    (added,) = [h["summary"] for h in app.do("diagnose", hours=24) if "source_add" in h["summary"]]
    assert "private-" not in added and added.endswith("trusted=false")


def test_the_log_names_it_without_its_address(app: App, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="friday"):
        app.do("source_add", kind="ics", name="Work", url=FEED)
        app.do("settings_set", key="webhooks", value=[{"url": HOOK}])
    assert "source_add by you" in caplog.text and '"name": "Work"' in caplog.text
    assert "9f8e7d" not in caplog.text and "my-secret" not in caplog.text


def test_a_webhook_that_fails_is_logged_by_its_host(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def post(url: str, **kwargs: object) -> None:
        raise httpx.ConnectError(f"All connection attempts failed for {url}")

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(webhooks.time, "sleep", lambda s: None)
    with caplog.at_level(logging.INFO, logger="friday"):
        assert webhooks.send(HOOK, b"{}", {}) is False
    assert "ntfy.sh failed 3 times" in caplog.text and "my-secret" not in caplog.text


def test_a_link_taken_out_leaves_the_words_around_it() -> None:
    assert without_links('{"url": "webcal://a.example/k", "on": true}') == '{"url": "(link)", "on": true}'
    assert (
        without_links("404 when requesting https://a.example/k?t=1 returned") == "404 when requesting (link) returned"
    )
