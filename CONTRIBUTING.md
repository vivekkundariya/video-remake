# Contributing

Thanks for helping. Issues and pull requests are welcome.

## Layout

```
.claude-plugin/            plugin + marketplace manifests
skills/video-remake/
  SKILL.md                 what Claude follows; keep it in step with the CLI
  reference/               field reference and prompting lessons
  scripts/remake.py        CLI entry point (uv inline dependencies)
  scripts/vremake/         pipeline modules and backends
tests/                     offline tests (placeholder backend, synthetic video)
```

## Ground rules

- **Tests must stay offline and free.** Use the placeholder backend and generated media; never
  call a paid API in CI.
- **Paid steps stay gated:** cost estimate, `--yes`, and the budget cap. Don't add a path that
  spends money without them.
- **`plan.json` is the contract** between the agent and the scripts. A new field needs a
  default in `vremake/plan.py` and a row in `reference/plan-fields.md`.
- When a change affects how Claude should run the pipeline, update `SKILL.md` in the same PR.
- Found a prompting trick or failure mode? Add it to `reference/lessons.md`.

## Adding a backend

Implement `generate_image` and/or `generate_video` (see `backends/__init__.py`), register it,
and add its price estimates to the README. Keep provider SDK imports inside the backend
module so other backends don't need them installed.

## Checks

```bash
uv run --group dev pytest
uv run --group dev ruff check .
```
