"""Whose a connection to Friday is on a Mac with several accounts (24 Dec, the user's answer: with two people logged in
at once, Fast User Switching, the second one's browser opened the first one's Friday, and could change it, as on Linux
until 23 Dec; server/phone.py). A Mac lists every connection on it to anyone who asks, with the account each end is
from: `net.inet.tcp.pcblist64`, in the shape its public headers give it (netinet/tcp_var.h, xtcpcb64: the same in the
SDKs of macOS 15 to 27).

It must never lock you out of your own Friday, so a request is only refused when the list is read as expected, has this
server's own end of the connection as its own, and says plainly that the other end is another person's."""

import ctypes
import ipaddress
import struct
import sys
from typing import NamedTuple

LIST = b"net.inet.tcp.pcblist64"
HEAD, ROW, SOCKET = 24, 472, 108  # the sizes of the list's first and last entries, a connection, and its socket in it
PORTS, ADDRESS, INNER, OWNER = 20, 116, 148, 252  # where in a connection: the other port and its own, its own address,
# its socket's size, and the account that opened it
# Accounts given to people, from 501, with room for a school's or a company's own numbers. Below are the Mac's services
# (root 0, a web server 70), and at the very top `nobody`: what you may have put before your Friday, let in as before.
PEOPLE = range(500, 2**31)


class Row(NamedTuple):
    here: int  # its own port
    there: int  # the other end's
    address: bytes  # its own, 16 bytes; an IPv4 one is the last four
    uid: int


def listed() -> bytes | None:
    """The Mac's list as it gives it; None on another system, or when it won't say."""
    if sys.platform != "darwin":
        return None
    ask = ctypes.CDLL(None).sysctlbyname
    ask.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
    size = ctypes.c_size_t(0)
    for _ in range(3):  # it grew between the two asks: once more
        if ask(LIST, None, ctypes.byref(size), None, 0) != 0:
            return None
        size.value += 64 * ROW
        data = ctypes.create_string_buffer(size.value)
        if ask(LIST, data, ctypes.byref(size), None, 0) == 0:
            return data.raw[: size.value]
    return None


def read(data: bytes) -> list[Row]:
    """Every connection of a list; none when it isn't in the shape known here (another macOS's, or cut short)."""
    if len(data) < 2 * HEAD or (len(data) - 2 * HEAD) % ROW:
        return []
    out = []
    for at in range(HEAD, len(data) - HEAD, ROW):
        if (length(data, at), length(data, at + INNER)) != (ROW, SOCKET):
            return []
        there, here = struct.unpack_from("!HH", data, at + PORTS)
        out.append(Row(here, there, data[at + ADDRESS : at + ADDRESS + 16], length(data, at + OWNER)))
    return out


def length(data: bytes, at: int) -> int:
    return struct.unpack_from("<I", data, at)[0]


def another_accounts(client: tuple[str, int], port: int, mine: int) -> bool:
    """Whether the connection from `client` on this Mac to `port` was made by another person's account than `mine`, the
    server's. One the list no longer has is over: whoever asked hears nothing either way, but a change in it would still
    be made, so it's refused too. A server the Mac runs itself (`mine` isn't a person's) is open to all, as before."""
    try:
        address = ipaddress.ip_address(client[0]).packed
    except ValueError:  # a test's own client
        return False
    rows = read(listed() or b"") if mine in PEOPLE else []
    if not rows:
        return False
    whose = {(r.here, r.there): r.uid for r in rows if r.address.endswith(address)}
    ours, theirs = whose.get((port, client[1])), whose.get((client[1], port))
    if ours is None:
        return True
    return ours == mine and theirs is not None and theirs != mine and theirs in PEOPLE
