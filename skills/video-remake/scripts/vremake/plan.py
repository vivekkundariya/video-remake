"""The project plan: a single plan.json that every step reads and updates.

Paths inside the plan are stored relative to the project directory so a project
folder can be moved or shared as a whole.
"""

from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path

PLAN_FILE = "plan.json"
SCHEMA_VERSION = 1

DEFAULT_SETTINGS = {
    "aspect_ratio": "9:16",          # generation aspect ratio: 9:16 or 16:9
    "image_backend": "gemini",       # gemini | placeholder
    "video_backend": "gemini",       # gemini | placeholder
    "image_model": "gemini-3-pro-image",   # see reference/models.md for cheaper options
    "video_model": "gemini-omni-1.1-flash",
    "image_size": "2K",
    "video_resolution": "720p",
    "pose_reference": "frame",       # frame: send the original frame as pose guide | none
    "budget_usd": 10.0,
    "audio": "original",             # original | none | path to an audio file
    "slowmo": "mci",                 # frame interpolation when a clip is stretched: mci | blend | dup
    "jobs": 3,                       # parallel generations
    # Fallback prices for models missing from vremake/pricing.py.
    "costs": {
        "image_usd": 0.14,
        "video_usd_per_second": 0.10,
        "video_seconds_estimate": 10,
    },
    "caption_style": {
        "font": None,                # path to a .ttf/.otf; None = system bold sans
        "font_scale": 0.07,          # font size as a fraction of video width
        "bg": "#FECCCC",
        "fg": "#E4005F",
        "pad_x": 0.03,
        "pad_y": 0.02,
        "radius": 0.025,
        "line_gap": 0.008,
    },
}

SCENE_DEFAULTS = {
    "id": "",
    "start": 0.0,
    "end": 0.0,
    "frames": {},            # first / last / sheet images of the original scene
    # Filled in by the agent after reading the scene sheet:
    "description": "",       # what happens, in plain words
    "start_pose": "",        # pose + framing at the first frame
    "end_pose": "",          # pose at the last frame; enables first/last-frame animation
    "motion": "",            # the movement over the scene, with timing
    "camera": "static locked-off tripod shot",
    "expression": "",
    "props": "",             # equipment / set pieces that must appear
    "invariants": [],        # rules that must hold in every frame
    "captions": [],          # [{"text": "...", "y": 0.36}]  y = vertical centre, 0..1
    # Generated assets:
    "still_start": None,
    "still_end": None,
    "stills_approved": False,
    "clip": None,
    "interaction_id": None,
    "clip_approved": False,
    "use": {"in": 0.0, "length": None},   # window of the clip to use; None = scene length
}


class PlanError(RuntimeError):
    pass


def _merge(defaults: dict, values: dict) -> dict:
    out = copy.deepcopy(defaults)
    for key, value in values.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def new_scene(**values) -> dict:
    return _merge(SCENE_DEFAULTS, values)


class Plan:
    def __init__(self, root: Path, data: dict):
        self.root = Path(root).resolve()
        self.data = data

    # -- persistence -----------------------------------------------------------------

    @classmethod
    def create(cls, root: Path, data: dict) -> Plan:
        root = Path(root)
        if (root / PLAN_FILE).exists():
            raise PlanError(f"{root / PLAN_FILE} already exists")
        root.mkdir(parents=True, exist_ok=True)
        base = {
            "version": SCHEMA_VERSION,
            "created": _now(),
            "source": {},
            "character": {"sheet": None, "expressions": None, "notes": ""},
            "style": {"prompt": "", "refs": []},
            "settings": copy.deepcopy(DEFAULT_SETTINGS),
            "spent_usd": 0.0,
            "log": [],
            "scenes": [],
        }
        plan = cls(root, _merge(base, data))
        plan.save()
        return plan

    @classmethod
    def load(cls, root: Path) -> Plan:
        path = Path(root) / PLAN_FILE
        if not path.exists():
            raise PlanError(f"no {PLAN_FILE} in {root}; run `remake.py init` first")
        data = json.loads(path.read_text())
        if data.get("version") != SCHEMA_VERSION:
            raise PlanError(f"unsupported plan version {data.get('version')}")
        data["settings"] = _merge(DEFAULT_SETTINGS, data.get("settings", {}))
        data["scenes"] = [new_scene(**s) for s in data.get("scenes", [])]
        return cls(root, data)

    def save(self) -> None:
        path = self.root / PLAN_FILE
        tmp = path.with_name(f"{PLAN_FILE}.{os.getpid()}.tmp")   # unique per process
        tmp.write_text(json.dumps(self.data, indent=2) + "\n")
        tmp.replace(path)

    # -- paths -----------------------------------------------------------------------

    def path(self, rel: str | None) -> Path | None:
        return None if rel is None else self.root / rel

    def rel(self, path: Path) -> str:
        return Path(path).resolve().relative_to(self.root).as_posix()

    def dir(self, name: str) -> Path:
        d = self.root / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    # -- accessors -------------------------------------------------------------------

    @property
    def settings(self) -> dict:
        return self.data["settings"]

    @property
    def scenes(self) -> list[dict]:
        return self.data["scenes"]

    def scene(self, scene_id: str) -> dict:
        for s in self.scenes:
            if s["id"] == scene_id:
                return s
        raise PlanError(f"unknown scene {scene_id!r}; known: {', '.join(s['id'] for s in self.scenes)}")

    def select(self, ids: list[str] | None) -> list[dict]:
        return [self.scene(i) for i in ids] if ids else list(self.scenes)

    # -- spending --------------------------------------------------------------------

    @property
    def spent(self) -> float:
        return float(self.data.get("spent_usd", 0.0))

    def remaining(self) -> float:
        return float(self.settings["budget_usd"]) - self.spent

    def record(self, kind: str, scene_id: str | None, cost: float, detail: str = "") -> None:
        self.data["spent_usd"] = round(self.spent + cost, 4)
        self.data["log"].append(
            {"time": _now(), "kind": kind, "scene": scene_id, "cost_usd": round(cost, 4), "detail": detail})


def parse_assignment(text: str):
    """Parse `key=value` where value is JSON if it parses, else a plain string."""
    if "=" not in text:
        raise PlanError(f"expected key=value, got {text!r}")
    key, raw = text.split("=", 1)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw
    return key.strip(), value


def assign(target: dict, dotted_key: str, value) -> None:
    """Set a (possibly dotted) key, e.g. `use.in=1.5`."""
    parts = dotted_key.split(".")
    node = target
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            raise PlanError(f"{dotted_key!r}: {part!r} is not an object")
        node = node[part]
    if parts[-1] not in node:
        raise PlanError(f"unknown field {dotted_key!r}")
    node[parts[-1]] = value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
