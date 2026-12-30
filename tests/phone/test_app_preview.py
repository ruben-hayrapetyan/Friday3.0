"""The App Store preview's cut (tests/phone/app_preview.py; 12 Dec: 15 to 30 seconds, 886 × 1920, only the app,
muted in search): the tour's marks read from its log, the length kept to Apple's limits, and the encoding App Store
Connect takes (H.264, 30 frames a second, a silent stereo track), checked on a clip made here."""

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.phone.app_preview import (
    AUDIO_HZ,
    LONGEST,
    SHORTEST,
    SIZE,
    closed_at,
    encode,
    marks,
    only_the_app,
    probe,
    span,
)


def test_the_tours_marks_are_read_from_its_log() -> None:
    log = "Test Case started\nPREVIEW from 1765560000.25\n    t = 3.1s Tap\nPREVIEW to 1765560026.75\n"
    log += "PREVIEW gone 1765560028.5\nok"
    assert marks(log) == {"from": 1765560000.25, "to": 1765560026.75, "gone": 1765560028.5}
    assert marks("nothing marked") == {}


def test_its_length_is_kept_to_apples_fifteen_to_thirty_seconds() -> None:
    assert span({"from": 110.0, "to": 136.5}, 100.0) == (10.0, 26.5)  # as toured
    assert span({"from": 110.0, "to": 110.0 + LONGEST}, 100.0) == (10.0, LONGEST) and LONGEST < 30  # the most
    assert span({"from": 110.0, "to": 115.0}, 100.0) == (10.0, SHORTEST)  # too short: 15 s
    assert span({"from": 99.0, "to": 120.0}, 100.0)[0] == 0.0  # never before the recording


def test_a_tour_too_long_is_said_never_cut_short() -> None:
    """22 Dec: a tour of over 30 seconds became its first 29.5 and said nothing, so the month never slid and the Inbox
    never came."""
    with pytest.raises(SystemExit, match=r"the tour ran 36\.0 s"):
        span({"from": 110.0, "to": 146.0}, 100.0)


def filmed(out: Path, app: float, home: float) -> Path:
    """A recording: the app, its pages changing, for `app` seconds, then the still Home Screen for `home`."""
    look = "size=220x478:rate=30"
    parts = ["-f", "lavfi", "-i", f"testsrc={look}:duration={app}"]
    if home:
        parts += ["-f", "lavfi", "-i", f"color=c=0x201008:{look}:duration={home}", "-filter_complex", "concat=n=2:v=1"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *parts, "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_cut_is_found_in_the_video_by_the_app_closing(tmp_path: Path) -> None:
    """22 Dec: a simulator's recording begins seconds after it's asked for, so a cut counted from then missed the
    tour's first six seconds and ended on six of the Home Screen, which Apple turns down. A frame is kept only when
    something changes, so the still Home Screen can last a third of a second in the video."""
    assert closed_at(filmed(tmp_path / "a.mp4", 9.0, 3.0)) == pytest.approx(9.0, abs=0.15)
    assert closed_at(filmed(tmp_path / "b.mp4", 4.5, 0.35)) == pytest.approx(4.5, abs=0.15)
    with pytest.raises(SystemExit, match="never saw the app close"):  # still on the app at its end
        closed_at(filmed(tmp_path / "c.mp4", 6.0, 0))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_cut_showing_the_home_screen_is_refused(tmp_path: Path) -> None:
    raw = filmed(tmp_path / "raw.mp4", 9.0, 3.0)
    only_the_app(raw, 2.0, 6.5)
    for start, length in ((2.0, 8.0), (8.0, 1.5)):
        with pytest.raises(SystemExit, match="Home Screen"):
            only_the_app(raw, start, length)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_encoding_is_what_app_store_connect_takes(tmp_path: Path) -> None:
    raw = tmp_path / "raw.mp4"  # a 6.9" screen's recording: 1320 × 2868, 60 frames a second, no sound
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1320x2868:rate=60",
                    "-t", "20", "-pix_fmt", "yuv420p", str(raw)], check=True)  # fmt: skip
    out = tmp_path / "preview.mp4"
    encode(raw, out, 2.0, 16.0)
    said = probe(out)
    video = next(s for s in said["streams"] if s["codec_type"] == "video")
    audio = next(s for s in said["streams"] if s["codec_type"] == "audio")
    assert (video["width"], video["height"]) == SIZE == (886, 1920)
    assert video["codec_name"] == "h264" and video["r_frame_rate"] == "30/1" and video["pix_fmt"] == "yuv420p"
    # 14 Dec, "just a black screen" in App Store Connect: High Profile at Level 4.0 at most, about 10 Mbps, BT.709
    assert video["profile"] == "High" and video["level"] <= 40, (video["profile"], video["level"])
    assert 8_000_000 <= int(video["bit_rate"]) <= 12_500_000, video["bit_rate"]
    assert (video["color_primaries"], video["color_transfer"], video["color_space"]) == ("bt709",) * 3
    assert audio["codec_name"] == "aac" and audio["channels"] == 2 and int(audio["sample_rate"]) == AUDIO_HZ
    assert SHORTEST <= float(said["format"]["duration"]) <= 30


def shown(video: Path, at: float) -> bytes:
    """The middle of the picture at `at` seconds, as one color."""
    look = "fps=30,crop=iw/2:ih/2,scale=1:1:flags=area,format=rgb24"
    one = ["-ss", f"{at}", "-frames:v", "1", "-f", "rawvideo", "-"]
    ran = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf", look, *one], capture_output=True)
    assert ran.returncode == 0 and len(ran.stdout) == 3, ran.stderr[-500:]
    return ran.stdout


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_cut_that_begins_on_a_still_screen_has_its_picture_from_the_first_moment(tmp_path: Path) -> None:
    """30 Dec: a simulator's recording has a frame only when something changes, so a cut from the middle of a still
    screen had no picture until the next change: 1.0.7, 1.0.8 and 1.0.9's previews began with two seconds of nothing.
    What was on the screen then is what shows: the still screen, not what came after it."""
    raw, look = tmp_path / "raw.mp4", "size=440x956:rate=60"
    colors = [("red", 6), ("green", 6), ("blue", 10)]  # still for seconds at a time, as a page being read is
    inputs = [part for name, long in colors for part in ("-f", "lavfi", "-i", f"color=c={name}:{look}:duration={long}")]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", "concat=n=3:v=1,mpdecimate=max=0",
                    "-fps_mode", "vfr", "-pix_fmt", "yuv420p", str(raw)], check=True)  # fmt: skip
    frames = next(s for s in probe(raw)["streams"] if s["codec_type"] == "video")["nb_frames"]
    assert int(frames) < 60, f"not a recording that keeps only what changes: {frames} frames"
    out = tmp_path / "preview.mp4"
    encode(raw, out, 3.0, 16.0)  # red until 3 s of it, green until 9 s, then blue
    video, audio = (next(s for s in probe(out)["streams"] if s["codec_type"] == kind) for kind in ("video", "audio"))
    assert float(video["start_time"]) < 0.05, f"no picture for the first {video['start_time']} s"
    assert abs(float(video["duration"]) - 16) < 0.1 and abs(float(audio["duration"]) - 16) < 0.1
    main = lambda at: "red green blue".split()[max(range(3), key=shown(out, at).__getitem__)]  # noqa: E731
    assert [main(at) for at in (0, 2.8, 3.2, 8.8, 9.2, 15.5)] == ["red", "red", "green", "green", "blue", "blue"]
