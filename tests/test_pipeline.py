"""End-to-end run with the free placeholder backend (no network, no cost)."""

import json
import subprocess

from conftest import SCENE_COLORS, run_cli


def _ok(proc):
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return proc


def _video_seconds(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out)


def test_full_pipeline_with_placeholder_backend(tmp_path, source_video, character_sheet):
    project = tmp_path / "proj"
    _ok(run_cli("init", project, "--video", source_video, "--character", character_sheet,
                "--backend", "placeholder", "--budget", "1"))

    out = _ok(run_cli("analyze", project)).stdout
    plan = json.loads((project / "plan.json").read_text())
    starts = [s["start"] for s in plan["scenes"]]
    assert len(plan["scenes"]) == len(SCENE_COLORS), out
    assert abs(starts[1] - 2.0) < 0.05 and abs(starts[2] - 3.5) < 0.05
    assert (project / "analysis" / "overview.png").exists()

    # Stills refuse to run before the scenes are described.
    assert run_cli("stills", project).returncode == 1

    for sid, caption in (("s01", "One"), ("s02", "Two"), ("s03", "Three")):
        _ok(run_cli("set", project, sid, "start_pose=standing", "motion=waves",
                    f'captions=[{{"text": "{caption}", "y": 0.8}}]'))
    _ok(run_cli("set", project, "s03", "end_pose=arms raised"))
    _ok(run_cli("stills", project))
    plan = json.loads((project / "plan.json").read_text())
    assert plan["scenes"][2]["still_end"]

    # Animation is gated on approval.
    assert run_cli("animate", project).returncode == 1
    for sid in ("s01", "s02", "s03"):
        _ok(run_cli("set", project, sid, "stills_approved=true"))
    _ok(run_cli("animate", project))
    _ok(run_cli("set", project, "s03", "use.length=1.25"))   # stretched 2x on assembly
    _ok(run_cli("qc", project))
    assert (project / "review" / "qc_s03.png").exists()

    _ok(run_cli("assemble", project))
    final = project / "final.mp4"
    assert abs(_video_seconds(final) - 6.0) < 0.05
    streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                              "-of", "csv=p=0", str(final)], capture_output=True, text=True).stdout
    assert "audio" in streams

    status = _ok(run_cli("status", project)).stdout
    assert "spent $0.00" in status


def test_paid_steps_need_confirmation(tmp_path, source_video, character_sheet):
    project = tmp_path / "paid"
    _ok(run_cli("init", project, "--video", source_video, "--character", character_sheet, "--budget", "0.5"))
    _ok(run_cli("analyze", project))
    _ok(run_cli("set", project, "s01", "start_pose=standing"))
    proc = run_cli("stills", project, "--scene", "s01")
    assert proc.returncode == 2 and "--yes" in proc.stderr
    # Over budget even with --yes: 3 scenes x $0.14 fits, but clips would not.
    _ok(run_cli("set", project, "settings", "budget_usd=0.1"))
    proc = run_cli("stills", project, "--scene", "s01", "--yes")
    assert proc.returncode == 1 and "budget" in proc.stderr


def test_import_clip_and_fill_missing(tmp_path, source_video, character_sheet):
    project = tmp_path / "imp"
    _ok(run_cli("init", project, "--video", source_video, "--character", character_sheet))
    _ok(run_cli("analyze", project))
    assert run_cli("assemble", project).returncode == 1          # no clips yet
    _ok(run_cli("import-clip", project, "s02", source_video, "--use-in", "0.5", "--approve"))
    _ok(run_cli("assemble", project, "--fill-missing", "original"))
    assert abs(_video_seconds(project / "final.mp4") - 6.0) < 0.05


def test_model_override_changes_estimate_for_one_run(tmp_path, source_video, character_sheet):
    project = tmp_path / "models"
    _ok(run_cli("init", project, "--video", source_video, "--character", character_sheet))
    _ok(run_cli("analyze", project))
    _ok(run_cli("set", project, "s01", "start_pose=standing"))
    pro = run_cli("stills", project, "--scene", "s01")
    lite = run_cli("stills", project, "--scene", "s01", "--model", "gemini-3.1-flash-lite-image", "--size", "1K")
    assert pro.returncode == lite.returncode == 2
    assert "~$0.13" in pro.stderr and "gemini-3-pro-image" in pro.stderr
    assert "~$0.03" in lite.stderr and "gemini-3.1-flash-lite-image" in lite.stderr
    bad = run_cli("stills", project, "--scene", "s01", "--model", "gemini-3.1-flash-lite-image")
    assert bad.returncode == 1 and "image_size" in bad.stderr      # lite has no 2K
    plan = json.loads((project / "plan.json").read_text())
    assert plan["settings"]["image_model"] == "gemini-3-pro-image"  # overrides are per run
    listing = _ok(run_cli("models", project)).stdout
    assert "gemini-nano-banana-2.1" in listing and "One full pass" in listing


def test_second_session_gets_project_in_use_error(tmp_path, source_video, character_sheet):
    import sys
    import time

    from conftest import SCRIPTS
    project = tmp_path / "shared"
    _ok(run_cli("init", project, "--video", source_video, "--character", character_sheet))
    # Another session holding the project, e.g. a long `animate` run.
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys, time; sys.path.insert(0, sys.argv[1]); from vremake.lock import project_lock\n"
         "with project_lock(sys.argv[2], 'animate'):\n    print('locked', flush=True); time.sleep(30)",
         str(SCRIPTS), str(project)], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        busy = run_cli("analyze", project)
        assert busy.returncode == 1
        assert "in use" in busy.stderr and str(holder.pid) in busy.stderr and "animate" in busy.stderr
        assert run_cli("status", project).returncode == 0          # read-only commands still work
    finally:
        holder.kill()
        holder.wait()
    time.sleep(0.1)
    _ok(run_cli("analyze", project))                                # lock is gone with the process
