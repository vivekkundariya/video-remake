# Choosing models to keep cost down

Prices are Gemini API list prices checked 2026-10-27
(https://ai.google.dev/gemini-api/docs/pricing). `remake.py models [PROJECT]` prints the
table that the budget checks use, and with a project it estimates one full pass for each image model.
When prices change, update `scripts/vremake/pricing.py` and this file together.

## Where the money goes

For an 8-scene reel, one pass with no retries:

| stills model | stills | clips (8 × ~10 s) | total |
|---|---|---|---|
| Nano Banana 2 Lite, 1K | $0.30 | $8.00 | $8.30 |
| Nano Banana 2.1, 2K | $0.45 | $8.00 | $8.45 |
| Nano Banana Pro, 2K | $1.21 | $8.00 | $9.21 |

**Clips are about 90% of the cost.** The biggest saving is not making clips you'll throw
away. A still that's wrong in pose, props or character turns into a wasted $1 clip, so don't
save cents on stills if it lowers their quality.

## Image models (stills)

| model id | $/still | sizes | use it for |
|---|---|---|---|
| `gemini-3.1-flash-lite-image` (Nano Banana 2 Lite) | 0.034 | 1K only | throwaway drafts: checking a pose description or composition. Google says it is not optimized for multiple reference images, and this pipeline sends 3–6, so don't use it for finals |
| `gemini-nano-banana-2.1` (Nano Banana 2.1) | 0.034 (1K) / 0.050 (2K) | 1K, 2K, 4K | the cost-efficient default for finals: up to 5 character references, built for consistency. Try it first on a new project |
| `gemini-3.1-flash-image` (Nano Banana 2) | 0.067 (1K) / 0.101 (2K) | 0.5K–4K | previous generation. Google recommends 2.1 instead, so rarely the right pick |
| `gemini-3-pro-image` (Nano Banana Pro) | 0.134 (1K/2K) / 0.24 (4K) | 1K, 2K, 4K | hard scenes: complex poses, busy sets, or when 2.1 drifts off the character sheet. Proven on the pull-up example |

Size: **2K** is enough for 720p video. 1K works for drafts. Never use 4K for this pipeline,
because the video model works at 720p.

## Video models (clips)

**`gemini-omni-1.1-flash` is the only Gemini API model that generates video.** The Veo 3.1
models shut down on 2026-10-22. Text models such as Gemini 3.x and 2.5 Flash Lite accept video
as *input* only: asking `gemini-2.5-flash-lite` for video returns
`400 Video response format is not supported`. The price is ~$0.10 per second at 720p, and clips
come back at about 10 s, so plan on **~$1 per clip** whatever the scene length. There is no batch discount.

`--resolution 360p` is billed by output tokens and should cost less than 720p, but Google
publishes only the 720p rate, so estimates use 720p as an upper bound. Use 360p only to check
motion on a risky scene before paying for 720p. It isn't worth it for scenes that look
straightforward, because the final 720p run costs the full price again.

## Strategy: what to do, in order

1. **Approve one strong anchor still first** (the clearest scene), and use Pro for it if 2.1's
   result is off-model. Every later still copies its style, which cuts retries across the whole project.
2. **Run the other stills on `gemini-nano-banana-2.1` at 2K.** Move a scene to Pro
   (`stills --scene s05 --model gemini-3-pro-image --force --yes`) only after 2.1 failed on it once.
3. **Only use Lite for drafts,** when you are unsure a pose description will work. For example,
   iterate on `start_pose` for 3 cents a try, then make the final with 2.1 or Pro.
4. **Spend effort before `animate`, not after.** Review every still against the original frame,
   add an `end_pose` for scenes with a big pose change, and put the must-hold rules in
   `invariants`. These are free and are what prevent re-rolls.
5. **One clip per scene, then trim and re-time.** Use `use.in` and `use.length` plus slow-motion
   assembly instead of paying for extensions or longer clips. A 5 s slice slowed 2.3× looked clean.
6. **Allow at most one paid retry per clip,** with stricter `invariants`, and only with the
   user's OK. If it still fails, accept the closest result or bring in a clip made elsewhere (`import-clip`).
7. **Batch the work.** Make all the stills, review them together, then animate together. This
   keeps the approval checkpoints and avoids paying for clips of scenes whose still later changes.

## Setting models

- For the whole project: `remake.py set PROJECT settings image_model=gemini-nano-banana-2.1 image_size=2K`
- For one run: `remake.py stills PROJECT --scene s05 --model gemini-3-pro-image --force --yes`
  and `remake.py animate PROJECT --scene s08 --resolution 360p --yes`

The `--model`, `--size` and `--resolution` flags apply to that run only. Each still and clip
records the model it used in `plan.json`'s `log`.
