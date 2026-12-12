"""The App Store's app preview for Friday on your iPhone (12 Dec, App Store Connect: "Apple caps app previews at 30
seconds (minimum 15)", "both iPhone slots take previews at 886 × 1920 only", "a preview may only show footage of the
app itself", and it plays muted in search, so its first seconds must read without sound): the sample week the app
carries, toured by iPhone/UITests/FridayPhonePreviewTour.swift on a 6.9" simulator, cut from when the app is on screen
to the end of the tour, made 886 × 1920 at 30 frames a second with a silent stereo track (App Store Connect wants one):

    PYTHONPATH=src:. uv run python -m tests.phone.app_preview [OUT]

OUT defaults to UI/app-store/preview.mp4 (kept out of git). tests/phone/review_video.py makes the longer video for App
Review's attachment, which isn't a preview."""

import json
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tests.phone.review_video import BAR, ROOT, XCODE, device, simctl

SIZE = (886, 1920)
SHORTEST, LONGEST = 15.0, 29.5  # Apple's 15 to 30 seconds, a little under the most


def marks(log: str) -> dict[str, float]:
    """When the tour said the app was on screen ("from") and done ("to"), on this Mac's clock."""
    return {m[1]: float(m[2]) for m in re.finditer(r"PREVIEW (from|to) (\d+\.\d+)", log)}


def span(found: dict[str, float], recording_from: float) -> tuple[float, float]:
    """The seconds of the recording the preview takes: from "from" to "to", kept to 15–29.5 seconds."""
    start = max(found["from"] - recording_from, 0.0)
    length = min(max(found["to"] - found["from"], SHORTEST), LONGEST)
    return start, length


def encode(raw: Path, out: Path, start: float, length: float) -> None:
    """The cut, as App Store Connect takes a preview: H.264 at 886 × 1920 and 30 frames a second, with a silent
    stereo AAC track."""
    width, height = SIZE
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(raw),
         "-f", "lavfi", "-t", f"{length:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
         "-vf", f"scale={width}:-2,crop={width}:{height},fps=30,format=yuv420p",
         "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "18", "-maxrate", "12M", "-bufsize", "24M",
         "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", str(out)],
        check=True,
    )  # fmt: skip


def probe(video: Path) -> dict:
    """The preview's size, length, frame rate and tracks, as ffprobe reads them."""
    said = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
                          capture_output=True, text=True, check=True).stdout  # fmt: skip
    return json.loads(said)


def record(out: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        derived = subprocess.run([str(ROOT / "iPhone" / "build.sh"), str(Path(folder) / "build")], env=XCODE,
                                 capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip
        run = next(Path(derived, "Build", "Products").glob("*.xctestrun"))
        raw = Path(folder) / "raw.mp4"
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
            recording = ["xcrun", "simctl", "io", udid, "recordVideo", "--codec=h264", "--force", str(raw)]
            recorder = subprocess.Popen(recording, env=XCODE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            recording_from = time.time()
            time.sleep(2)
            tour = subprocess.run(
                ["xcodebuild", "test-without-building", "-xctestrun", str(run), "-destination", f"id={udid}",
                 "-only-testing:FridayPhoneUITests/FridayPhonePreviewTour"],
                env=XCODE, capture_output=True, text=True,
            )  # fmt: skip
        finally:
            if recorder is not None:
                recorder.send_signal(signal.SIGINT)  # the video closed properly
                recorder.wait(30)
            subprocess.run(["xcrun", "simctl", "status_bar", udid, "clear"], env=XCODE, capture_output=True)
            subprocess.run(["xcrun", "simctl", "shutdown", udid], env=XCODE, capture_output=True)
        found = marks(tour.stdout)
        if tour.returncode or set(found) != {"from", "to"}:
            failed = [line for line in tour.stdout.splitlines() if "error: -[" in line]
            raise SystemExit(f"the tour stopped: {failed or tour.stdout[-2000:]}")
        start, length = span(found, recording_from)
        recorded = float(probe(raw)["format"]["duration"])
        if start + length > recorded + 0.5:  # the preview past the end of what was recorded: say so, never cut short
            raise SystemExit(f"recorded {recorded:.1f} s, the preview wants {start:.1f}–{start + length:.1f} s")
        encode(raw, out, start, length)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "UI" / "app-store" / "preview.mp4").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    record(out)
    said = probe(out)
    video = next(s for s in said["streams"] if s["codec_type"] == "video")
    print(
        f"wrote {out}: {video['width']}×{video['height']}, {float(said['format']['duration']):.1f} s, "
        f"{video['r_frame_rate']} fps, {len(said['streams'])} tracks, {out.stat().st_size // 1024} KB"
    )
