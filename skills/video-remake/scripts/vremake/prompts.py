"""Prompt builders. Everything the models are told comes from plan.json."""

from __future__ import annotations

BASE_INVARIANTS = [
    "the character keeps exactly the design, outfit, colors and art style of the image",
    "the set, props and lighting stay the same",
]


def still_prompt(plan_data: dict, scene: dict, which: str, labels: list[str], has_pose_ref: bool) -> str:
    character = plan_data["character"]
    style = plan_data["style"]["prompt"]
    pose = scene["start_pose"] if which == "start" else scene["end_pose"]
    pose = pose or scene["description"]
    lines = ["Create ONE frame of an animated remake of a video scene.", "", "Reference images, in order:"]
    lines += [f"{i}. {label}" for i, label in enumerate(labels, 1)]
    notes = f" {character['notes']}" if character["notes"] else ""
    lines += ["", "Character: draw exactly the character from the character sheet - same face, body "
                  f"proportions, outfit, colors and art style.{notes}"]
    lines.append(f"Pose and framing: {pose}")
    if has_pose_ref:
        lines.append("Match the body pose, camera angle, framing and props of the pose reference as closely "
                     "as possible, but redraw everything in the character's art style. Do not copy the person, "
                     "clothing or background of the pose reference.")
    if scene["props"]:
        lines.append(f"Props and set: {scene['props']}")
    if scene["expression"]:
        hint = " (see the expression sheet)" if character.get("expressions") else ""
        lines.append(f"Facial expression: {scene['expression']}{hint}")
    if style:
        lines.append(f"Style and setting: {style}")
    if which == "end":
        lines.append("This is the LAST frame of the scene. Keep the character, set, lighting and camera identical "
                     "to this scene's first frame; only the pose changes.")
    lines.append("Rules: no text, captions, logos or watermarks.")
    return "\n".join(lines)


def video_prompt(scene: dict, has_end_frame: bool) -> str:
    length = scene["end"] - scene["start"]
    target = "the first image toward the second image (first and last frame)" if has_end_frame else "this image"
    lines = [f"Animate {target} as one continuous shot of a video remake.",
             f"Motion: {scene['motion'] or scene['description']}",
             f"The main action should take about {length:.1f} seconds.",
             f"Camera: {scene['camera']}.",
             "Rules that must hold in every single frame:"]
    lines += [f"- {rule}" for rule in [*scene["invariants"], *BASE_INVARIANTS]]
    lines += ["No cuts, no text, no captions, no logos.",
              "Silent: no music, no sound effects, no dialogue."]
    return "\n".join(lines)
