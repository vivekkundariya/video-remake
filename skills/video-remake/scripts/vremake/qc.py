"""Side-by-side frame sheets: original scene (top row) vs the generated clip (bottom row)."""

from __future__ import annotations

import tempfile
from fractions import Fraction
from pathlib import Path

from .assemble import clip_window
from .media import contact_sheet, duration, frame_at, sample_times
from .plan import Plan, PlanError

COUNT = 6


def qc(plan: Plan, ids: list[str] | None, *, full_clip: bool = False) -> list[Path]:
    """With full_clip=True the bottom row spans the whole clip (to pick a `use` window);
    otherwise it shows the window that will be used, aligned to the original's timing."""
    source = plan.data["source"]
    src = plan.path(source["video"])
    fps = float(Fraction(source["fps"]))
    sheets = []
    for scene in plan.select(ids):
        if not scene["clip"]:
            raise PlanError(f"{scene['id']}: no clip yet")
        clip = plan.path(scene["clip"])
        clip_len = duration(clip)
        if full_clip:
            start, length = 0.0, clip_len
            span = sample_times(0.0, clip_len, COUNT * 2, fps)
            orig_times = sample_times(scene["start"], scene["end"], COUNT * 2, fps)
        else:
            start, length = clip_window(scene, clip_len)
            orig_times = sample_times(scene["start"], scene["end"], COUNT, fps)
            scale = length / (scene["end"] - scene["start"])
            span = [min(start + (t - scene["start"]) * scale, clip_len - 0.05) for t in orig_times]
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            originals = [frame_at(src, t, tmp / f"o{i}.png", width=320) for i, t in enumerate(orig_times)]
            generated = [frame_at(clip, t, tmp / f"g{i}.png", width=320) for i, t in enumerate(span)]
            labels = ([f"orig {t - scene['start']:.2f}s" for t in orig_times]
                      + [f"clip {t:.2f}s" for t in span])
            title = (f"{scene['id']}: original (top) vs {Path(scene['clip']).name} (bottom); clip {clip_len:.1f}s, "
                     f"using {start:.2f}-{start + length:.2f}s for a {scene['end'] - scene['start']:.2f}s scene")
            sheets.append(contact_sheet(originals + generated, labels,
                                        plan.dir("review") / f"qc_{scene['id']}.png",
                                        cols=len(orig_times), thumb_width=180, title=title))
    return sheets
