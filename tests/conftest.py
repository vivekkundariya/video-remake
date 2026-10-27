import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "video-remake" / "scripts"
sys.path.insert(0, str(SCRIPTS))

# Three hard cuts, 6 s total, with a tone track. The colours differ in brightness,
# which is what the scene detector keys on.
SCENE_COLORS = [("navy", 2.0), ("yellow", 1.5), ("darkred", 2.5)]


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


@pytest.fixture(scope="session")
def source_video(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("media")
    parts = []
    for i, (color, seconds) in enumerate(SCENE_COLORS):
        part = d / f"part{i}.mp4"
        # testsrc2 overlaid on a colour gives motion inside each scene plus a hard cut between them
        _ffmpeg("-f", "lavfi", "-i", f"color=c={color}:s=360x640:r=30:d={seconds}",
                "-f", "lavfi", "-i", f"testsrc2=s=160x160:r=30:d={seconds}",
                "-filter_complex", "[0][1]overlay=100:240", "-pix_fmt", "yuv420p", part)
        parts.append(part)
    concat = d / "list.txt"
    concat.write_text("".join(f"file '{p}'\n" for p in parts))
    out = d / "source.mp4"
    _ffmpeg("-f", "concat", "-safe", "0", "-i", concat,
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out)
    return out


@pytest.fixture(scope="session")
def character_sheet(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("refs") / "character.png"
    im = Image.new("RGB", (600, 400), "#fdf6e8")
    draw = ImageDraw.Draw(im)
    for x in (100, 300, 500):
        draw.ellipse((x - 40, 60, x + 40, 140), fill="#f06a35")
        draw.rectangle((x - 50, 150, x + 50, 330), fill="#f06a35")
    im.save(path)
    return path


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPTS / "remake.py"), *map(str, args)],
                          capture_output=True, text=True)
