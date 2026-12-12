"""The video App Review gets with Friday on your iPhone (12 Dec, App Store Connect: "treat the recording as required"):
the app linked to a Mac's Friday (the screen tests' demo, Alex's made-up Thursday at 2pm, set up as the sample week is,
through the stand-in for iCloud and the Mac app's own link), touring its screens at a watchable pace
(iPhone/UITests/FridayPhoneReviewTour.swift), recorded from a 6.9" simulator:

    PYTHONPATH=src:. uv run python -m tests.phone.review_video [OUT]

OUT defaults to UI/app-store/review.mp4 (kept out of git). The simulator is shut down after."""

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tests.phone.demo import SCREEN, running, shift_to_screen
from tests.phone.sample_week import free_port, lived_in

ROOT = Path(__file__).parents[2]
XCODE = {**os.environ, "DEVELOPER_DIR": "/Applications/Xcode.app/Contents/Developer"}
NAME = "Friday iPhone 6.9"  # iPhone/store-shots.sh's: an iPhone 17 Pro Max
BAR = ("--time", "2026-11-12T19:00:00.000Z",  # the sample's 2pm in New York (a full UTC time, as the override takes)
       "--batteryState", "charged", "--batteryLevel", "100", "--cellularMode", "active", "--cellularBars", "4",
       "--wifiBars", "3")  # fmt: skip


def simctl(*args: str) -> str:
    return subprocess.run(["xcrun", "simctl", *args], env=XCODE, capture_output=True, text=True, check=True).stdout


def device() -> str:
    for devices in json.loads(simctl("list", "devices", "available", "-j"))["devices"].values():
        for d in devices:
            if d["name"] == NAME:
                return d["udid"]
    runtimes = json.loads(simctl("list", "runtimes", "available", "-j"))["runtimes"]
    ios = [r["identifier"] for r in runtimes if r["platform"] == "iOS"][-1]
    return simctl("create", NAME, "com.apple.CoreSimulator.SimDeviceType.iPhone-17-Pro-Max", ios).strip()


def record(out: Path) -> None:
    shift = shift_to_screen()
    port, standin = free_port(), free_port()
    with tempfile.TemporaryDirectory() as folder, running(SCREEN[0], port, standin, Path(folder), shift, ready=True):
        lived_in(port)
        derived = subprocess.run([str(ROOT / "iPhone" / "build.sh"), str(Path(folder) / "build")], env=XCODE,
                                 capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip
        run = next(Path(derived, "Build", "Products").glob("*.xctestrun"))
        udid = device()
        subprocess.run(["xcrun", "simctl", "boot", udid], env=XCODE, capture_output=True)
        recorder = None
        try:
            simctl("bootstatus", udid, "-b")
            for _ in range(20):  # the status bar answers a moment after the simulator says it's booted
                bar = subprocess.run(["xcrun", "simctl", "status_bar", udid, "override", *BAR], env=XCODE,
                                     capture_output=True)  # fmt: skip
                if bar.returncode == 0:
                    break
                time.sleep(1)
            recording = ["xcrun", "simctl", "io", udid, "recordVideo", "--codec=h264", "--force", str(out)]
            recorder = subprocess.Popen(recording, env=XCODE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            recording_from = time.time()
            time.sleep(2)
            tour = subprocess.run(
                ["xcodebuild", "test-without-building", "-xctestrun", str(run), "-destination", f"id={udid}",
                 "-only-testing:FridayPhoneUITests/FridayPhoneReviewTour"],
                env={**XCODE, "TEST_RUNNER_FRIDAY_STANDIN": f"http://127.0.0.1:{standin}/",
                     "TEST_RUNNER_FRIDAY_SHIFT_MINUTES": str(shift)},
                capture_output=True, text=True,
            )  # fmt: skip
        finally:
            if recorder is not None:
                recorder.send_signal(signal.SIGINT)  # the video closed properly
                recorder.wait(30)
            subprocess.run(["xcrun", "simctl", "status_bar", udid, "clear"], env=XCODE, capture_output=True)
            subprocess.run(["xcrun", "simctl", "shutdown", udid], env=XCODE, capture_output=True)
        if tour.returncode:
            failed = [line for line in tour.stdout.splitlines() if "error: -[" in line]
            raise SystemExit(f"the tour stopped: {failed or tour.stdout[-2000:]}")
        trim(out, started(tour.stdout) - recording_from + 3)  # from Friday on the screen, not the home screen


def started(log: str) -> float:
    """When the tour began, on this Mac's clock, as xcodebuild says it ("Start Test at 2026-12-12 15:30:05.123")."""
    found = re.search(r"Start Test at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+)", log)
    if not found:
        return time.time()
    return time.mktime(time.strptime(found[1].split(".")[0], "%Y-%m-%d %H:%M:%S")) + float(
        "0." + found[1].split(".")[1]
    )


def trim(video: Path, seconds: float) -> None:
    """The video from `seconds` in, made again small enough to attach (H.264, no sound)."""
    cut = video.with_suffix(".cut.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(seconds, 0):.2f}", "-i", str(video),
                    "-c:v", "libx264", "-crf", "24", "-preset", "medium", "-pix_fmt", "yuv420p", "-an", str(cut)],
                   check=True)  # fmt: skip
    cut.replace(video)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "UI" / "app-store" / "review.mp4").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    record(out)
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")
