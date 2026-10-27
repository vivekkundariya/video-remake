"""Fit each clip to its scene's length, caption it, join, and add audio."""

from __future__ import annotations

import tempfile
from fractions import Fraction
from pathlib import Path

from .captions import render_overlay
from .media import duration, run
from .plan import Plan, PlanError


def clip_window(scene: dict, clip_seconds: float) -> tuple[float, float]:
    """The (in, length) part of the clip to use; length defaults to the scene length."""
    start = min(float(scene["use"]["in"] or 0.0), max(clip_seconds - 0.1, 0.0))
    length = scene["use"]["length"] or (scene["end"] - scene["start"])
    return start, min(float(length), clip_seconds - start)


def frame_span(scene: dict, fps: Fraction) -> int:
    """Frames for a scene, from cumulative boundaries so the total never drifts."""
    return round(scene["end"] * fps) - round(scene["start"] * fps)


def _timing_filter(stretch: float, fps: Fraction, slowmo: str) -> str:
    if stretch > 1.01:
        retime = f"setpts={stretch:.5f}*PTS"
        if slowmo == "mci":
            return f"{retime},minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:vsbmc=1"
        if slowmo == "blend":
            return f"{retime},minterpolate=fps={fps}:mi_mode=blend"
        return f"{retime},fps={fps}"
    if stretch < 0.99:
        return f"setpts={stretch:.5f}*PTS,fps={fps}"
    return f"fps={fps}"


def assemble(plan: Plan, out: Path | None = None, *, fill_missing: str | None = None) -> Path:
    source = plan.data["source"]
    src = plan.path(source["video"])
    width, height, fps = source["width"], source["height"], Fraction(source["fps"])
    settings = plan.settings
    out = Path(out) if out else plan.root / "final.mp4"

    missing = [s["id"] for s in plan.scenes if not s["clip"]]
    if missing and fill_missing != "original":
        raise PlanError(f"scenes without a clip: {', '.join(missing)} "
                        "(generate them, or pass --fill-missing original for a preview)")

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        parts = []
        for scene in plan.scenes:
            frames = frame_span(scene, fps)
            target = frames / fps
            if scene["clip"]:
                clip = plan.path(scene["clip"])
                start, length = clip_window(scene, duration(clip))
            else:
                clip, start, length = src, scene["start"], float(target)
            stretch = float(target) / length
            overlay = render_overlay(scene["captions"], settings["caption_style"], width, height,
                                     work / f"{scene['id']}.png")
            video = (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                     f"crop={width}:{height},setsar=1,{_timing_filter(stretch, fps, settings['slowmo'])},"
                     "tpad=stop_mode=clone:stop=-1")   # never run short: hold the last frame
            part = work / f"{scene['id']}.mp4"
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", clip,
                 "-i", overlay,
                 "-filter_complex", f"[0:v]{video}[v];[v][1:v]overlay=0:0,format=yuv420p",
                 "-frames:v", str(frames), "-an", "-r", str(fps),
                 "-c:v", "libx264", "-crf", "18", "-preset", "medium", part])
            parts.append(part)
            print(f"{scene['id']}: {length:.2f}s of {Path(clip).name} from {start:.2f}s "
                  f"-> {float(target):.2f}s (x{stretch:.2f})")

        concat = work / "concat.txt"
        concat.write_text("".join(f"file '{p}'\n" for p in parts))
        total = sum(frame_span(s, fps) for s in plan.scenes) / fps
        audio = settings["audio"]
        if audio == "original":
            audio_src = src if source.get("has_audio") else None
        elif audio in ("none", None):
            audio_src = None
        else:
            audio_src = Path(audio) if Path(audio).is_absolute() else plan.path(audio)
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", concat]
        if audio_src:
            cmd += ["-i", audio_src, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
        cmd += ["-c:v", "copy", "-t", f"{float(total):.3f}", "-movflags", "+faststart", out]
        run(cmd)
    return out
