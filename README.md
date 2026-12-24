# QueryProof

A text-to-SQL analyst built on a small open model that checks its own queries and declines when it is unsure.

**Status:** early development. Accuracy, latency and cost are not measured yet. See [PROGRESS.md](PROGRESS.md) for the current phase and [PROJECT_SPEC.md](PROJECT_SPEC.md) for the design.

## Development

Requires [uv](https://docs.astral.sh/uv/), which installs the right Python version.

```sh
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```
