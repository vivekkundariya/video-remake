"""Free, offline backend for tests and dry runs.

Stills are a posterized copy of the pose reference (or a flat card); clips are a
slow push-in on the still, 10 s long like a typical model output.
"""

from __future__ import annotations

import subprocess

from PIL import Image, ImageDraw, ImageOps

from ..media import load_font
from . import BackendError

SIZES = {("9:16", "720p"): (720, 1280), ("16:9", "720p"): (1280, 720),
         ("9:16", "360p"): (360, 640), ("16:9", "360p"): (640, 360)}


def _frame_size(aspect_ratio: str, resolution: str = "720p") -> tuple[int, int]:
    return SIZES.get((aspect_ratio, resolution), SIZES[(aspect_ratio, "720p")])


class PlaceholderBackend:
    clip_seconds = 10

    def generate_image(self, prompt, images, out, *, aspect_ratio, size, pose_ref=None):
        w, h = _frame_size(aspect_ratio)
        source = pose_ref or (images[-1] if images else None)
        if source:
            im = ImageOps.fit(Image.open(source).convert("RGB"), (w, h))
            im = ImageOps.posterize(im, 3)
        else:
            im = Image.new("RGB", (w, h), "#333")
        draw = ImageDraw.Draw(im)
        font = load_font(None, max(18, w // 24))
        draw.rectangle((0, 0, w, h // 14), fill="#000")
        draw.text((12, 8), "PLACEHOLDER", fill="#ff0", font=font)
        im.save(out, format="PNG")

    def generate_video(self, prompt, images, out, *, aspect_ratio, resolution):
        if not images:
            raise BackendError("placeholder video needs at least one image")
        w, h = _frame_size(aspect_ratio, resolution)
        fps, seconds = 24, self.clip_seconds
        scale = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
        if len(images) >= 2:
            half = seconds / 2
            cmd = ["ffmpeg", "-v", "error", "-y",
                   "-loop", "1", "-t", f"{half + 1}", "-i", images[0],
                   "-loop", "1", "-t", f"{half}", "-i", images[1],
                   "-filter_complex",
                   f"[0:v]{scale},fps={fps}[a];[1:v]{scale},fps={fps}[b];"
                   f"[a][b]xfade=transition=fade:duration=1:offset={half}",
                   "-t", str(seconds), "-pix_fmt", "yuv420p", out]
        else:
            frames = seconds * fps
            cmd = ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", images[0],
                   "-vf", f"{scale},zoompan=z='1+0.1*on/{frames}':d=1:s={w}x{h}:fps={fps}",
                   "-frames:v", str(frames), "-pix_fmt", "yuv420p", out]
        proc = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
        if proc.returncode != 0:
            raise BackendError(proc.stderr[-1500:])
        return None
