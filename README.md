# video-remake

Remake a reference video scene by scene with your own character.

Give it a video and a character sheet. It splits the video into scenes, generates a
consistent still of your character for each one, animates the stills, and assembles a
captioned video with the original audio, timed to the original frame by frame.

It ships as a **Claude Code plugin/skill**: Claude reads the frame sheets, describes each
scene, writes the prompts and reviews the results. Python scripts do everything
deterministic: scene detection, timing, captions, API calls and assembly. Every step can
also be run by hand from the command line.

```
reference.mp4 ─► analyze ─► describe (Claude) ─► stills ─► animate ─► qc ─► assemble ─► final.mp4
character.png ───────────────────────────────────┘   ▲ you approve   ▲ you approve
```

## Install

Requirements: `ffmpeg`, Python 3.10+, and [uv](https://docs.astral.sh/uv/) (recommended).

**As a Claude Code plugin**

```
/plugin marketplace add vivekkundariya/video-remake
/plugin install video-remake@video-remake
```

**As a plain skill:** copy `skills/video-remake` to `~/.claude/skills/video-remake`.

**API key** (default backend, Google Gemini): create one at
https://aistudio.google.com/apikey, enable billing for video, then `export GEMINI_API_KEY=...`.

## Use it with Claude

> Remake `reel.mp4` with the character in `turnaround.png`, using the faces in `expressions.png`.

Claude runs the pipeline, shows you the scene breakdown, asks before every paid step,
and shows stills and clips for approval.

## Use it from the command line

```bash
remake() { uv run skills/video-remake/scripts/remake.py "$@"; }   # works in bash and zsh
remake init myproj --video reel.mp4 --character turnaround.png --expressions faces.png --budget 10
remake analyze myproj                       # scenes + frame sheets in myproj/analysis/
remake set myproj s01 start_pose="hanging from the bar, front view" motion="..." \
      'captions=[{"text": "Dead hang", "y": 0.56}]'
remake stills myproj --yes                  # review myproj/review/stills.png
remake set myproj s01 stills_approved=true
remake animate myproj --yes
remake qc myproj                            # original vs remake, side by side
remake set myproj s08 use.in=0 use.length=5 # use the first 5 s, slowed to fit
remake assemble myproj                      # myproj/final.mp4
remake status myproj
```

Try the full flow for free with `--backend placeholder` on `init`. It makes
posterized stills and still-image clips instead of calling an API.

## Cost

With the Gemini backend, stills cost $0.03–0.13 depending on the model, and clips about
$1 each (`gemini-omni-1.1-flash`, ~$0.10/s at 720p; it is the only Gemini video model).
An 8-scene reel is about $8.50–9.50 per pass, and clips are ~90% of that.
`remake.py models PROJECT` prints the price table and estimates a full pass for each image model,
and [reference/models.md](skills/video-remake/reference/models.md) explains how to choose.
Paid commands print an estimate and do nothing without `--yes`, and `settings.budget_usd` is a
hard cap. Prices live in `scripts/vremake/pricing.py`; update them when Google's pricing changes.

## Backends

`skills/video-remake/scripts/vremake/backends/` has `gemini` (Gemini 3 Pro Image +
Gemini Omni Flash) and `placeholder` (offline). A backend implements two methods:

```python
generate_image(prompt, images, out, *, aspect_ratio, size, pose_ref=None) -> None
generate_video(prompt, images, out, *, aspect_ratio, resolution) -> str | None   # 1 image = first frame, 2 = first+last
```

Register it in `backends/__init__.py`. Motion-transfer tools (driven by the original clip)
are the most wanted addition. Until then, `remake.py import-clip` brings in clips made elsewhere.

## Responsible use

Only remake videos you have the rights to use. The original's audio and caption text are
reused by default (`settings.audio`), and reposting someone else's content is usually not
allowed. Don't use it to put real people in situations they didn't consent to. Providers
may reject inputs that show real people; set `settings.pose_reference` to `none` if that
happens.

## Development

```bash
uv run --group dev pytest       # runs offline with the placeholder backend
uv run --group dev ruff check .
```

See [CONTRIBUTING.md](CONTRIBUTING.md). The prompting lessons the skill relies on are in
[skills/video-remake/reference/lessons.md](skills/video-remake/reference/lessons.md).

## License

MIT
