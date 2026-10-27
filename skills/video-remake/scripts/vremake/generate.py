"""Paid generation steps: stills (image model) and clips (video model)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .backends import get_image_backend, get_video_backend
from .media import contact_sheet, duration
from .plan import Plan, PlanError
from .pricing import image_price, video_price_per_second
from .prompts import still_prompt, video_prompt


class NeedsConfirmation(PlanError):
    """Raised when a paid step needs `--yes` after showing its cost."""


def _next_version(directory: Path, stem: str, suffix: str) -> Path:
    n = 1
    while (directory / f"{stem}_v{n}{suffix}").exists():
        n += 1
    return directory / f"{stem}_v{n}{suffix}"


def _check_budget(plan: Plan, estimate: float, what: str, yes: bool) -> None:
    if estimate > plan.remaining() + 1e-9:
        raise PlanError(f"{what} would cost ~${estimate:.2f} but only ${plan.remaining():.2f} of the "
                        f"${plan.settings['budget_usd']:.2f} budget is left; raise settings.budget_usd to continue")
    if estimate > 0 and not yes:
        raise NeedsConfirmation(f"{what} will cost ~${estimate:.2f} (spent so far ${plan.spent:.2f}, "
                                f"budget ${plan.settings['budget_usd']:.2f}). Re-run with --yes to proceed.")


def _run_settings(plan: Plan, **overrides) -> dict:
    """Project settings with this run's command-line overrides (None = keep)."""
    return {**plan.settings, **{k: v for k, v in overrides.items() if v is not None}}


def _run_parallel(jobs: list, fn, workers: int):
    """Run fn(job) for each job; return [(job, result_or_exception)] in input order."""
    def safe(job):
        try:
            return job, fn(job)
        except Exception as exc:  # reported per job so one failure doesn't lose the others
            return job, exc
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        return list(pool.map(safe, jobs))


# -- stills ----------------------------------------------------------------------------

def _style_refs(plan: Plan, scene: dict) -> list[tuple[Path, str]]:
    refs = [(plan.path(r), "style and setting reference") for r in plan.data["style"]["refs"]]
    anchor = next((s for s in plan.scenes if s["stills_approved"] and s["still_start"]
                   and s["id"] != scene["id"]), None)
    if anchor:
        refs.append((plan.path(anchor["still_start"]),
                     "an approved frame from another scene of this remake (match its style, lighting and setting)"))
    return refs


def _still_inputs(plan: Plan, scene: dict, which: str) -> tuple[list[Path], list[str], Path | None]:
    character = plan.data["character"]
    refs = [(plan.path(character["sheet"]), "character sheet (identity, outfit, art style)")]
    if character.get("expressions"):
        refs.append((plan.path(character["expressions"]), "expression sheet"))
    refs += _style_refs(plan, scene)
    if which == "end":
        refs.append((plan.path(scene["still_start"]), "this scene's first frame"))
    pose_ref = None
    if plan.settings["pose_reference"] == "frame":
        pose_ref = plan.path(scene["frames"]["first" if which == "start" else "last"])
    labels = [label for _, label in refs]
    if pose_ref:
        labels.append("pose reference from the original footage (pose and composition only)")
    return [p for p, _ in refs], labels, pose_ref


def make_stills(plan: Plan, ids: list[str] | None, *, force: bool = False, yes: bool = False,
                model: str | None = None, size: str | None = None) -> list[dict]:
    scenes = plan.select(ids)
    for s in scenes:
        if not (s["start_pose"] or s["description"]):
            raise PlanError(f"{s['id']}: describe the scene first (start_pose or description)")
    starts = [s for s in scenes if force or not s["still_start"]]
    ends = [s for s in scenes if s["end_pose"] and (force or not s["still_end"] or s in starts)]
    run = _run_settings(plan, image_model=model, image_size=size)
    price = image_price(run, run["image_model"], run["image_size"])
    _check_budget(plan, price * (len(starts) + len(ends)),
                  f"{len(starts) + len(ends)} still(s) with {run['image_model']} at {run['image_size']}", yes)

    backend = get_image_backend(run)
    out_dir = plan.dir("stills")
    made: list[dict] = []

    def generate(job):
        scene, which = job
        images, labels, pose_ref = _still_inputs(plan, scene, which)
        prompt = still_prompt(plan.data, scene, which, labels, pose_ref is not None)
        out = _next_version(out_dir, f"{scene['id']}_{which}", ".png")
        backend.generate_image(prompt, images, out, aspect_ratio=run["aspect_ratio"],
                               size=run["image_size"], pose_ref=pose_ref)
        return out

    errors = []
    # End frames use the start frame as a reference, so they run after the starts.
    for batch in ([(s, "start") for s in starts], [(s, "end") for s in ends]):
        for (scene, which), result in _run_parallel(batch, generate, plan.settings["jobs"]):
            if isinstance(result, Exception):
                errors.append(f"{scene['id']} {which}: {result}")
                continue
            scene[f"still_{which}"] = plan.rel(result)
            scene["stills_approved"] = False
            plan.record("still", scene["id"], price, f"{plan.rel(result)} {run['image_model']} {run['image_size']}")
            made.append({"scene": scene["id"], "which": which, "path": result})
        plan.save()

    if made:
        contact_sheet([m["path"] for m in made], [f"{m['scene']} {m['which']}" for m in made],
                      plan.dir("review") / "stills.png", cols=min(len(made), 6), thumb_width=220,
                      title="new stills")
    if errors:
        raise PlanError("some stills failed:\n" + "\n".join(errors))
    return made


# -- clips -----------------------------------------------------------------------------

def make_clips(plan: Plan, ids: list[str] | None, *, force: bool = False, yes: bool = False,
               skip_approval: bool = False, model: str | None = None,
               resolution: str | None = None) -> list[dict]:
    scenes = [s for s in plan.select(ids) if force or not s["clip"]]
    for s in scenes:
        if not s["still_start"]:
            raise PlanError(f"{s['id']}: no start still yet; run `stills` first")
        if not (s["stills_approved"] or skip_approval):
            raise PlanError(f"{s['id']}: stills are not approved; review them, then "
                            f"`set <project> {s['id']} stills_approved=true`")
    run = _run_settings(plan, video_model=model, video_resolution=resolution)
    per_second = video_price_per_second(run, run["video_model"])
    per_clip = per_second * run["costs"]["video_seconds_estimate"]
    _check_budget(plan, per_clip * len(scenes),
                  f"{len(scenes)} clip(s) with {run['video_model']} at {run['video_resolution']}", yes)

    backend = get_video_backend(run)
    out_dir = plan.dir("clips")

    def generate(scene):
        images = [plan.path(scene["still_start"])]
        if scene["still_end"]:
            images.append(plan.path(scene["still_end"]))
        out = _next_version(out_dir, scene["id"], ".mp4")
        interaction = backend.generate_video(video_prompt(scene, len(images) == 2), images, out,
                                             aspect_ratio=run["aspect_ratio"],
                                             resolution=run["video_resolution"])
        return out, interaction

    made, errors = [], []
    for scene, result in _run_parallel(scenes, generate, plan.settings["jobs"]):
        if isinstance(result, Exception):
            errors.append(f"{scene['id']}: {result}")
            continue
        out, interaction = result
        seconds = duration(out)
        cost = per_second * seconds
        scene.update(clip=plan.rel(out), interaction_id=interaction, clip_approved=False,
                     use={"in": 0.0, "length": None})
        plan.record("clip", scene["id"], cost, f"{plan.rel(out)} ({seconds:.1f}s) {run['video_model']} "
                    f"{run['video_resolution']} id={interaction}")
        made.append({"scene": scene["id"], "path": out, "seconds": seconds, "interaction_id": interaction})
    plan.save()
    if errors:
        raise PlanError("some clips failed:\n" + "\n".join(errors))
    return made
