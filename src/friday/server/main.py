"""`fridayd`: `serve` (the default) runs the API, worker and jobs; `init` sets the timezone and sleep times;
`google-login` connects a Google account (as Connect in Settings → Integrations does; again for another account);
`google-calendars` lists every account's calendars for `gcal.read`; `try` says whether this version starts here, on a
copy of your data; `demo` serves a sample term to try Friday on."""

import argparse
import http.client
import logging
import os
import sys
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import uvicorn

from friday.commands.registry import run
from friday.core import linux_app
from friday.core.db import connect
from friday.core.paths import config_path, data_dir
from friday.engine.sampler import default_chains
from friday.planner.store import kv_get, kv_set, load_settings
from friday.server import desktop_calendars, logs, planner_cache
from friday.server.app import create_app, query_by_get, wall_clock
from friday.server.config import apply_config
from friday.server.demo import run_demo
from friday.server.mcp import serve_stdio
from friday.server.phone import Tailnet, TailnetListener
from friday.server.tryout import try_here
from friday.sim.profiles import PROFILES
from friday.sync import gcal, google_auth
from friday.sync.tailnet import address as tailnet_address
from friday.sync.tailnet import name as tailnet_name

DATA_DIR = data_dir()


HERE = Path(__file__).resolve()


def web_dist(prefix: Path = Path(sys.prefix), source: Path = HERE) -> Path:
    """The web app the server shows: `FRIDAY_WEB_DIST` if set; else the copy installed beside this Python
    (scripts/deploy.sh puts it in <prefix>/share/friday/web); else the repo's web/dist, while working on it.

    29 Oct: "“Friday Test.app” would like to access files in your Downloads folder... they keep coming". The repo
    lives in ~/Downloads, which macOS guards: a server run from it (an editable install) read its code and pages
    there, and every solver worker it started asked again on the app's behalf. Installed, it reads nothing there."""
    chosen = os.environ.get("FRIDAY_WEB_DIST")
    if chosen:
        return Path(chosen).expanduser()
    installed = prefix / "share" / "friday" / "web"
    return installed if (installed / "index.html").exists() else source.parents[3] / "web" / "dist"


WEB_DIST = web_dist()
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="fridayd", description="The Friday daemon")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="run the API, the solver worker and the jobs")
    phone = linux_app.computer_words("127.0.0.1 (this Mac); for your phone, switch on Settings → Phone instead")
    serve.add_argument("--host", default="127.0.0.1", help=phone)
    serve.add_argument("--port", type=int, help="default: settings server.port (8765)")
    init = commands.add_parser("init", help="set the timezone and sleep times (run once)")
    init.add_argument("--timezone", default=local_timezone(), help="IANA name; detected: %(default)s")
    init.add_argument("--bedtime", default="23:30")
    init.add_argument("--wake", default="07:30")
    init.add_argument("--margin-min", type=int, default=60, help="time past bedtime used only when a deadline needs it")
    commands.add_parser("mcp", help="an MCP server on stdio for a local assistant (FRIDAY_TOKEN; daemon running)")
    login = commands.add_parser(
        "google-login",
        help="connect a Google account's calendars, and its mail if gmail.enabled (opens the browser); "
        "run it again to add another account",
    )
    login.add_argument(
        "--client-file", type=Path, help="default: google.client_file, else google_client.json beside friday.toml"
    )
    commands.add_parser("google-calendars", help="list each Google account's calendars' names and ids, for gcal.read")
    commands.add_parser("try", help="whether this version of Friday starts here, on a copy of your data; it plans and "
                        "sends nothing")  # fmt: skip
    demo = commands.add_parser("demo", help="a sample student's term with stand-in Google, Gmail and AI")
    demo.add_argument("--port", type=int, default=8799)
    demo.add_argument(
        "--case",
        choices=list(PROFILES),
        metavar="KEY",
        help="a test profile (`python -m friday.sim.profiles list`), very light to overloaded",
    )
    demo.add_argument("--ready", action="store_true", help="three weeks into using Friday (sim/history.py)")
    demo.add_argument(
        "--shift-minutes", type=int, default=0, help="lived and served as if this many minutes from now (screen tests)"
    )
    args = parser.parse_args(argv)
    if args.command == "demo":  # never in your own data folder
        name = "-".join(["friday-demo", *([args.case] if args.case else []), *(["lived"] if args.ready else [])])
        folder = args.data_dir if args.data_dir != DATA_DIR else DATA_DIR.with_name(name)
        return run_demo(folder, args.port, serve_forever, initialize, args.case, args.ready, args.shift_minutes)
    if args.command == "try":  # before anything of yours is made or changed
        raise SystemExit(try_here(args.data_dir, WEB_DIST))
    args.data_dir.mkdir(parents=True, exist_ok=True)
    if args.data_dir == DATA_DIR:
        # Friday's own folder, one made before too: yours alone (23 Dec, the audit: in a home others may read, every
        # account on the computer could copy your calendar and mail). One you name yourself keeps who may read it.
        with suppress(OSError):  # a disk that keeps no permissions
            args.data_dir.chmod(0o700)
    db_path = args.data_dir / "friday.db"
    if args.command == "init":
        initialize(db_path, args.timezone, args.bedtime, args.wake, args.margin_min)
    elif args.command == "mcp":
        serve_stdio(linux_app.port_beside() or port_set(db_path), query_by_get)
    elif args.command == "google-calendars":
        google_calendars(db_path.parent)
    elif args.command == "google-login":
        google_login(db_path, args.client_file)
    else:
        serve_forever(db_path, getattr(args, "host", "127.0.0.1"), getattr(args, "port", None))


def serve_forever(db_path: Path, host: str, port: int | None, clock: Callable[[], int] = wall_clock) -> None:
    conn = connect(db_path)
    serving = load_settings(conn)["server"]
    conn.close()
    # the port this Friday answers on, for links it hands out (a phone's pairing link, 24 Nov: it named Settings' port
    # when started with --port, so a scanned code opened whatever answered there)
    os.environ["FRIDAY_SERVING_PORT"] = str(port or serving.port)
    where = logs.install(db_path.parent, serving.log_level)
    logging.getLogger("friday").info(
        "fridayd starting on %s:%s, data in %s, log %s", host, port or serving.port, db_path.parent, where
    )
    planner_cache.seed()  # before the worker plans: the Mac app's compiled planner, kept outside the app
    tailnet = Tailnet()
    app = create_app(db_path, clock=clock, web_dist=WEB_DIST, tailnet=tailnet)
    # Settings → Phone on: Friday answers on this Mac's Tailscale address too (C61). Served on every address already
    # (--host 0.0.0.0), it only keeps that address known, for the pairing rule.
    TailnetListener(
        app, port or serving.port, lambda: phone_on(db_path), tailnet, lambda: (tailnet_address(), tailnet_name()),
        bind=host in ("127.0.0.1", "localhost", "::1"),
    ).start()  # fmt: skip
    # Open SSE streams never end on their own; the limit stays for a request that's slow to finish.
    config = uvicorn.Config(
        app,
        host=host,
        port=port or serving.port,
        log_level=serving.log_level,
        # what's asked, the words you're typing in its address, isn't written out: on Linux it went to the system's
        # journal, kept for months (23 Dec, the audit). Friday's own log names each change instead.
        access_log=False,
        timeout_graceful_shutdown=2,
        proxy_headers=False,  # the client is the socket's: an X-Forwarded-For from this Mac can't pose as another
    )
    server = Quick(config, app.state.services.hub)
    server.data = db_path.parent
    server.beside = lambda: desktop_calendars.start(port or serving.port, db_path.parent)
    server.run()
    if server.reader is not None:
        server.reader.stop()
    if linux_app.restart_asked:  # Friday for Linux's updater: a new version waits for systemd to start it
        raise SystemExit(linux_app.RESTART)


def port_set(db_path: Path) -> int:
    conn = connect(db_path)
    try:
        return load_settings(conn)["server"].port
    finally:
        conn.close()


def phone_on(db_path: Path) -> bool:
    conn = connect(db_path)
    try:
        return bool(load_settings(conn)["phone"].on)
    finally:
        conn.close()


def answers(port: int) -> bool:
    """Whether the server on this computer's `port` has its status to give: what the scripts and the page ask first."""
    ask = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # never through a proxy
    try:
        with ask(f"http://127.0.0.1:{port}/api/q/status", timeout=30) as said:
            return said.status == 200
    except (OSError, http.client.HTTPException):
        return False


class Quick(uvicorn.Server):
    """Ends the live-update streams the moment shutdown starts. They never end on their own, so shutdown waited out
    its whole grace period for them, and quitting the Mac app took three seconds (28 Oct: "quitting the app takes a
    while")."""

    def __init__(self, config: uvicorn.Config, hub: Any) -> None:
        super().__init__(config)
        self.hub = hub
        self.beside: Callable[[], desktop_calendars.DesktopCalendars | None] = lambda: None
        self.reader: desktop_calendars.DesktopCalendars | None = None
        self.data: Path | None = None

    def handle_exit(self, sig: int, frame: Any) -> None:
        self.hub.close()
        super().handle_exit(sig, frame)

    def stop(self) -> None:
        """Shuts down as for a signal, from any thread (Friday for Linux's updater: linux_app.restart)."""
        self.hub.close()
        self.should_exit = True

    async def startup(self, sockets: Any = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            linux_app.serving(self.stop)
            # once it answers, Friday for Linux's new version came up (Linux/start.sh puts nothing back)
            linux_app.came_up(lambda: answers(self.config.port), lambda: self.should_exit, data=self.data)
            self.reader = self.beside()  # Friday for Linux's reader of the desktop's calendars


def initialize(db_path: Path, timezone: str | None, bedtime: str, wake: str, margin_min: int) -> None:
    """The first setup: what isn't there yet, and nothing you have (24 Dec, the second audit: the Mac app sets up a
    Friday whose timezone has gone, and would have put 11:30pm to 7:30am over your nights)."""
    unknown = "couldn't detect your timezone; pass --timezone, e.g. America/New_York"
    if timezone is None and not db_path.exists():
        raise SystemExit(unknown)
    conn = connect(db_path)
    now = wall_clock()

    def setting(key: str, value: object) -> None:
        run(conn, "settings_set", {"key": key, "value": value}, now_utc=now, actor="cli", provisional=False)

    settings = load_settings(conn)
    zone, nights, chains = settings["time"].timezone, settings["sleep"], settings["engine"].chains
    if zone is None:
        if timezone is None:
            raise SystemExit(unknown)
        setting("time", {"timezone": timezone})
    if nights is None:
        setting("sleep", dict.fromkeys(WEEKDAYS, {"bedtime": bedtime, "wake": wake, "margin_min": margin_min}))
    # Plans depend on the chain count, so it is written down rather than detected at every start.
    if chains is None and "engine" not in kv_get(conn, "config_keys", []):
        setting("engine", settings["engine"].model_dump() | {"chains": default_chains()})
    if zone is None or nights is None:
        kv_set(conn, "config_stamp", None)  # friday.toml is laid over what's now there (server/config.py)
    settings = load_settings(conn)
    conn.close()
    night = settings["sleep"]["mon"]
    has = f"{db_path} ({settings['time'].timezone}, sleep {night.bedtime}–{night.wake})"
    if zone is None or nights is None:
        print(f"Friday is set up in {has}. Start it with `fridayd`.")
    else:
        print(f"Friday was set up already in {has}. Change these in Settings.")


def google_login(db_path: Path, client_file: Path | None) -> None:
    conn = connect(db_path)
    apply_config(conn, wall_clock(), config_path())  # so client_file is read from friday.toml even before serving
    settings = load_settings(conn)
    conn.close()
    path = client_file.expanduser() if client_file else google_auth.client_to_use(settings["google"].client_file)
    if not path.exists():
        raise SystemExit(f"no OAuth client JSON at {path}: choose it in Settings → Integrations, or pass --client-file")
    account = google_auth.login(path, db_path.parent, google_auth.scopes(settings["gmail"].enabled))
    kept = google_auth.client_file(settings["google"].client_file)
    # a key file named here is kept where Friday looks, so Connect in the app works from now on (never the app's own)
    if client_file and not kept.exists():
        google_auth.keep_client(kept, path.read_text())
    print(
        f"Google is connected for {account}; its token is in {google_auth.secrets_file(db_path.parent)}. "
        "Run this again to add another account."
    )


def google_calendars(folder: Path) -> None:
    apis = google_auth.per_account(None, folder, google_auth.calendar)
    if not apis:
        raise SystemExit("Google isn't connected yet: run `fridayd google-login` first")
    print("Switch them on in Settings → Integrations, or name them in gcal.read in friday.toml.")
    for account, api in apis.items():
        print(f"\n{account or 'Your Google account'}:")
        for entry in gcal.paged(api().calendarList()):
            name = "primary" if entry.get("primary") else entry.get("summary", "")
            also = f"  (also: {entry.get('summary')})" if entry.get("primary") else ""
            print(f"  {name!r}{also}\n      id {entry['id']}, {entry.get('accessRole', '')}")


def local_timezone() -> str | None:
    if os.environ.get("TZ"):
        return os.environ["TZ"]
    target = os.path.realpath("/etc/localtime")
    return target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else None


if __name__ == "__main__":
    main()
