"""Friday on your iPhone against a throwaway Friday, for looking at it in the simulator and for its screen tests: a demo
Friday (`fridayd demo`, a scratch folder, nobody's data), the stand-in for iCloud, and the Mac app's own link
(Mac/Sources/PhoneLink.swift, built as Mac/tools/PhoneLinkRound) making a round every two seconds between them. Runs
until stopped; prints the addresses once all three answer:

    PYTHONPATH=src:. uv run python -m tests.phone.demo [--screen | --case KEY [--ready] [--at 10:30]] [--friday 8799]
        [--standin 8790]

then launch the app with FRIDAY_STANDIN=http://127.0.0.1:8790/ (iPhone/run.sh does it). `--at` lives at the next such
time of day (fridayd demo --shift-minutes), so a screen shows a working day whenever it's run: the app is told the same
shift (FRIDAY_SHIFT_MINUTES), printed with the addresses. `--screen` is the web's screen tests' Friday (web/src/test/
server.ts): Alex's lived-in sample, three weeks in, at 2pm on Thursday 12 Nov 2026 in New York, with the same
environment (web/scripts/sample-env.mjs: its planning effort, test keys, a stand-in for the AI, none of your keys)."""

import argparse
import contextlib
import math
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import uvicorn

from tests.phone.standin import Zone, app

ROOT = Path(__file__).parents[2]
MAC = ROOT / "Mac"
SCREEN = ("alex", datetime(2026, 11, 12, 14, 0, tzinfo=ZoneInfo("America/New_York")))  # web/src/test/server.ts
OWN_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FRIDAY_AI_KEY", "GEMINI_API_KEY", "XAI_API_KEY", "META_API_KEY")
TEST_KEYS = {"MICROSOFT_CLIENT_ID": "test-microsoft-id", "SLACK_CLIENT_ID": "test-slack-id",
             "SLACK_CLIENT_SECRET": "test-slack-secret", "TICKTICK_CLIENT_ID": "test-ticktick-id",
             "TICKTICK_CLIENT_SECRET": "test-ticktick-secret", "TRELLO_CLIENT_ID": "test-trello-id"}  # fmt: skip


def sample_env() -> dict[str, str]:
    """The screen tests' environment (web/scripts/sample-env.mjs): the same Friday on any machine, none of yours."""
    env = {**os.environ, "FRIDAY_CHAINS": "3", "FRIDAY_FIXED_EFFORT": "1", "FRIDAY_CODEX": "none",
           "FRIDAY_GEMINI": "none", "OLLAMA_HOST": "127.0.0.1:9",
           "FRIDAY_CLAUDE": str(ROOT / "web" / "scripts" / "stand-in" / "claude"),
           **{f"FRIDAY_{k}": v for k, v in TEST_KEYS.items()}}  # fmt: skip
    for name in (*OWN_KEYS, "VIRTUAL_ENV"):
        env.pop(name, None)
    return env


def shift_to_screen() -> int:
    """Minutes ahead to the screen's moment, rounded up: the clocks start at it or just after, never in the minute
    before (13 Dec: rounded down, a quick run's first screen test saw "Now, 1:59pm" where 2pm was meant)."""
    return math.ceil((SCREEN[1] - datetime.now(UTC)).total_seconds() / 60)


# The link command's source, as Mac/tools/PhoneLinkRound/PhoneLinkApp.sh builds it: the Mac app's own files.
LINK_SOURCES = ("Sources/LinkZone.swift", "Sources/CloudZone.swift", "Sources/PhoneLink.swift",
                "tools/PhoneLinkRound/main.swift")  # fmt: skip


def build_link(out: Path) -> Path:
    """The Mac app's link as a command, from the app's own source (unsigned: the stand-in only, no iCloud)."""
    sdk = subprocess.run(["xcrun", "--sdk", "macosx", "--show-sdk-path"], capture_output=True, text=True, check=True)
    arch = subprocess.run(["uname", "-m"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(
        ["xcrun", "swiftc", "-swift-version", "5", "-target", f"{arch}-apple-macos14.0", "-sdk", sdk.stdout.strip(),
         *(str(MAC / source) for source in LINK_SOURCES), "-o", str(out)],
        check=True, capture_output=True,
    )  # fmt: skip
    return out


def answers(url: str, seconds: float = 120) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with contextlib.suppress(OSError):
            urllib.request.urlopen(url, timeout=5).read()
            return
        time.sleep(0.3)
    raise TimeoutError(f"{url} didn't answer")


def shift_to(at: str | None) -> int:
    """Minutes from now to the next `at` ("10:30") on this Mac's clock, whole minutes; 0 for none."""
    if not at:
        return 0
    now = datetime.now().replace(second=0, microsecond=0)
    hour, minute = (int(x) for x in at.split(":"))
    then = now.replace(hour=hour, minute=minute)
    return int(((then if then > now else then + timedelta(days=1)) - now).total_seconds() // 60)


@contextlib.contextmanager
def running(case: str | None, friday_port: int, standin_port: int, folder: Path, shift: int = 0,
            ready: bool = False, link: bool = True) -> Iterator[Zone]:  # fmt: skip
    """The three, until the block ends; the zone, to look into. `link` False: no link to the stand-in (a test runs the
    Mac's link to your iCloud instead)."""
    demo = ["uv", "run", "--quiet", "fridayd", "--data-dir", str(folder / "friday"), "demo", "--port", str(friday_port),
            *(["--shift-minutes", str(shift)] if shift else []), *(["--case", case] if case else []),
            *(["--ready"] if ready else [])]  # fmt: skip
    friday = subprocess.Popen(demo, cwd=ROOT, env=sample_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    zone = Zone()
    server = uvicorn.Server(uvicorn.Config(app(zone), host="127.0.0.1", port=standin_port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    link_process = None
    try:
        answers(f"http://127.0.0.1:{friday_port}/api/q/status", 300)  # a lived-in sample takes a minute or two
        answers(f"http://127.0.0.1:{standin_port}/changes?since=0")
        if not link:
            yield zone
            return
        tool = build_link(folder / "phonelink")
        link_process = subprocess.Popen(
            [str(tool), "--server", f"http://127.0.0.1:{friday_port}/", "--store", f"http://127.0.0.1:{standin_port}/",
             "--mac", "demo-mac", "--every", "2"],
            stdout=subprocess.DEVNULL,
        )  # fmt: skip
        yield zone
    finally:
        for process in (link_process, friday):
            if process is not None:
                process.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(10)
        server.should_exit = True
        thread.join(10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", default=None, help="a test profile (python -m friday.sim.profiles list)")
    parser.add_argument("--friday", type=int, default=8799)
    parser.add_argument("--standin", type=int, default=8790)
    parser.add_argument("--at", default=None, help="live at the next such time of day, e.g. 10:30")
    parser.add_argument("--ready", action="store_true", help="three weeks into using Friday")
    parser.add_argument("--screen", action="store_true", help="the web's screen tests' Friday: Alex, Thursday 2pm")
    args = parser.parse_args()
    case, ready, shift = args.case, args.ready, shift_to(args.at)
    if args.screen:
        case, ready, shift = SCREEN[0], True, shift_to_screen()
    with tempfile.TemporaryDirectory() as folder, running(case, args.friday, args.standin, Path(folder), shift, ready):
        print(f"Friday http://127.0.0.1:{args.friday}/  stand-in http://127.0.0.1:{args.standin}/  shift {shift}"
              "  (Ctrl-C stops)", flush=True)  # fmt: skip
        with contextlib.suppress(KeyboardInterrupt):
            while True:
                time.sleep(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
