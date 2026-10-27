# plan.json reference

Paths are relative to the project folder. `.remake.lock` in the same folder is the
one-writer-at-a-time lock (see SKILL.md); leave it alone.

## Top level

| key | meaning |
|---|---|
| `source` | `video`, `width`, `height`, `fps` (fraction string), `duration` (video stream), `has_audio` |
| `character` | `sheet`, `expressions` (or null), `notes`: extra identity details added to every still prompt |
| `style` | `prompt`: style/setting text for every still; `refs`: extra style reference images |
| `settings` | see below |
| `spent_usd`, `log` | running spend and a record of every paid generation |
| `scenes` | ordered list of scenes |

## settings

| key | default | meaning |
|---|---|---|
| `aspect_ratio` | from source | `9:16` or `16:9` for generation |
| `image_backend` / `video_backend` | `gemini` | `gemini` or `placeholder` (free, offline) |
| `image_model` | `gemini-3-pro-image` | see `models.md`; `gemini-nano-banana-2.1` is the cheaper choice for most finals |
| `video_model` | `gemini-omni-1.1-flash` | the only Gemini video model |
| `image_size` | `2K` | `1K`, `2K`, `4K` |
| `video_resolution` | `720p` | `360p` for cheap drafts |
| `pose_reference` | `frame` | send the original frame as a pose guide, or `none` (e.g. if the provider rejects real people in inputs) |
| `budget_usd` | 10 | hard cap across all paid steps |
| `audio` | `original` | `original`, `none`, or a path to an audio file |
| `slowmo` | `mci` | how stretched clips are interpolated: `mci` (motion), `blend`, `dup` |
| `jobs` | 3 | parallel generations |
| `costs` | | fallback prices for models not in `vremake/pricing.py` |
| `caption_style` | pink pill | `font` (path or null), `font_scale`, `bg`, `fg`, `pad_x`, `pad_y`, `radius`, `line_gap`, all relative to video width |

## scene

| key | written by | meaning |
|---|---|---|
| `id`, `start`, `end`, `frames` | analyze | seconds in the source; `frames.first/last/sheet` images |
| `description`, `start_pose`, `end_pose`, `motion`, `camera`, `expression`, `props`, `invariants` | you | see SKILL.md step 2 |
| `captions` | you | `[{"text": "...", "y": 0.5}]`; a caption can override any `caption_style` key, e.g. `"bg": "#FFFFFF"`; use `\n` for line breaks |
| `still_start`, `still_end`, `stills_approved` | stills / you | latest still versions; earlier versions stay in `stills/` |
| `clip`, `interaction_id`, `clip_approved` | animate / you | latest clip; earlier versions stay in `clips/` |
| `use` | you | `{"in": 0.0, "length": null}`: the part of the clip to use; `null` length = scene length |
