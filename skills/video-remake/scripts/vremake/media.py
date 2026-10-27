"""ffmpeg / ffprobe helpers and image contact sheets."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


class MediaError(RuntimeError):
    pass


def require_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise MediaError(f"{tool} not found on PATH; install ffmpeg first")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    proc = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if proc.returncode != 0:
        raise MediaError(f"command failed: {' '.join(map(str, cmd))}\n{proc.stderr[-2000:]}")
    return proc


def probe(path: Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-show_entries",
               "format=duration:stream=codec_type,width,height,r_frame_rate,duration",
               "-of", "json", path]).stdout
    info = json.loads(out)
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if video is None:
        raise MediaError(f"{path} has no video stream")
    return {
        "width": int(video["width"]),
        "height": int(video["height"]),
        "fps": str(Fraction(video["r_frame_rate"])),
        # The video stream can end before the audio; scenes must fit the pictures.
        "duration": float(video.get("duration") or info["format"]["duration"]),
        "has_audio": any(s.get("codec_type") == "audio" for s in info["streams"]),
    }


def duration(path: Path) -> float:
    """Length of the video stream (falls back to the container length)."""
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=duration:format=duration", "-of", "json", path]).stdout
    info = json.loads(out)
    stream = (info.get("streams") or [{}])[0].get("duration")
    return float(stream or info["format"]["duration"])


def scene_scores(path: Path) -> list[tuple[float, float]]:
    """(time, score) for every frame; score is ffmpeg's 0..1 difference to the previous frame."""
    proc = run(["ffmpeg", "-hide_banner", "-i", path, "-an",
                "-vf", "select='gte(scene,0)',metadata=print:file=-", "-f", "null", "-"])
    times = [float(t) for t in re.findall(r"pts_time:([0-9.]+)", proc.stdout)]
    scores = [float(s) for s in re.findall(r"lavfi\.scene_score=([0-9.]+)", proc.stdout)]
    return list(zip(times, scores))


def detect_cuts(path: Path, threshold: float = 0.2, min_scene: float = 1.0) -> list[float]:
    """Scene-cut times (seconds): the first frame of each new shot."""
    return pick_cuts(scene_scores(path), duration(path), threshold, min_scene)


def pick_cuts(scores: list[tuple[float, float]], total: float, threshold: float,
              min_scene: float) -> list[float]:
    """Keep frames scoring >= threshold; within `min_scene` of each other keep only the
    strongest (a cut often spans two frames); drop cuts too close to the start or end."""
    peaks: list[tuple[float, float]] = []
    for t, score in sorted(scores):
        if score < threshold:
            continue
        if peaks and t - peaks[-1][0] < min_scene:
            if score > peaks[-1][1]:
                peaks[-1] = (t, score)
            continue
        peaks.append((t, score))
    return [round(t, 3) for t, _ in peaks if t >= min_scene and total - t >= min_scene]


def frame_at(path: Path, t: float, out: Path, width: int | None = None) -> Path:
    vf = ["-vf", f"scale={width}:-2"] if width else []
    out.unlink(missing_ok=True)
    # Seeking past the last frame writes nothing, so step back until a frame comes out.
    for back in (0.0, 0.1, 0.3, 1.0):
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(t - back, 0):.3f}", "-i", path,
             "-frames:v", "1", *vf, out])
        if out.exists():
            return out
    raise MediaError(f"could not read a frame at {t:.3f}s from {path}")


def sample_times(start: float, end: float, count: int, fps: float) -> list[float]:
    """`count` evenly spaced times inside [start, end), the last one a frame before the end."""
    last = max(start, end - 1.5 / fps)
    if count == 1:
        return [start]
    step = (last - start) / (count - 1)
    return [round(start + i * step, 3) for i in range(count)]


def contact_sheet(images: list[Path], labels: list[str], out: Path,
                  cols: int, thumb_width: int = 200, title: str | None = None) -> Path:
    thumbs = []
    for p in images:
        im = Image.open(p).convert("RGB")
        h = round(im.height * thumb_width / im.width)
        thumbs.append(im.resize((thumb_width, h)))
    th = max(t.height for t in thumbs)
    label_h = 22
    title_h = 30 if title else 0
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_width, title_h + rows * (th + label_h)), "#111")
    draw = ImageDraw.Draw(sheet)
    font = _ui_font(14)
    if title:
        draw.text((8, 6), title, fill="#fff", font=_ui_font(18))
    for i, (thumb, label) in enumerate(zip(thumbs, labels)):
        x = (i % cols) * thumb_width
        y = title_h + (i // cols) * (th + label_h)
        sheet.paste(thumb, (x, y))
        draw.text((x + 4, y + th + 3), label, fill="#ddd", font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def find_font(bold: bool = True) -> str | None:
    if shutil.which("fc-match") is None:
        return None
    pattern = "sans-serif:bold" if bold else "sans-serif"
    proc = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True)
    path = proc.stdout.strip()
    return path if proc.returncode == 0 and Path(path).is_file() else None


def load_font(path: str | None, size: int) -> ImageFont.FreeTypeFont:
    path = path or find_font()
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def _ui_font(size: int):
    return load_font(None, size)
