"""Where Friday's page is online, for your other devices to open, and beside it the postbox they pass letters through
(devices/postbox.py). It's nowhere yet: until it's somewhere, a computer's own Friday offers no devices and asks nothing
of anything."""

import os
from urllib.parse import urlsplit

PAGE_AT = "FRIDAY_PAGE_AT"  # a test's, or one tried here


def page_at() -> str | None:
    return os.environ.get(PAGE_AT) or None


def origin(address: str) -> str:
    parts = urlsplit(address)
    return f"{parts.scheme}://{parts.netloc}"
