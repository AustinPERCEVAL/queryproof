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

## Data

Questions and databases come from [BIRD](https://bird-bench.github.io), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This project filters and splits the training questions; the filtered data keeps the same license. The data is not stored in this repository. Sources, checksums and splits are in [data/manifest.json](data/manifest.json).
