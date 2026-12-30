"""Whether this is Friday inside a page: in a browser, with no server and no computer of its own to work with (change 1,
25 Dec)."""

import os

HOST = "page"


def in_page() -> bool:
    return os.environ.get("FRIDAY_APP_HOST") == HOST
