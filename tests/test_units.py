from fractions import Fraction

import pytest
from PIL import Image
from vremake.assemble import clip_window, frame_span
from vremake.captions import render_overlay
from vremake.media import pick_cuts, sample_times
from vremake.plan import DEFAULT_SETTINGS, Plan, PlanError, assign, new_scene, parse_assignment
from vremake.prompts import still_prompt, video_prompt


def test_pick_cuts_keeps_strongest_frame_of_each_cut():
    scores = [(0.0, 0.0), (1.0, 0.01), (2.0, 0.28), (2.033, 0.11), (3.0, 0.02),
              (4.5, 0.42), (4.533, 0.3), (5.9, 0.5)]
    # 5.9 is too close to the end (6.0) to be its own scene
    assert pick_cuts(scores, total=6.0, threshold=0.2, min_scene=1.0) == [2.0, 4.5]


def test_pick_cuts_ignores_noise_below_threshold():
    assert pick_cuts([(1.0, 0.05), (2.0, 0.1)], total=5, threshold=0.2, min_scene=0.5) == []


def test_sample_times_stays_inside_scene():
    times = sample_times(2.0, 4.0, 5, fps=30)
    assert times[0] == 2.0 and times[-1] < 4.0 and len(times) == 5


def test_frame_span_has_no_cumulative_drift():
    fps = Fraction(30)
    bounds = [0, 3.367, 6.133, 9.9, 39.333]
    scenes = [{"start": a, "end": b} for a, b in zip(bounds, bounds[1:])]
    assert sum(frame_span(s, fps) for s in scenes) == round(39.333 * 30)


def test_clip_window_defaults_to_scene_length_and_clamps():
    scene = new_scene(start=0, end=4.0)
    assert clip_window(scene, 10.0) == (0.0, 4.0)
    scene["use"] = {"in": 8.0, "length": 5.0}
    assert clip_window(scene, 10.0) == (8.0, 2.0)


def test_parse_and_assign():
    scene = new_scene(id="s01")
    assign(scene, *parse_assignment("use.in=1.5"))
    assign(scene, *parse_assignment('captions=[{"text": "Hi", "y": 0.5}]'))
    assign(scene, *parse_assignment("motion=jumps up, then lowers slowly"))
    assert scene["use"]["in"] == 1.5
    assert scene["captions"][0]["text"] == "Hi"
    assert scene["motion"] == "jumps up, then lowers slowly"
    with pytest.raises(PlanError):
        assign(scene, "no_such_field", 1)


def test_plan_roundtrip_fills_new_defaults(tmp_path):
    plan = Plan.create(tmp_path, {"scenes": [{"id": "s01", "start": 0, "end": 1}]})
    raw = plan.data
    del raw["settings"]["jobs"]
    plan.save()
    loaded = Plan.load(tmp_path)
    assert loaded.settings["jobs"] == DEFAULT_SETTINGS["jobs"]
    assert loaded.scene("s01")["use"] == {"in": 0.0, "length": None}


def test_caption_overlay_draws_pill_with_style_colors(tmp_path):
    style = {**DEFAULT_SETTINGS["caption_style"], "bg": "#00FF00", "fg": "#FF0000"}
    out = render_overlay([{"text": "Dead hang", "y": 0.5}], style, 360, 640, tmp_path / "c.png")
    im = Image.open(out).convert("RGBA")
    assert im.getpixel((5, 5))[3] == 0                      # transparent outside the pill
    row = [im.getpixel((x, 320)) for x in range(360)]
    assert (0, 255, 0, 255) in row                          # pill background
    assert any(p[0] > 200 and p[1] < 60 and p[3] == 255 for p in row)   # red text


def test_prompts_include_scene_fields():
    plan_data = {"character": {"sheet": "c.png", "expressions": "e.png", "notes": "wristband on right wrist"},
                 "style": {"prompt": "flat cartoon", "refs": []}}
    scene = new_scene(id="s01", start=0, end=4, start_pose="hanging from the bar", motion="pulls up",
                      expression="focused", invariants=["hands never leave the bar"])
    still = still_prompt(plan_data, scene, "start", ["character sheet", "expression sheet"], True)
    assert "hanging from the bar" in still and "wristband" in still and "pose reference" in still
    video = video_prompt(scene, has_end_frame=True)
    assert "first and last frame" in video and "hands never leave the bar" in video and "4.0 seconds" in video


def _settings(**overrides):
    return {**DEFAULT_SETTINGS, **overrides}


def test_image_price_uses_model_table_and_rejects_unsupported_size():
    from vremake.pricing import image_price
    assert image_price(_settings(), "gemini-nano-banana-2.1", "2K") == 0.0504
    assert image_price(_settings(), "gemini-3-pro-image", "4K") == 0.24
    with pytest.raises(PlanError, match="1K"):
        image_price(_settings(), "gemini-3.1-flash-lite-image", "2K")


def test_prices_fall_back_to_settings_and_placeholder_is_free():
    from vremake.pricing import image_price, video_price_per_second
    assert image_price(_settings(), "some-new-model", "2K") == DEFAULT_SETTINGS["costs"]["image_usd"]
    assert video_price_per_second(_settings(), "gemini-omni-1.1-flash") == 0.10
    free = _settings(image_backend="placeholder", video_backend="placeholder")
    assert image_price(free, "gemini-3-pro-image", "2K") == 0.0
    assert video_price_per_second(free, "gemini-omni-1.1-flash") == 0.0
