"""Which addresses are this computer's own (23 Dec, an audit). They're asked directly, never through a network's proxy:
`http_proxy`, as a school or an office sets it, sent the `friday` command, Claude's connection to Friday and an AI model
on this computer to a proxy that can't reach them. httpx takes it as `trust_env=not on_this_computer(address)`."""

import ipaddress
from urllib.parse import urlsplit


def on_this_computer(address: str) -> bool:
    try:
        host = urlsplit(address).hostname or ""
    except ValueError:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        at = ipaddress.ip_address(host)
    except ValueError:
        return False  # a name: another computer's, as far as anyone can tell
    return at.is_loopback or at.is_unspecified
