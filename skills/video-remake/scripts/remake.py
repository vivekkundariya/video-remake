#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["google-genai>=1.0", "pillow>=10.1"]
# ///
"""video-remake: remake a reference video scene by scene with your own character.

Typical flow (each step updates <project>/plan.json):

  remake.py init PROJECT --video ref.mp4 --character sheet.png [--expressions faces.png]
  remake.py analyze PROJECT              # split into scenes, write frame sheets
  (describe each scene in plan.json: start_pose, motion, captions, ...)
  remake.py stills PROJECT [--yes]       # start/end stills per scene
  remake.py set PROJECT s01 stills_approved=true
  remake.py animate PROJECT --yes        # one clip per scene
  remake.py qc PROJECT                   # original vs remake frame sheets
  remake.py assemble PROJECT             # final.mp4
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from vremake.analyze import analyze  # noqa: E402
from vremake.assemble import assemble  # noqa: E402
from vremake.backends import BackendError  # noqa: E402
from vremake.generate import NeedsConfirmation, make_clips, make_stills  # noqa: E402
from vremake.lock import project_lock  # noqa: E402
from vremake.media import MediaError, probe, require_ffmpeg  # noqa: E402
from vremake.plan import Plan, PlanError, assign, parse_assignment  # noqa: E402
from vremake.pricing import CHECKED, IMAGE_PRICES, VIDEO_PRICES  # noqa: E402
from vremake.qc import qc  # noqa: E402

PLAN_SECTIONS = ("settings", "style", "character")
# Commands that write to the project take its lock; status/models/color only read.
WRITES_PROJECT = {"init", "analyze", "stills", "animate", "qc", "assemble", "set", "import-clip"}


def _copy_input(src: str, dest_dir: Path, name: str) -> str:
    path = Path(src).expanduser()
    if not path.is_file():
        raise PlanError(f"input not found: {src}")
    dest = dest_dir / f"{name}{path.suffix.lower()}"
    shutil.copy2(path, dest)
    return dest.relative_to(dest_dir.parent).as_posix()


def cmd_init(args):
    root = Path(args.project)
    inputs = root / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    video = _copy_input(args.video, inputs, "source")
    info = probe(root / video)
    character = {"sheet": _copy_input(args.character, inputs, "character"),
                 "expressions": _copy_input(args.expressions, inputs, "expressions") if args.expressions else None,
                 "notes": args.notes or ""}
    refs = [_copy_input(r, inputs, f"style_{i}") for i, r in enumerate(args.style_ref or [], 1)]
    settings = {"aspect_ratio": "9:16" if info["height"] > info["width"] else "16:9",
                "budget_usd": args.budget}
    if args.backend:
        settings.update(image_backend=args.backend, video_backend=args.backend)
    plan = Plan.create(root, {"source": {"video": video, **info}, "character": character,
                              "style": {"prompt": args.style or "", "refs": refs}, "settings": settings})
    print(f"created {plan.root / 'plan.json'}: {info['width']}x{info['height']} @ {info['fps']} fps, "
          f"{info['duration']:.2f}s, audio={'yes' if info['has_audio'] else 'no'}")


def cmd_analyze(args):
    plan = Plan.load(args.project)
    cuts = [float(c) for c in args.cuts.split(",")] if args.cuts else None
    scenes = analyze(plan, threshold=args.threshold, min_scene=args.min_scene, cuts=cuts, force=args.force)
    for s in scenes:
        print(f"{s['id']}  {s['start']:7.2f} - {s['end']:7.2f}  ({s['end'] - s['start']:.2f}s)  {s['frames']['sheet']}")
    print(f"overview: {plan.root / 'analysis/overview.png'}")


def cmd_stills(args):
    plan = Plan.load(args.project)
    made = make_stills(plan, args.scene, force=args.force, yes=args.yes, model=args.model, size=args.size)
    for m in made:
        print(f"{m['scene']} {m['which']}: {m['path']}")
    if made:
        print(f"review sheet: {plan.root / 'review/stills.png'}   spent so far: ${plan.spent:.2f}")
    else:
        print("nothing to do (use --force to regenerate)")


def cmd_animate(args):
    plan = Plan.load(args.project)
    made = make_clips(plan, args.scene, force=args.force, yes=args.yes, skip_approval=args.skip_approval,
                      model=args.model, resolution=args.resolution)
    for m in made:
        print(f"{m['scene']}: {m['path']} ({m['seconds']:.1f}s) interaction_id={m['interaction_id']}")
    print(f"spent so far: ${plan.spent:.2f} of ${plan.settings['budget_usd']:.2f}" if made
          else "nothing to do (use --force to regenerate)")


def cmd_qc(args):
    plan = Plan.load(args.project)
    for sheet in qc(plan, args.scene, full_clip=args.full):
        print(sheet)


def cmd_assemble(args):
    plan = Plan.load(args.project)
    out = assemble(plan, Path(args.output) if args.output else None, fill_missing=args.fill_missing)
    print(f"wrote {out}")


def cmd_status(args):
    plan = Plan.load(args.project)
    src = plan.data["source"]
    print(f"{plan.root}  source {src.get('duration', 0):.2f}s  backends "
          f"{plan.settings['image_backend']}/{plan.settings['video_backend']}  "
          f"spent ${plan.spent:.2f} of ${plan.settings['budget_usd']:.2f}")
    print(f"{'scene':6} {'time':>15}  {'described':9} {'stills':8} {'clip':8} caption")
    for s in plan.scenes:
        stills = ("approved" if s["stills_approved"] else "ready") if s["still_start"] else "-"
        clip = ("approved" if s["clip_approved"] else "ready") if s["clip"] else "-"
        described = "yes" if (s["start_pose"] or s["description"]) and s["motion"] else "-"
        caption = " | ".join(c["text"].replace("\n", " ") for c in s["captions"])
        print(f"{s['id']:6} {s['start']:6.2f}-{s['end']:6.2f}s  {described:9} {stills:8} {clip:8} {caption}")


def cmd_set(args):
    plan = Plan.load(args.project)
    target = plan.data[args.target] if args.target in PLAN_SECTIONS else plan.scene(args.target)
    for item in args.assignments:
        key, value = parse_assignment(item)
        assign(target, key, value)
        print(f"{args.target}.{key} = {value!r}")
    plan.save()


def cmd_import_clip(args):
    plan = Plan.load(args.project)
    scene = plan.scene(args.scene)
    src = Path(args.clip).expanduser()
    if not src.is_file():
        raise PlanError(f"clip not found: {src}")
    dest = plan.dir("clips") / f"{scene['id']}_imported{src.suffix.lower()}"
    shutil.copy2(src, dest)
    scene.update(clip=plan.rel(dest), interaction_id=None, clip_approved=args.approve,
                 use={"in": args.use_in, "length": args.use_length})
    plan.save()
    print(f"{scene['id']}: using {dest}")


def cmd_models(args):
    plan = Plan.load(args.project) if args.project else None
    print(f"Image models, USD per still (list prices checked {CHECKED}):")
    sizes = ["0.5K", "1K", "2K", "4K"]
    print(f"  {'model':30}" + "".join(f"{s:>8}" for s in sizes))
    for model, prices in IMAGE_PRICES.items():
        print(f"  {model:30}" + "".join(f"{prices[s]:>8.3f}" if s in prices else f"{'-':>8}" for s in sizes))
    print("Video models, USD per second (720p rate; lower resolutions cost no more):")
    for model, price in VIDEO_PRICES.items():
        print(f"  {model:30}{price:>8.3f}   (~${price * 10:.2f} per 10 s clip)")
    if plan:
        st = plan.settings
        n = len(plan.scenes)
        ends = sum(1 for s in plan.scenes if s["end_pose"])
        print(f"\nThis project: {st['image_model']} at {st['image_size']}, {st['video_model']} at "
              f"{st['video_resolution']}; {n} scenes ({ends} with end stills). One full pass with no retries:")
        for model, prices in IMAGE_PRICES.items():
            size = st["image_size"] if st["image_size"] in prices else next(iter(prices))
            stills = prices[size] * (n + ends)
            clips = VIDEO_PRICES.get(st["video_model"], 0.10) * st["costs"]["video_seconds_estimate"] * n
            print(f"  stills {model:28} {size:>4}: ${stills:6.2f} + clips ${clips:5.2f} = ${stills + clips:6.2f}")


def cmd_color(args):
    from PIL import Image
    im = Image.open(args.image).convert("RGB")
    r = args.radius
    pixels = [im.getpixel((x, y)) for x in range(args.x - r, args.x + r + 1)
              for y in range(args.y - r, args.y + r + 1) if 0 <= x < im.width and 0 <= y < im.height]
    median = [sorted(p[i] for p in pixels)[len(pixels) // 2] for i in range(3)]
    print("#{:02X}{:02X}{:02X}".format(*median))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="remake.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="create a project from a reference video and character sheet")
    s.add_argument("project")
    s.add_argument("--video", required=True)
    s.add_argument("--character", required=True, help="character sheet / turnaround image")
    s.add_argument("--expressions", help="expression sheet image")
    s.add_argument("--style-ref", action="append", help="style/setting reference image (repeatable)")
    s.add_argument("--style", help="style and setting description used in every prompt")
    s.add_argument("--notes", help="extra character notes (e.g. 'always wears a striped wristband on the right wrist')")
    s.add_argument("--budget", type=float, default=10.0, help="max USD to spend (default 10)")
    s.add_argument("--backend", choices=["gemini", "placeholder"], help="image+video backend (default gemini)")
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("analyze", help="split into scenes and write frame sheets")
    s.add_argument("project")
    s.add_argument("--threshold", type=float, default=0.2,
                   help="scene-change sensitivity 0..1 (lower = more cuts, default 0.2)")
    s.add_argument("--min-scene", type=float, default=1.0, help="minimum scene length in seconds")
    s.add_argument("--cuts", help="explicit cut times in seconds, comma separated (skips detection)")
    s.add_argument("--force", action="store_true", help="re-split even if scenes already have work")
    s.set_defaults(fn=cmd_analyze)

    for name, fn, helptext in (("stills", cmd_stills, "generate start/end stills (paid)"),
                               ("animate", cmd_animate, "generate one clip per scene (paid)")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("project")
        s.add_argument("--scene", action="append", help="limit to scene id (repeatable)")
        s.add_argument("--force", action="store_true", help="regenerate even if an asset exists")
        s.add_argument("--yes", action="store_true", help="confirm the estimated spend")
        s.add_argument("--model", help="model for this run only (default: settings); see reference/models.md")
        if name == "stills":
            s.add_argument("--size", choices=["0.5K", "1K", "2K", "4K"], help="image size for this run only")
        else:
            s.add_argument("--resolution", choices=["360p", "720p", "1080p", "4k"],
                           help="video resolution for this run only")
            s.add_argument("--skip-approval", action="store_true", help="animate stills that are not approved")
        s.set_defaults(fn=fn)

    s = sub.add_parser("qc", help="original-vs-remake frame sheets")
    s.add_argument("project")
    s.add_argument("--scene", action="append")
    s.add_argument("--full", action="store_true", help="show the whole clip (to choose use.in/use.length)")
    s.set_defaults(fn=cmd_qc)

    s = sub.add_parser("assemble", help="build the final video")
    s.add_argument("project")
    s.add_argument("-o", "--output")
    s.add_argument("--fill-missing", choices=["original"], help="use original footage for scenes without a clip")
    s.set_defaults(fn=cmd_assemble)

    s = sub.add_parser("status", help="show scenes, progress and spend")
    s.add_argument("project")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("set", help="set fields: set PROJECT s03 motion='...' use.in=1.5 | set PROJECT settings jobs=2")
    s.add_argument("project")
    s.add_argument("target", help=f"scene id or one of: {', '.join(PLAN_SECTIONS)}")
    s.add_argument("assignments", nargs="+", metavar="key=value", help="value is parsed as JSON when possible")
    s.set_defaults(fn=cmd_set)

    s = sub.add_parser("import-clip", help="use an existing clip (e.g. from another tool) for a scene")
    s.add_argument("project")
    s.add_argument("scene")
    s.add_argument("clip")
    s.add_argument("--use-in", type=float, default=0.0)
    s.add_argument("--use-length", type=float)
    s.add_argument("--approve", action="store_true")
    s.set_defaults(fn=cmd_import_clip)

    s = sub.add_parser("models", help="list models and prices; with a project, estimate a full pass")
    s.add_argument("project", nargs="?")
    s.set_defaults(fn=cmd_models)

    s = sub.add_parser("color", help="print the hex colour around a pixel (for caption styles)")
    s.add_argument("image")
    s.add_argument("x", type=int)
    s.add_argument("y", type=int)
    s.add_argument("--radius", type=int, default=2)
    s.set_defaults(fn=cmd_color)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command not in ("color", "models"):
            require_ffmpeg()
        if args.command in WRITES_PROJECT:
            if args.command == "init":
                Path(args.project).mkdir(parents=True, exist_ok=True)
            with project_lock(args.project, args.command):
                args.fn(args)
        else:
            args.fn(args)
    except NeedsConfirmation as exc:
        print(exc, file=sys.stderr)
        return 2
    except (PlanError, MediaError, BackendError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
