"""Generation backends.

A backend turns prompts + reference images into a still image or a video clip.
Add a new provider by implementing `ImageBackend` / `VideoBackend` and
registering it in `get_image_backend` / `get_video_backend`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class BackendError(RuntimeError):
    pass


class ImageBackend(Protocol):
    def generate_image(self, prompt: str, images: list[Path], out: Path, *,
                       aspect_ratio: str, size: str, pose_ref: Path | None = None) -> None:
        """Write a PNG to `out`. `images` are labelled references in prompt order;
        `pose_ref`, if given, is the last image and only guides pose/composition."""


class VideoBackend(Protocol):
    def generate_video(self, prompt: str, images: list[Path], out: Path, *,
                       aspect_ratio: str, resolution: str) -> str | None:
        """Write an MP4 to `out` animated from `images` (1 = first frame,
        2 = first and last frame). Returns a provider id for later edits, if any."""


def get_image_backend(settings: dict) -> ImageBackend:
    name = settings["image_backend"]
    if name == "gemini":
        from .gemini import GeminiBackend
        return GeminiBackend(image_model=settings["image_model"], video_model=settings["video_model"])
    if name == "placeholder":
        from .placeholder import PlaceholderBackend
        return PlaceholderBackend()
    raise BackendError(f"unknown image_backend {name!r}")


def get_video_backend(settings: dict) -> VideoBackend:
    name = settings["video_backend"]
    if name == "gemini":
        from .gemini import GeminiBackend
        return GeminiBackend(image_model=settings["image_model"], video_model=settings["video_model"])
    if name == "placeholder":
        from .placeholder import PlaceholderBackend
        return PlaceholderBackend()
    raise BackendError(f"unknown video_backend {name!r}")
