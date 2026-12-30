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
    """When the tour said the app was on screen ("from"), done ("to") and closed ("gone"), on this Mac's clock."""
    return {m[1]: float(m[2]) for m in re.finditer(r"PREVIEW (from|to|gone) (\d+\.\d+)", log)}


LOOKS, SMALL = 10, (22, 48)  # the recording looked through ten times a second, each look this small and gray
SAME = 6  # how far apart (of 255) two looks at the same still screen may be: the video's own noise
CLOSES = 50  # how much the screen changes as the app closes, at least (22 Dec: 112; from page to page inside it, 23)


def _apart(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def _from_the_end(raw: Path) -> list[float]:
    """How far each look at the recording is from its last, the Home Screen, the tour having closed the app."""
    size = SMALL[0] * SMALL[1]
    scale = f"fps={LOOKS},scale={SMALL[0]}:{SMALL[1]},format=gray"
    said = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(raw), "-vf", scale, "-f", "rawvideo", "-"],
                          capture_output=True, check=True).stdout  # fmt: skip
    looks = [said[at : at + size] for at in range(0, len(said) - size + 1, size)]
    return [_apart(look, looks[-1]) for look in looks]


def closed_at(raw: Path) -> float:
    """The second of the recording at which the app closed, which is where the tour is in it: a simulator's recording
    begins seconds after it's asked for (22 Dec: up to six). It keeps a frame only when something changes, so the still
    Home Screen after may last a third of a second there."""
    apart = _from_the_end(raw)
    at = len(apart)
    while at and apart[at - 1] < SAME:
        at -= 1
    if not at or apart[at - 1] < CLOSES:
        raise SystemExit("the recording never saw the app close")
    return at / LOOKS


def only_the_app(raw: Path, start: float, length: float) -> None:
    """A preview may only show the app itself: a cut with the Home Screen in it is refused."""
    if min(_from_the_end(raw)[int(start * LOOKS) : round((start + length) * LOOKS)]) < SAME:
        raise SystemExit("the cut shows the Home Screen: Apple takes only the app itself")


def span(found: dict[str, float], recording_from: float) -> tuple[float, float]:
    """The seconds of the recording the preview takes: from "from" to "to", 15 at least. A tour past 29.5 is said, not
    cut: its last pages would be missing (22 Dec: the month's slide and the Inbox were)."""
    start = max(found["from"] - recording_from, 0.0)
    toured = found["to"] - found["from"]
    if toured > LONGEST:
        raise SystemExit(f"the tour ran {toured:.1f} s: Apple takes up to 30, so shorten FridayPhonePreviewTour")
    return start, max(toured, SHORTEST)


# Apple's App preview specifications (developer.apple.com): H.264 up to High Profile Level 4.0, 30 frames a second at
# most, a target of 10–12 Mbps, stereo AAC at 256 kbps and 44.1 or 48 kHz. 14 Dec, the user: the preview showed "just a
# black screen" in App Store Connect: it was Level 4.2, about 0.5 Mbps, and tagged as the simulator records (Display P3,
# sRGB's curve); now Level 4.0, 10 Mbps, converted to video's BT.709.
LEVEL, MBPS, AUDIO_HZ = "4.0", 10, 48000


def encode(raw: Path, out: Path, start: float, length: float) -> None:
    """The cut, as App Store Connect takes a preview: H.264 High Profile Level 4.0 at 886 × 1920, 30 frames a second
    and a constant 10 Mbps, its colors BT.709 (converted from the simulator's Display P3), with a silent stereo AAC
    track at 256 kbps and 48 kHz. The recording is made 30 frames a second before it's cut: it has a frame only when the
    screen changes, so a cut from the middle of a still page had no picture until the next change (30 Dec: 2.3 s), and
    one that ends on a still page would lose its end."""
    width, height = SIZE
    rate = f"{MBPS}M"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw),
         "-f", "lavfi", "-t", f"{length:.2f}", "-i", f"anullsrc=channel_layout=stereo:sample_rate={AUDIO_HZ}",
         "-vf", f"fps=30,tpad=stop_mode=clone:stop_duration={length:.2f},"
                f"trim=start={start:.2f}:duration={length:.2f},setpts=PTS-STARTPTS,"
                f"scale={width}:-2,crop={width}:{height},format=yuv420p,"
                "colorspace=all=bt709:iall=bt709:itrc=srgb:iprimaries=smpte432:format=yuv420p",
         "-c:v", "libx264", "-profile:v", "high", "-level:v", LEVEL, "-preset", "slow",
         "-b:v", rate, "-minrate", rate, "-maxrate", rate, "-bufsize", f"{2 * MBPS}M", "-x264-params", "nal-hrd=cbr",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
         "-c:a", "aac", "-b:a", "256k", "-ar", str(AUDIO_HZ), "-ac", "2",
         "-shortest", "-movflags", "+faststart", str(out)],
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
        if tour.returncode or set(found) != {"from", "to", "gone"}:
            failed = [line for line in tour.stdout.splitlines() if "error: -[" in line]
            raise SystemExit(f"the tour stopped: {failed or tour.stdout[-2000:]}")
        start, length = span(found, found["gone"] - closed_at(raw))
        only_the_app(raw, start, length)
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
