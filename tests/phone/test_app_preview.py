"""The App Store preview's cut (tests/phone/app_preview.py; 12 Dec: 15 to 30 seconds, 886 × 1920, only the app,
muted in search): the tour's marks read from its log, the length kept to Apple's limits, and the encoding App Store
Connect takes (H.264, 30 frames a second, a silent stereo track), checked on a clip made here."""

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.phone.app_preview import AUDIO_HZ, LONGEST, SHORTEST, SIZE, encode, marks, probe, span


def test_the_tours_marks_are_read_from_its_log() -> None:
    log = "Test Case started\nPREVIEW from 1765560000.25\n    t = 3.1s Tap\nPREVIEW to 1765560026.75\nok"
    assert marks(log) == {"from": 1765560000.25, "to": 1765560026.75}
    assert marks("nothing marked") == {}


def test_its_length_is_kept_to_apples_fifteen_to_thirty_seconds() -> None:
    assert span({"from": 110.0, "to": 136.5}, 100.0) == (10.0, 26.5)  # as toured
    assert span({"from": 110.0, "to": 180.0}, 100.0) == (10.0, LONGEST) and LONGEST < 30  # too long: its first 29.5 s
    assert span({"from": 110.0, "to": 115.0}, 100.0) == (10.0, SHORTEST)  # too short: 15 s
    assert span({"from": 99.0, "to": 120.0}, 100.0)[0] == 0.0  # never before the recording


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
