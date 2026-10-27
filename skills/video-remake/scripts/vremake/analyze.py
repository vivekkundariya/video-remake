"""Split the source video into scenes and render frame sheets for the agent to read."""

from __future__ import annotations

from fractions import Fraction

from .media import contact_sheet, detect_cuts, frame_at, sample_times
from .plan import Plan, PlanError, new_scene

SHEET_FRAMES = 8


def analyze(plan: Plan, *, threshold: float = 0.2, min_scene: float = 1.0,
            cuts: list[float] | None = None, force: bool = False) -> list[dict]:
    source = plan.data["source"]
    src = plan.path(source["video"])
    fps = float(Fraction(source["fps"]))
    total = float(source["duration"])

    worked_on = [s["id"] for s in plan.scenes if s["description"] or s["still_start"] or s["clip"]]
    if worked_on and not force:
        raise PlanError(f"scenes {', '.join(worked_on)} already have work; re-split with --force "
                        "(this discards their descriptions and asset links)")

    if cuts is None:
        cuts = detect_cuts(src, threshold=threshold, min_scene=min_scene)
    cuts = sorted(c for c in cuts if 0 < c < total)
    bounds = [0.0, *cuts, round(total, 3)]

    out_dir = plan.dir("analysis")
    thumbs_dir = plan.dir("analysis/thumbs")
    scenes, overview, overview_labels = [], [], []
    for i, (start, end) in enumerate(zip(bounds, bounds[1:]), 1):
        sid = f"s{i:02d}"
        # Half a frame in, so a frame grabbed exactly on a cut belongs to this scene.
        times = sample_times(start + 0.5 / fps, end, SHEET_FRAMES, fps)
        thumbs = [frame_at(src, t, thumbs_dir / f"{sid}_{k}.png", width=360) for k, t in enumerate(times)]
        first = frame_at(src, times[0], out_dir / f"{sid}_first.png")
        last = frame_at(src, times[-1], out_dir / f"{sid}_last.png")
        sheet = contact_sheet(thumbs, [f"{t:.2f}s" for t in times], out_dir / f"{sid}_sheet.png",
                              cols=SHEET_FRAMES // 2, thumb_width=240,
                              title=f"{sid}  {start:.2f}s - {end:.2f}s  ({end - start:.2f}s)")
        scenes.append(new_scene(id=sid, start=round(start, 3), end=round(end, 3), frames={
            "first": plan.rel(first), "last": plan.rel(last), "sheet": plan.rel(sheet)}))
        overview.append(thumbs[len(thumbs) // 2])
        overview_labels.append(f"{sid} {end - start:.1f}s")

    contact_sheet(overview, overview_labels, out_dir / "overview.png",
                  cols=min(len(overview), 8), thumb_width=180,
                  title=f"{len(scenes)} scenes, {total:.2f}s")
    plan.data["scenes"] = scenes
    plan.save()
    return scenes
