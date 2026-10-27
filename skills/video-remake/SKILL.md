---
name: video-remake
description: Remake a reference video scene by scene with the user's own character. Use when the user has a video (a reel, tutorial, ad, exercise demo) plus a character sheet or turnaround and wants "the same video" in animated/cartoon form, wants to recreate or restyle a video with a different character, or asks to split a video into scenes and regenerate each one. Analyzes the source, generates consistent stills, animates them, and assembles a captioned video with the original audio.
---

# video-remake

You run a five-step pipeline. Scripts do the deterministic work (cutting, timing,
captions, API calls); **you** do the parts that need eyes and judgment: reading the
frame sheets, describing each scene, writing prompts, and judging the output.

Everything lives in one project folder whose `plan.json` is the single source of truth.
Run every command as:

```bash
uv run <skill-dir>/scripts/remake.py <command> <project> ...
```

`<skill-dir>` is this skill's base directory. `uv` installs the Python dependencies on
first run. Without uv: `pip install google-genai pillow`, then `python3 <skill-dir>/scripts/remake.py`.

## Before you start

- `ffmpeg` and `ffprobe` must be on PATH.
- The default backend is Google Gemini and needs `GEMINI_API_KEY`
  (https://aistudio.google.com/apikey, billing enabled for video). Never print the key.
- **Paid steps** (`stills`, `animate`) exit with code 2 and print the estimated cost
  unless `--yes` is passed. Show the user that estimate and pass `--yes` only after they
  agree. Never loop retries; a regeneration is a new decision for the user.
- `--backend placeholder` on `init` runs the whole pipeline free and offline, which is
  useful for a dry run or for demonstrating the flow.
- **One session per project at a time.** Commands that change a project lock it. If you get
  `project ... is in use by another remake.py (pid N, `animate`, ...)`, another session is
  working on it: tell the user and wait, or work on a different project. Never delete
  `.remake.lock`; the lock is released when that process exits. `status` and `models` always work.

## Choosing models (cost)

Read `reference/models.md` before the first paid step. `remake.py models PROJECT` estimates
a full pass for each image model. The short version:

- **Clips are ~90% of the cost** (~$1 each; `gemini-omni-1.1-flash` is the only video model).
  Save money by avoiding clip re-rolls, not by buying cheaper stills.
- Make stills with `gemini-nano-banana-2.1` at 2K ($0.05). Move a scene to
  `gemini-3-pro-image` ($0.134) after 2.1 fails on it once, or for the first anchor still.
  Use `gemini-3.1-flash-lite-image` ($0.03, 1K) only for throwaway pose drafts.
- Override models for one run with `--model`, `--size` (stills) or `--resolution` (animate).
  When you show the user an estimate, name the model it assumes.

## 1. Init and analyze

```bash
remake.py init PROJECT --video ref.mp4 --character sheet.png \
  [--expressions faces.png] [--style-ref scene.png] \
  [--style "flat 2D cartoon, dark gym, warm spotlight"] [--notes "striped wristband on right wrist"] \
  [--budget 10]
remake.py analyze PROJECT
```

`analyze` finds the cuts and writes `analysis/overview.png` (one frame per scene) and
`analysis/<scene>_sheet.png` (8 timestamped frames per scene). If the cuts look wrong,
re-run with `--threshold` (lower = more cuts) or pass exact times: `--cuts 3.33,5.93,9.87`.
Text-only changes (a caption swapping on the same shot) are not cuts. Ask the user if they
expect a split there.

## 2. Describe every scene (you)

Read `overview.png`, then **every** scene sheet. Fill the scene fields in `plan.json`,
either by editing the JSON or with `remake.py set PROJECT s03 key=value ...` (values
are parsed as JSON when possible). See `reference/plan-fields.md` for all fields.

| field | write |
|---|---|
| `description` | one line: what this scene shows |
| `start_pose` | body position, framing and camera angle in the **first** frame |
| `end_pose` | the pose in the **last** frame, if it differs a lot (enables first/last-frame animation) |
| `motion` | the movement, in order, with rough timing ("pulls up in ~1 s, holds 1 s, lowers over 4 s") |
| `props` | equipment and set pieces that must appear (bar, box, band, straps) |
| `expression` | pick from the expression sheet to match the effort |
| `invariants` | things the video model must not break, e.g. `["both hands stay on the bar"]` |
| `captions` | `[{"text": "Dead hang", "y": 0.56}]`: on-screen text and its vertical centre (0 = top, 1 = bottom) |

Match the caption look in `settings.caption_style` (`bg`, `fg`, `font_scale` as a fraction
of the video width). Get exact colours with `remake.py color analysis/s01_first.png X Y`.
Fix obvious typos in the source captions and tell the user.

**Checkpoint:** show the user a short table of scenes, captions and motion, and get their OK.

## 3. Stills (paid, cheap)

```bash
remake.py stills PROJECT            # prints the estimate, exits 2
remake.py stills PROJECT --yes
```

This makes a start still per scene (and an end still where `end_pose` is set), using the
character sheet, the expression sheet, style refs, the first approved still as a style
anchor, and the original frame as a pose guide. Look at `review/stills.png` and each file
yourself. Check that the character matches the sheet, the pose matches the original, the
props are present, and there is no text.

- Approve: `remake.py set PROJECT s01 stills_approved=true`
- Redo one: refine its `start_pose` or `end_pose`, then `remake.py stills PROJECT --scene s04 --force --yes`.
- Approve one strong scene first. Every later still uses it as the style anchor.

**Checkpoint:** the user approves the stills before any clip is made.

## 4. Animate (paid, about $1 per clip)

```bash
remake.py animate PROJECT           # estimate, exits 2
remake.py animate PROJECT --yes
remake.py qc PROJECT [--full]
```

Read every `review/qc_<scene>.png`, which shows the original on the top row and the clip on
the bottom row. Clips come back at the model's own length (often 10 s), so choose which part
to use:

- `remake.py qc PROJECT --scene s08 --full` shows the whole clip.
- `remake.py set PROJECT s08 use.in=0.5 use.length=5` uses 0.5–5.5 s. It is stretched with
  frame interpolation to fill the scene (good for slow-motion moves) or sped up if longer.
- Approve: `remake.py set PROJECT s08 clip_approved=true`

Report flaws honestly: hands leaving a bar, objects vanishing, wrong pose at the peak.
Offer **one** regeneration with stricter `invariants`, and ask before spending.
`remake.py import-clip PROJECT s05 other.mp4` uses a clip made elsewhere, for example by a
motion-transfer tool.

## 5. Assemble (free)

```bash
remake.py assemble PROJECT [--fill-missing original]
```

This writes `PROJECT/final.mp4`. Each scene gets exactly its original frame count, so there is
no drift, plus captions and the original audio (`settings.audio`: `original`, `none` or a file
path). `--fill-missing original` drops in source footage for unfinished scenes as a preview.
Check a few frames of the result before you hand it over.

`remake.py status PROJECT` shows progress and spend at any point.

## What works and what doesn't

Read `reference/lessons.md` before writing prompts. In short:

- Image models drift back to default poses ("hanging from a bar"). An end still made from
  the original's last frame plus first/last-frame animation is the strongest fix. After two
  failed stills, change the approach rather than retrying.
- The video model ignores "silent" and picks its own length. Assembly strips the audio and
  re-times the clip, so don't fight either in prompts.
- Spell out rules that must hold in every frame in `invariants`, not in `motion`.
- For frame-exact motion, a motion-transfer tool driven by the original clip beats any
  prompt. Bring its output in with `import-clip`.
