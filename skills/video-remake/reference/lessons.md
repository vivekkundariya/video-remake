# Lessons from real runs

Collected from remaking an 8-scene, 39 s exercise reel with a cartoon character.
Add to this file when you learn something new.

## Analysis
- Same-location jump cuts score low on ffmpeg's scene detector (0.27–0.42 here); the
  default threshold of 0.2 catches them, while 0.3 missed three.
- A cut often scores on two consecutive frames; the detector keeps the stronger one.
- The video stream can be shorter than the audio. Scene ends come from the video stream.
- Caption changes inside a shot are not cuts. If the user split on a caption change,
  pass `--cuts` explicitly.

## Stills
- Always send the character sheet first and name every reference image in the prompt.
- Approved stills make the best style anchor; consistency improved a lot once one scene was
  approved and reused.
- Hard poses (chin over a bar, mid-jump) regress to the most common pose. Three retries,
  including a stick-figure pose guide, did not fix it. What helps is an `end_pose` still
  generated from the original's last frame, plus first/last-frame animation, or a different
  start pose that leads into the hard one.
- The pose reference also carries the set: with the original frame as a guide, stills copied
  the source's power rack instead of the style reference's simple rig. Name the set you
  want in `props` / `style.prompt`, or set `pose_reference` to `none` for scenes where the set matters more.

## Clips
- Gemini Omni Flash returns about 10 s clips at 24 fps with a soft audio track, even when asked
  for silence. Assembly re-times and drops the audio.
- Prompted motion is approximate: expect the pace and number of reps to differ from the source.
- Stating rules "in every single frame" (hands stay on the bar, the bar stays visible) fixed a
  hands-off-the-bar glitch in one regeneration.
- Slowing the active part of a clip 2× with motion interpolation (`mci`) looked clean on flat
  cartoon art; prefer it over generating longer clips.

## Assembly
- Allocate frames from cumulative scene boundaries; per-scene rounding lost 0.2 s over 8 scenes.
- Pad with the last frame (`tpad`) so a short clip can never shorten a scene.

## From the leg-workout remake (6 scenes, 16 s, white-studio 3D source)
- Hard cuts between different exercises on the same white background scored near 0 on the
  scene detector and were missed entirely. Always check each scene sheet for a caption/title
  change plus a new pose; find the cut with a 10 fps tile and pass `--cuts`.
- `stills` with `jobs` > 1 failed some scenes with "client has been closed" (not charged).
  Cause: parallel jobs raced to create the Gemini client and the discarded one closed the
  shared connection. Fixed in the backend (client creation is locked), so `jobs` > 1 is safe again.
- Two sessions on the same project used to overwrite each other's `plan.json` (last save
  wins) and could each pass the budget check. Writing commands now hold a per-project lock,
  so the second session fails fast with "project ... is in use".
- The image model put the wristband on the wrong wrist in 4 of 6 stills despite the notes.
- Machine setups the model mixes up (adductor vs abductor) need the pad placement spelled
  out in `start_pose`, `props` and `invariants` ("pads on the INSIDE of the knees").
- A clip that barely moved (seated leg curl) was fixed in one regeneration by describing the
  range of motion as an invariant ("lower legs sweep through a large arc, never still more
  than half a second") and then picking the active window with `use.in` / `use.length`.
