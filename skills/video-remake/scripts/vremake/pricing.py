"""Per-model price list used for cost estimates and budget checks.

Prices are USD list prices from https://ai.google.dev/gemini-api/docs/pricing
(checked 2026-10-27). They change; update this table and reference/models.md together.
Models not listed here fall back to `settings.costs`.
"""

from __future__ import annotations

from .plan import PlanError

CHECKED = "2026-10-27"

# USD per generated image, by image_size.
IMAGE_PRICES = {
    "gemini-3.1-flash-lite-image": {"1K": 0.0336},
    "gemini-nano-banana-2.1": {"1K": 0.0336, "2K": 0.0504, "4K": 0.113},
    "gemini-3.1-flash-image": {"0.5K": 0.045, "1K": 0.067, "2K": 0.101, "4K": 0.151},
    "gemini-3-pro-image": {"1K": 0.134, "2K": 0.134, "4K": 0.24},
    "gemini-3-pro-image-preview": {"1K": 0.134, "2K": 0.134, "4K": 0.24},
}

# USD per second of output video. Only the 720p rate is published; lower resolutions are
# billed by output tokens and cost less, so the 720p rate is used as an upper bound.
VIDEO_PRICES = {
    "gemini-omni-1.1-flash": 0.10,
}

PLACEHOLDER = "placeholder"


def image_price(settings: dict, model: str, size: str) -> float:
    if settings["image_backend"] == PLACEHOLDER:
        return 0.0
    sizes = IMAGE_PRICES.get(model)
    if sizes is None:
        return float(settings["costs"]["image_usd"])
    if size not in sizes:
        raise PlanError(f"{model} does not support image_size {size!r}; use one of {', '.join(sizes)}")
    return sizes[size]


def video_price_per_second(settings: dict, model: str) -> float:
    if settings["video_backend"] == PLACEHOLDER:
        return 0.0
    return VIDEO_PRICES.get(model, float(settings["costs"]["video_usd_per_second"]))
