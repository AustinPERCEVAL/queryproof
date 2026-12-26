# QueryProof

A text-to-SQL analyst built on a small open model that checks its own queries and declines when it is unsure.

**Status:** working on a laptop with a 4 GB GPU, not released yet. See [PROGRESS.md](PROGRESS.md) for the current phase and [PROJECT_SPEC.md](PROJECT_SPEC.md) for the design.

## Results

Measured once on two test sets after everything was frozen, with 95% intervals. The model never saw their databases in training.

| Test set | Before training | The app, always answering | Questions it chooses to answer | Right among those |
|---|---|---|---|---|
| Standard BIRD dev (1,532 of 1,534 questions) | 29.8% (27.5 to 32.0) | **51.4% (49.0 to 53.9)** | 24.7% | **85.4% (82.0 to 88.9)** |
| BIRD Mini-Dev 2026, much harder (500) | 4.0% (2.4 to 5.8) | **4.4% (2.6 to 6.2)** | 3.0% | 20.0%, 3 of 15 |

On Mini-Dev, training made no measurable difference. The app declines almost all of its questions, and most of the few it answers are wrong.

Half of the answers on the standard set took under 5.1 seconds on an RTX 3050 Ti Laptop GPU. All systems, databases and intervals are in [results/final.md](results/final.md).

## Development

Requires [uv](https://docs.astral.sh/uv/), which installs the right Python version.

```sh
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

## Run it

Serve the model with [llama.cpp](https://github.com/ggml-org/llama.cpp), keeping `--reasoning off` so that prompts look as they did in training, then start the web app and open http://127.0.0.1:8000. The databases on offer are listed in [configs/databases.json](configs/databases.json).

```sh
llama-server -m sft-plan-q5_k_m.gguf --alias sft-plan-q5_k_m --port 8080 -ngl all -c 49152 -np 9 --kv-unified --reasoning off
uv run python -m queryproof.api --databases path/to/train_databases --base-url http://127.0.0.1:8080/v1 --model sft-plan-q5_k_m --traces traces.sqlite
```

## Data

Questions and databases come from [BIRD](https://bird-bench.github.io), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This project filters and splits the training questions; the filtered data keeps the same license. The data is not stored in this repository. Sources, checksums and splits are in [data/manifest.json](data/manifest.json).
