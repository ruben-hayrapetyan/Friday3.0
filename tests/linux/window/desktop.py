#!/usr/bin/env python3
"""A desktop small enough to test on: it takes notifications and top-bar icons over D-Bus as GNOME and KDE do, writes
down what it got (one JSON object a line, in the file named), and does what's asked of it on its standard input:

    menu                 the icon's menu, as its words
    press WORDS          clicks the menu's item of those words; "press 2 WORDS", the second of them
    click                clicks the last notification
    close WINDOW         the X of the window of that number (0x…)
    away                 another app has the keyboard
    dock WINDOW          that window brought forward, as the dock does for an app already open: it isn't started again
    icon                 the icon's pixels: their digest, how many are red and how many solid
    keys NAME...         presses these keys together (X11's names: Control_L Alt_L Super_L f), as a person would
"""

import ctypes
import hashlib
import json
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

WATCHER = """<node><interface name="org.kde.StatusNotifierWatcher">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
<method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
<property name="RegisteredStatusNotifierItems" type="as" access="read"/>
<property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
<property name="ProtocolVersion" type="i" access="read"/>
<signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
<signal name="StatusNotifierHostRegistered"/></interface></node>"""
NOTIFICATIONS = """<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
<arg type="a{sv}" direction="in"/>
<arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<method name="GetCapabilities"><arg type="as" direction="out"/></method>
<method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/>
<arg type="s" direction="out"/><arg type="s" direction="out"/></method>
<signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
<signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal></interface></node>"""

log = open(sys.argv[1], "a", buffering=1)  # noqa: SIM115  (open as long as the desktop is)
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
icons: list[tuple[str, str]] = []
last = 0


def said(**what: object) -> None:
    log.write(json.dumps(what) + "\n")


def called(_conn, sender, _path, _interface, method, args, answer) -> None:
    global last
    # a notification's picture isn't unpacked: byte by byte it took 2.8 s, the window waiting for it
    a = [args.get_child_value(i).unpack() if (method, i) != ("Notify", 6) else None for i in range(args.n_children())]
    if method == "RegisterStatusNotifierItem":
        name, path = (sender, a[0]) if a[0].startswith("/") else (a[0], "/StatusNotifierItem")
        icons.append((name, path))
        said(icon=name)
        answer.return_value(None)
        # its menu as Ubuntu's top bar asks for it, once, as the icon comes: one that comes later is never seen there
        bus.call(name, "/com/canonical/dbusmenu", "com.canonical.dbusmenu", "GetLayout",
                 GLib.Variant("(iias)", (0, -1, ["type"])), None, Gio.DBusCallFlags.NONE, 5000, None,
                 lambda _, got: said(came_with=len(bus.call_finish(got).unpack()[1][2])))  # fmt: skip
    elif method == "Notify":
        last += 1
        picture = args.get_child_value(6).lookup_value("image-data", None)
        wide = picture.get_child_value(0).get_int32() if picture else 0
        said(notification=last, app=a[0], title=a[3], body=a[4], actions=a[5], picture=wide)
        answer.return_value(GLib.Variant("(u)", (last,)))
    elif method == "GetCapabilities":
        answer.return_value(GLib.Variant("(as)", (["body", "actions"],)))
    elif method == "GetServerInformation":
        answer.return_value(GLib.Variant("(ssss)", ("Test desktop", "Friday", "1", "1.2")))
    else:
        answer.return_value(None)


def reads(_conn, _sender, _path, _interface, name):
    return {
        "RegisteredStatusNotifierItems": GLib.Variant("as", [f"{n}{p}" for n, p in icons]),
        "IsStatusNotifierHostRegistered": GLib.Variant("b", True),
        "ProtocolVersion": GLib.Variant("i", 0),
    }[name]


for xml, path, name in (
    (WATCHER, "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher"),
    (NOTIFICATIONS, "/org/freedesktop/Notifications", "org.freedesktop.Notifications"),
):
    if name.endswith("Watcher") and "--no-tray" in sys.argv:
        continue
    bus.register_object(path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], called, reads, None)
    Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)


def call(name, path, interface, method, args=None):
    return bus.call_sync(name, path, interface, method, args, None, Gio.DBusCallFlags.NONE, 5000).unpack()


def prop(what):
    name, path = icons[-1]
    return call(
        name, path, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", what))
    )[0]


def entries():
    name, menu = icons[-1][0], prop("Menu")
    call(name, menu, "com.canonical.dbusmenu", "AboutToShow", GLib.Variant("(i)", (0,)))
    _, (_, _, children) = call(name, menu, "com.canonical.dbusmenu", "GetLayout", GLib.Variant("(iias)", (0, -1, [])))
    return name, menu, [(c[0], c[1].get("label", "—"), c[1].get("enabled", True)) for c in children]


def pixels():
    found = max(prop("IconPixmap"), key=lambda p: p[0])
    data = bytes(found[2])
    red = sum(
        1
        for i in range(0, len(data), 4)
        if data[i] > 100 and data[i + 1] > 120 and data[i + 2] < 110 and data[i + 3] < 110
    )
    solid = sum(1 for i in range(0, len(data), 4) if data[i] > 200)
    return {"size": found[0], "digest": hashlib.sha1(data).hexdigest()[:12], "red": red, "solid": solid}


def press_keys(names):
    """Real key presses, through the X server's own test extension: any app's, not sent to one window."""
    x11, xtst = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XStringToKeysym.restype = ctypes.c_ulong
    display = ctypes.c_void_p(x11.XOpenDisplay(None))
    codes = [x11.XKeysymToKeycode(display, ctypes.c_ulong(x11.XStringToKeysym(n.encode()))) for n in names]
    for code, down in [(c, 1) for c in codes] + [(c, 0) for c in reversed(codes)]:
        xtst.XTestFakeKeyEvent(display, code, down, ctypes.c_ulong(0))
    x11.XSync(display, 0)
    x11.XCloseDisplay(display)


class ClientMessage(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("message", ctypes.c_ulong),
                ("format", ctypes.c_int), ("data", ctypes.c_long * 5), ("rest", ctypes.c_long * 24)]  # fmt: skip


def ask_manager(number, what, *data):
    """Asked of the window manager about a window, as a person's click is: its X, the dock's icon."""
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XInternAtom.restype = x11.XDefaultRootWindow.restype = ctypes.c_ulong
    display = ctypes.c_void_p(x11.XOpenDisplay(None))
    root = ctypes.c_ulong(x11.XDefaultRootWindow(display))
    asks = ClientMessage(type=33, send_event=1, window=number, format=32)
    asks.message = x11.XInternAtom(display, what, 0)
    asks.data[: len(data)] = data
    x11.XSendEvent(display, root, 0, ctypes.c_long((1 << 20) | (1 << 19)), ctypes.byref(asks))
    x11.XSync(display, 0)
    x11.XCloseDisplay(display)


def nobody_has_the_keyboard():
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    display = ctypes.c_void_p(x11.XOpenDisplay(None))
    x11.XSetInputFocus(display, ctypes.c_ulong(0), 0, ctypes.c_ulong(0))
    x11.XSync(display, 0)
    x11.XCloseDisplay(display)


def asked(channel, _condition):
    line = channel.readline().strip()
    if not line:
        loop.quit()
        return False
    what, _, rest = line.partition(" ")
    try:
        if what == "menu":
            said(menu=[label if on or label == "—" else f"{label} (off)" for _, label, on in entries()[2]])
        elif what == "press":
            name, menu, found = entries()
            which, _, words = rest.partition(" ")
            nth, words = (int(which), words) if which.isdigit() else (1, rest)
            number = [i for i, label, _ in found if label.replace("_", "") == words][nth - 1]
            call(
                name,
                menu,
                "com.canonical.dbusmenu",
                "Event",
                GLib.Variant("(isvu)", (number, "clicked", GLib.Variant("i", 0), 0)),
            )
            said(pressed=rest)
        elif what == "click":
            bus.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked",
                            GLib.Variant("(us)", (last, "default")))  # fmt: skip
            said(clicked=last)
        elif what == "keys":
            press_keys(rest.split())
            said(keys=rest)
        elif what == "close":
            ask_manager(int(rest, 16), b"_NET_CLOSE_WINDOW", 0, 2)  # 2: by a person, not the program
            said(closed=rest)
        elif what == "away":
            nobody_has_the_keyboard()
            said(away=True)
        elif what == "dock":
            ask_manager(int(rest, 16), b"_NET_ACTIVE_WINDOW", 2, 0, 0)
            said(forward=rest)
        elif what == "icon":
            said(pixels=pixels())
    except Exception as wrong:  # noqa: BLE001  (said, for the test to fail on)
        said(wrong=f"{what}: {type(wrong).__name__} {wrong}")
    return True


loop = GLib.MainLoop()
GLib.io_add_watch(GLib.IOChannel.unix_new(0), GLib.IO_IN | GLib.IO_HUP, asked)
said(ready=True)
loop.run()
